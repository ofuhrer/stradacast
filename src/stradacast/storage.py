"""Local versioned arrays and an atomic publication pointer."""

import json
import os
import re
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np
import xarray as xr
import zarr
import zarr.codecs

from .config import Output
from .ogd import checksum

VERSIONS = {
    "forecast": 1,
    "state": 1,
    "configuration": 1,
    "classification": 1,
    "parameters": 1,
    "schema": 1,
}


class StorageError(RuntimeError):
    """An output or checkpoint could not be validated."""


def current(root: Path) -> Path:
    token = (root / "CURRENT").read_text().strip()
    if not re.fullmatch("[0-9a-f]{32}|[0-9a-f]{64}", token):
        raise StorageError("Invalid version pointer")
    return root / token


@dataclass(frozen=True)
class Result:
    path: Path

    @property
    def metadata(self) -> dict:
        data = json.loads((self.path / "manifest.json").read_text())
        if any(
            data.get("versions", {}).get(k) != VERSIONS[k]
            for k in ("forecast", "schema", "classification")
        ) or not data.get("complete"):
            raise StorageError(
                "Incomplete or unsupported forecast. Use a compatible reader."
            )
        return data

    def open(self, group: str) -> xr.Dataset:
        """Read lazily. The sample coordinate is the row number in samples.parquet."""
        if group not in self.metadata["groups"]:
            raise KeyError(group)
        return xr.open_zarr(
            self.path / group, consolidated=False, mask_and_scale=False, chunks={}
        )


class Writer:
    """One writer per immutable run. Each group receives contiguous spatial batches."""

    def __init__(self, path: Path, n: int, options: Output):
        self.path, self.n, self.options = path, n, options
        self.arrays = {}
        self.position = {}
        self.schema = {}

    def write(self, name: str, start: int, ds: xr.Dataset) -> None:
        stop = start + ds.sizes["sample"]
        if start != self.position.get(name, 0) or stop > self.n:
            raise StorageError("Noncontiguous spatial partition")
        if name not in self.arrays:
            group = zarr.open_group(str(self.path / name), mode="w", zarr_format=3)
            group.attrs.update(ds.attrs)
            self.arrays[name] = {}
            self.schema[name] = {}
            codec = [zarr.codecs.GzipCodec(level=1)]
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
                    compressors=codec,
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
                    compressors=codec,
                    fill_value=np.nan if dtype.kind == "f" else 0,
                )
                self.schema[name][key] = dict(
                    dims=arr.dims,
                    shape=sizes,
                    chunks=chunks,
                    dtype=str(dtype),
                    **arr.attrs,
                )
        if set(ds.data_vars) != set(self.arrays[name]):
            raise StorageError("Variables changed between partitions")
        for key, arr in ds.data_vars.items():
            self.arrays[name][key][start:stop] = arr.values
        self.position[name] = stop

    def finish(self, metadata: dict) -> None:
        if not self.position or any(n != self.n for n in self.position.values()):
            raise StorageError("Incomplete groups")
        digests = self.path / "SHA256SUMS"
        with digests.open("w") as f:

            def fail(error: OSError) -> None:
                raise error

            for root, dirs, files in os.walk(self.path, onerror=fail):
                dirs.sort()
                for filename in sorted(files):
                    path = Path(root) / filename
                    if path != digests:
                        print(
                            checksum(path),
                            path.relative_to(self.path),
                            sep="  ",
                            file=f,
                        )
        doc = dict(
            metadata,
            versions=VERSIONS,
            complete=True,
            groups=self.schema,
            checksums_digest=checksum(digests),
        )
        (self.path / "manifest.json").write_text(
            json.dumps(doc, allow_nan=False, indent=2)
        )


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
