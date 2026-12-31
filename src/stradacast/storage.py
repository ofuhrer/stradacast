"""Local versioned arrays and an atomic publication pointer."""

import gzip
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from collections.abc import Generator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from pathlib import Path
from time import perf_counter
from typing import BinaryIO
from uuid import uuid4

import numpy as np
import pandas as pd
import xarray as xr
import zarr
import zarr.codecs
from numcodecs import Zstd
from zarr.core.buffer import Buffer
from zarr.storage import LocalStore

from .config import Output, utc
from .ensemble import DESIGN
from .exposure import network_manifest
from .ogd import checksum
from .sampling import WEATHER_IDS, sampling_metadata

VERSIONS = {
    "forecast": 1,
    "state": 1,
    "configuration": 1,
    "classification": 1,
    "parameters": 3,
    "schema": 2,
}


class StorageError(RuntimeError):
    """An output or checkpoint could not be validated."""


def require_versions(data: dict, *keys: str, restart: bool = False) -> None:
    versions = data.get("versions")
    for key in keys:
        value = versions.get(key) if isinstance(versions, dict) else None
        if type(value) is int and (
            value == VERSIONS[key] or (key == "schema" and value == 1)
        ):
            continue
        found = str(value) if type(value) is int else "missing or invalid"
        action = (
            "Incompatible restart. Regenerate the checkpoint from the original inputs."
            if restart
            else "Use a compatible reader or rerun the forecast."
        )
        raise StorageError(
            f"Unsupported {key} version ({found}), expected {VERSIONS[key]}. {action}"
        )


def current(root: Path) -> Path:
    token = (root / "CURRENT").read_text().strip()
    if not re.fullmatch("[0-9a-f]{32}|[0-9a-f]{64}", token):
        raise StorageError("Invalid version pointer")
    return root / token


@dataclass(frozen=True)
class Result:
    path: Path

    @classmethod
    def latest(cls, root: str | Path) -> "Result":
        """Pin the CURRENT version once, even if a later run is published."""
        try:
            path = current(Path(root).absolute())
        except (OSError, UnicodeError) as exc:
            raise StorageError(
                "Cannot read CURRENT. Check the forecast output directory."
            ) from exc
        return cls(path)

    @property
    def metadata(self) -> dict:
        try:
            data = json.loads((self.path / "manifest.json").read_text())
        except (OSError, ValueError) as exc:
            raise StorageError(
                "Cannot read forecast manifest. Restore or rerun the forecast."
            ) from exc
        if not isinstance(data, dict) or data.get("complete") is not True:
            raise StorageError(
                "Incomplete forecast. Open a completed run or rerun the forecast."
            )
        require_versions(data, "forecast", "schema", "classification")
        if "provenance" in data or (
            data.get("model") == "ch2"
            and data.get("config", {}).get("execution", {}).get("ch2_sampling")
            == "rotating-4-v1"
        ):
            try:
                p = data["provenance"]
                execution = data["config"]["execution"]
                rotate = (
                    data["model"] == "ch2"
                    and execution.get("ch2_sampling") == "rotating-4-v1"
                )
                if rotate and (
                    any(p[k] != v for k, v in sampling_metadata().items())
                    or data["expected_members"] != list(range(21))
                    or data["physical_draws"] != list(DESIGN)
                    or execution["ensemble"] != "balanced-v2"
                    or data["config"]["output"]["products"] != "summaries"
                    or p["weighting"] != "equal"
                ):
                    raise ValueError("Invalid rotating forecast")
                if (
                    p["schema"] != (2 if rotate else 1)
                    or data["restart_contract"]["physics"].get("sampling")
                    != (execution["ch2_sampling"] if rotate else None)
                    or p["engine"] != data["restart_contract"]["engine"]
                    or not re.fullmatch("[0-9a-f]{64}", p["build_id"])
                    or p["physical_count"] != (len(data["physical_draws"]) or 1)
                    or p["weather_count"] != len(data["expected_members"])
                    or (
                        len(WEATHER_IDS)
                        if rotate
                        else p["physical_count"] * p["weather_count"]
                    )
                    != data["road_trajectories"]
                    or p["epoch"] != data["restart_contract"]["physics"].get("epoch")
                    or p["initialization"] != data["initialization"]["method"]
                    or p["ensemble"] != data["config"]["execution"]["ensemble"]
                    or p["adaptive_snow"]
                    != data["config"]["execution"]["adaptive_snow"]
                ):
                    raise ValueError("Inconsistent provenance")
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise StorageError(
                    "Invalid or unsupported forecast provenance"
                ) from exc
        groups = data.get("groups")
        if not isinstance(groups, dict) or any(
            not name or any(part in ("", ".", "..") for part in name.split("/"))
            for name in groups
        ):
            raise StorageError(
                "Invalid forecast groups. Restore or rerun the forecast."
            )
        if "observations" in data or "observations" in groups:
            try:
                obs = data["observations"]
                fields = groups["observations"]
                required = {"age_minutes", "initialized", "deployed", "heat_j_m2"}
                if obs["mode"] != "measured":
                    required.update(
                        (
                            "donor_count",
                            "nearest_km",
                            "third_km",
                            "nearby_applied",
                            "pavement_temperature_estimate",
                        )
                    )
                    if not 0 < obs["radius_km"] <= 500:
                        raise ValueError
                elif obs["radius_km"] is not None:
                    raise ValueError
                if (
                    type(obs["schema"]) is not int
                    or obs["schema"] != 1
                    or obs["mode"] not in ("measured", "both", "nearby")
                    or not required.issubset(fields)
                    or data["config"]["execution"]["ensemble"] != "balanced-v2"
                    or data["initialization"]["method"] != "analysis"
                    or any(
                        type(obs[k]) is not int
                        for k in ("active", "initialized", "eligible")
                    )
                    or obs["cutoff"] != data["init_time"]
                    or not 0
                    <= obs["initialized"]
                    <= obs["eligible"]
                    <= obs["active"]
                    <= data["samples"]
                    or obs["initialized"]
                    != (0 if obs["mode"] == "nearby" else obs["eligible"])
                    or data["restart_contract"].get("observation_update")
                    != (obs["packet_sha256"] if obs["initialized"] else None)
                    or any(
                        not re.fullmatch("[0-9a-f]{64}", obs[name + "_sha256"])
                        for name in ("packet", "previous", "analysis")
                    )
                ):
                    raise ValueError
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise StorageError(
                    "Invalid or unsupported observation provenance"
                ) from exc
        return data

    def verify(self) -> dict:
        """Check the local payload against its manifest and return the metadata.

        This explicit, read-only pass reads every file in the published run.
        The manifest itself must come from a trusted, immutable source.
        """
        try:
            files = _inventory(self.path)
            meta = self.metadata
            groups = meta["groups"]
            if not groups or any(
                f"{name}/zarr.json" not in files
                or not isinstance(fields, dict)
                or not fields
                or any(f"{name}/{key}/zarr.json" not in files for key in fields)
                for name, fields in groups.items()
            ):
                raise StorageError("Missing forecast group or variable metadata")
            listing = self.path / "SHA256SUMS"
            if checksum(listing) != meta.get("checksums_digest"):
                raise StorageError("Invalid forecast checksum list")
            state = None
            with listing.open(encoding="utf-8") as stream:
                for line in stream:
                    digest, _, key = line.removesuffix("\n").partition("  ")
                    # Only descend into paths enumerated from this run. Removing
                    # each path also rejects duplicate checksum entries.
                    if key not in files or checksum(self.path / key) != digest:
                        raise StorageError("Invalid forecast file or checksum")
                    files.remove(key)
                    if key == "state.npy":
                        state = digest
            if files:
                raise StorageError("Unlisted forecast file")
            if state != meta.get("state_digest"):
                raise StorageError("Checkpoint checksum differs from manifest")
            return meta
        except (OSError, UnicodeError) as exc:
            raise StorageError(
                "Cannot read forecast files. Restore or rerun the forecast."
            ) from exc

    def open(self, group: str) -> xr.Dataset:
        """Read lazily. The sample coordinate is the row number in samples.parquet."""
        if group not in self.metadata["groups"]:
            raise KeyError(group)
        return xr.open_zarr(
            self.path / group, consolidated=False, mask_and_scale=False, chunks={}
        )

    def series(
        self,
        network: str | Path,
        samples: list[str],
        variables: list[str],
        *,
        group: str = "representative/members",
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> xr.Dataset:
        """Load a labelled inclusive UTC window with support flags and applicable counts.

        Supply the pinned version directory returned by prepare or its parent.
        """
        meta = self.metadata
        if not re.fullmatch("[0-9a-f]{64}", meta["network_version"]):
            raise StorageError("Invalid network identity")
        folder = Path(network)
        if not (folder / "network.json").is_file():
            folder = folder / meta["network_version"]
        if (
            not (folder / "network.json").is_file()
            or folder.name != meta["network_version"]
            or network_manifest(folder)["points"] != meta["samples"]
        ):
            raise StorageError("Network does not match forecast")
        if (
            not samples
            or isinstance(samples, str)
            or len(set(samples)) != len(samples)
            or not variables
            or isinstance(variables, str)
        ):
            raise ValueError("Supply distinct sample IDs and one or more variables")
        index = pd.Index(
            pd.read_parquet(folder / "samples.parquet", columns=["sample_id"]).sample_id
        )
        rows = index.get_indexer(samples)
        if (rows < 0).any():
            raise KeyError("Unknown sample ID in pinned network")

        def bound(value):
            return (
                np.datetime64(utc(value).replace(tzinfo=None), "ns")
                if value is not None
                else None
            )

        with self.open(group) as ds, self.open("quality") as quality:
            names = list(variables)
            for k in variables:
                if k not in ds.data_vars or "time" not in ds[k].dims:
                    raise KeyError(k)
                for attr in ("denominator", "coverage"):
                    link = ds[k].attrs.get(attr)
                    if link and link not in names:
                        names.append(link)
            result = (
                ds[names]
                .isel(sample=rows)
                .sel(time=slice(bound(start), bound(end)))
                .load()
            )
            if not result.sizes["time"]:
                raise ValueError("No valid times in requested window")
            result = result.assign_coords(sample_id=("sample", samples))
            for flag in (
                "supported",
                "coverage_reason",
                "mapping_uncertain",
                "terrain_incomplete",
                "local_incomplete",
            ):
                result[flag] = quality[flag].isel(sample=rows).load()
        result.attrs.update(
            run_id=meta["id"],
            network_version=folder.name,
            init_time=meta["init_time"],
            engine=meta["restart_contract"]["engine"],
            package_version=meta["package_version"],
            timezone="UTC",
        )
        return result.swap_dims({"sample": "sample_id"})

    def window(
        self,
        group: str,
        variables: list[str],
        *,
        samples: slice | list[int],
        times: slice = slice(None),
    ) -> xr.Dataset:
        """Load a bounded viewport by zero-based row and time positions, retaining every member."""
        if not variables or not isinstance(samples, (list, slice)):
            raise ValueError("Select variables and sample rows")
        with self.open(group) as data:
            subset = data[variables]
            if "sample" not in subset.dims or "time" not in subset.dims:
                raise ValueError("Select a time-varying product")
            return subset.isel(sample=samples, time=times).load()


def _inventory(root: Path) -> set[str]:
    """Store one relative name per payload file, never the array contents."""

    def fail(error: OSError) -> None:
        raise error

    files = set()
    if root.is_symlink() or not root.is_dir():
        raise StorageError("Expected a local forecast directory")
    for folder, dirs, names in os.walk(root, onerror=fail):
        base = Path(folder)
        if any((base / d).is_symlink() for d in dirs):
            raise StorageError("Unexpected link in forecast directory")
        for name in names:
            path = base / name
            if path.is_symlink() or not path.is_file():
                raise StorageError("Expected regular forecast files")
            files.add(path.relative_to(root).as_posix())
    return files - {"manifest.json", "SHA256SUMS"}


@contextmanager
def checkpoint(path: Path, shape: tuple[int, ...]) -> Generator[BinaryIO, None, None]:
    """Append contiguous sample blocks in the existing C-order .npy format."""
    with path.open("wb") as stream:
        np.lib.format.write_array_header_1_0(
            stream, {"descr": "<f8", "fortran_order": False, "shape": shape}
        )
        expected = stream.tell() + 8 * math.prod(shape)
        yield stream
        if stream.tell() != expected:
            raise StorageError("Incomplete checkpoint")


class _ChunkStore(LocalStore):
    """Collect digests of encoded data for one group and spatial batch."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.pending: dict[str, str] = {}

    async def set(self, key: str, value: Buffer) -> None:
        chunk = key.partition("/")[2].startswith("c/")
        if chunk:
            # Zarr's gzip encoder may timestamp coordinates and partial chunks.
            # Only change MTIME in the plain header (FLG=0, no header CRC).
            encoded = value.as_numpy_array()
            if encoded[:4].tobytes() == b"\x1f\x8b\x08\x00" and encoded[4:8].any():
                value = type(value).from_bytes(
                    b"".join((encoded[:4], bytes(4), encoded[8:]))
                )
        await super().set(key, value)
        if chunk:
            self.pending[key] = hashlib.sha256(value.as_numpy_array()).hexdigest()

    async def delete(self, key: str) -> None:
        await super().delete(key)
        self.pending.pop(key, None)


@dataclass(frozen=True)
class _Chunk:
    root: Path
    key: str
    values: tuple[np.ndarray, ...]
    dtype: np.dtype
    shape: tuple[int, ...]
    zstd: bool

    def write(self) -> tuple[str, str] | None:
        # The writer owns a new v3 group with C-order, little-endian numeric
        # arrays. Empty chunks read back from the declared fill value.
        floating = self.dtype.kind == "f"
        if all(np.isnan(v).all() if floating else not v.any() for v in self.values):
            return None
        if len(self.values) == 1 and self.values[0].shape == self.shape:
            block = np.ascontiguousarray(self.values[0], dtype=self.dtype)
        else:
            # Gather only this time chunk in sample order. The fields may
            # be strided views and the last chunk may need fill padding.
            block = np.full(self.shape, np.nan if floating else 0, dtype=self.dtype)
            first = 0
            for part in self.values:
                stop = first + len(part)
                block[(slice(first, stop), *(slice(n) for n in part.shape[1:]))] = part
                first = stop
        if self.zstd:
            encoded = Zstd(level=1, checksum=False).encode(block)
        else:
            encoded = gzip.compress(block, compresslevel=1, mtime=0)
        path = self.root / self.key
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(encoded)
        return self.key, hashlib.sha256(encoded).hexdigest()


class Writer:
    """One writer per immutable run. Each group receives contiguous spatial batches."""

    def __init__(
        self, path: Path, n: int, options: Output, *, workers: int | None = None
    ):
        self.workers = workers
        self.path, self.n, self.options = path, n, options
        self.arrays = {}
        self.position = {}
        self.stores: dict[str, _ChunkStore] = {}
        self.aligned = True
        self.schema = {}

    def _chunks(
        self, name: str, start: int, sections: tuple[xr.Dataset, ...]
    ) -> Generator[_Chunk]:
        # A full spatial batch, or the short final batch, owns its chunks
        # exclusively. Time is the only other axis we split.
        for key in sections[0].data_vars:
            array = self.arrays[name][key]
            values = tuple(ds[key].values for ds in sections)
            shape = array.chunks
            grid = tuple(
                (size + width - 1) // width
                for size, width in zip(values[0].shape[1:], shape[1:], strict=True)
            )
            for index in np.ndindex(grid):
                slices = (
                    slice(None),
                    *(
                        slice(i * width, (i + 1) * width)
                        for i, width in zip(index, shape[1:], strict=True)
                    ),
                )
                coords = (start // shape[0], *index)
                yield _Chunk(
                    self.path / name,
                    f"{key}/{array.metadata.encode_chunk_key(coords)}",
                    tuple(v[slices] for v in values),
                    array.dtype.newbyteorder("<"),
                    shape,
                    self.options.compression == "zstd",
                )

    def write(self, name: str, start: int, ds: xr.Dataset) -> None:
        self.write_sections(name, start, (ds,))

    def write_sections(
        self, name: str, start: int, sections: tuple[xr.Dataset, ...]
    ) -> None:
        """Seal one spatial batch after all sections reach the same group."""
        ds = sections[0]
        stop = start + sum(section.sizes["sample"] for section in sections)
        if start != self.position.get(name, 0) or stop > self.n:
            raise StorageError("Noncontiguous spatial partition")
        if name not in self.arrays:
            store = self.stores[name] = _ChunkStore(self.path / name)
            group = zarr.open_group(store, mode="w", zarr_format=3)
            group.attrs.update(ds.attrs)
            self.arrays[name] = {}
            self.schema[name] = {}
            compressor = (
                zarr.codecs.ZstdCodec(level=1)
                if self.options.compression == "zstd"
                else zarr.codecs.GzipCodec(level=1)
            )
            for k in ds.dims:
                values = (
                    np.arange(self.n, dtype="i4") if k == "sample" else ds[k].values
                )
                attrs: dict = {}
                if k == "time":
                    values = values.astype("datetime64[s]").astype("i8")
                    attrs = {
                        "units": "seconds since 1970-01-01 00:00:00",
                        "calendar": "proleptic_gregorian",
                        "timezone": "UTC",
                    }
                group.create_array(
                    str(k),
                    data=values,
                    dimension_names=(str(k),),
                    attributes=attrs,
                    compressors=[compressor],
                    chunks=(min(len(values), self.options.block_points),),
                )
            for key, arr in ds.data_vars.items():
                if arr.dims[0] != "sample":
                    raise StorageError("Sample must be first dimension")
                dtype = np.dtype("f4") if arr.dtype.kind == "f" else arr.dtype
                sizes = (self.n, *arr.shape[1:])
                chunks = tuple(
                    min(
                        size,
                        {
                            "sample": self.options.block_points,
                            "time": self.options.block_times,
                        }.get(k, size),
                    )
                    for k, size in zip(arr.dims, sizes, strict=True)
                )
                self.arrays[name][key] = group.create_array(
                    str(key),
                    shape=sizes,
                    chunks=chunks,
                    dtype=dtype,
                    dimension_names=tuple(map(str, arr.dims)),
                    attributes=arr.attrs,
                    filters=[],
                    serializer=zarr.codecs.BytesCodec(endian="little"),
                    compressors=[compressor],
                    fill_value=np.nan if dtype.kind == "f" else 0,
                )
                self.schema[name][key] = dict(
                    dims=arr.dims,
                    shape=sizes,
                    chunks=chunks,
                    dtype=str(dtype),
                    **arr.attrs,
                )
        for section in sections:
            if set(section.data_vars) != set(self.arrays[name]):
                raise StorageError("Variables changed between partitions")
            for key, variable in section.data_vars.items():
                target = self.arrays[name][key]
                if (
                    variable.dims != self.schema[name][key]["dims"]
                    or variable.shape[1:] != target.shape[1:]
                    or variable.dtype.kind != target.dtype.kind
                ):
                    raise StorageError("Inconsistent field layout between partitions")
        pending = self.stores[name].pending
        size = self.options.block_points
        if (
            self.workers
            and self.aligned
            and start % size == 0
            and stop == min(self.n, start + size)
            and all(a.dtype.kind in "fiub" for a in ds.data_vars.values())
        ):
            # Keep only views in the queue and allocate buffers in workers.
            limit = min(self.workers, 32)
            with ThreadPoolExecutor(max_workers=limit) as pool:
                for batch in batched(self._chunks(name, start, sections), 4 * limit):
                    for result in pool.map(_Chunk.write, batch):
                        if result is not None:
                            pending[result[0]] = result[1]
        else:
            offset = start
            for section in sections:
                end = offset + section.sizes["sample"]
                for key, arr in section.data_vars.items():
                    self.arrays[name][key][offset:end] = arr.values
                offset = end
        # Aligned writes seal entire chunks. If a caller splits one across
        # batches, recompute the listing from final files in finish instead.
        if stop != self.n and stop % self.options.block_points:
            self.aligned = False
        if self.aligned and pending:
            with (self.path / "SHA256SUMS").open("a") as f:
                for key, digest in sorted(pending.items()):
                    print(digest, name + "/" + key, sep="  ", file=f)
        pending.clear()
        self.position[name] = stop

    def finish(self, metadata: dict) -> None:
        if not self.position or any(n != self.n for n in self.position.values()):
            raise StorageError("Incomplete groups")
        started = perf_counter()
        state = self.path / "state.npy"
        state_digest = None
        digests = self.path / "SHA256SUMS"
        with digests.open("a" if self.aligned else "w") as f:

            def fail(error: OSError) -> None:
                raise error

            for root, dirs, files in os.walk(self.path, onerror=fail):
                if (
                    self.aligned
                    and "c" in dirs
                    and Path(root).relative_to(self.path).parent.as_posix()
                    in self.stores
                ):
                    # Each v3 array has one data subtree rooted at c/.
                    dirs.remove("c")
                dirs.sort()
                for filename in sorted(files):
                    path = Path(root) / filename
                    if path != digests:
                        digest = checksum(path)
                        if path == state:
                            state_digest = digest
                        print(
                            digest,
                            path.relative_to(self.path),
                            sep="  ",
                            file=f,
                        )
        if self.options.checkpoint and state_digest is None:
            raise StorageError("Missing checkpoint")
        metadata["stage_seconds"]["integrity"] = perf_counter() - started
        metadata["processing_seconds"] += metadata["stage_seconds"]["integrity"]
        doc = dict(
            metadata,
            state_digest=state_digest,
            versions=VERSIONS,
            complete=True,
            groups=self.schema,
            checksums_digest=checksum(digests),
        )
        (self.path / "manifest.json").write_text(
            json.dumps(doc, allow_nan=False, indent=2)
        )


class BufferedWriter(Writer):
    """Keep at most one group in flight. All mutations of the store are ordered."""

    def __init__(
        self,
        path: Path,
        n: int,
        options: Output,
        *,
        workers: int,
        executor: ThreadPoolExecutor,
    ):
        super().__init__(path, n, options, workers=workers)
        self.executor = executor
        self.pending: Future[None] | None = None

    def wait(self) -> None:
        # Section workers can all wait before recycling their individual
        # buffers. Only the publishing thread changes the pending reference.
        if self.pending is not None:
            self.pending.result()

    def write_sections(
        self, name: str, start: int, sections: tuple[xr.Dataset, ...]
    ) -> None:
        self.wait()
        self.pending = self.executor.submit(
            super().write_sections, name, start, sections
        )

    def finish(self, metadata: dict) -> None:
        self.wait()
        super().finish(metadata)


@contextmanager
def publication(
    root: Path, identifier: str, required: int
) -> Generator[Path, None, None]:
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < required:
        raise StorageError(
            f"Insufficient disk space. Allow at least {required} bytes on output volume."
        )
    with tempfile.TemporaryDirectory(dir=root, prefix=".staging-") as temp:
        stage = Path(temp) / "run"
        stage.mkdir()
        yield stage
        if not (stage / "manifest.json").exists():
            raise StorageError("Missing manifest")
        stage.rename(root / identifier)
        pointer = Path(temp) / "pointer"
        pointer.write_text(identifier)
        pointer.replace(root / "CURRENT")


def new_id() -> str:
    return uuid4().hex
