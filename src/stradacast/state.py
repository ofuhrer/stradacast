"""Portable deterministic analysis checkpoints for a fixed, ordered road network."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Self

import geopandas as gp
import numpy as np
import xarray as xr

from .ensemble import DESIGN, DRIVERS, Balanced, _digest, _hour, _identity
from .ogd import checksum
from .physics import STATE
from .storage import StorageError


def _layout(points, driver, valid):
    if (
        not len(points)
        or not points.sample_id.astype(str).is_unique
        or not points.supported.any()
    ):
        raise ValueError("Require distinct road samples and some supported rows")
    # The portable format reconstructs a standard Balanced driver on read.
    if type(driver) not in DRIVERS.values():
        raise ValueError("The analysis directory requires standard Balanced geometry")
    if driver.first_row or driver.draws != tuple(DESIGN) or valid < _hour(driver.epoch):
        raise ValueError(
            "Require the complete Balanced design and a valid analysis time"
        )
    # Bound temporary memory and make geometry checks independent of writer partitions.
    identity = sha256()
    for start in range(0, len(points), 4096):
        block = points.iloc[start : start + 4096]
        identity.update(_identity(block, driver._settings()).encode())
        identity.update(block.supported.to_numpy(dtype="u1").tobytes())
    return dict(
        schema=1,
        design=driver.analysis_version,
        fields=list(STATE),
        physical=list(driver.draws),
        samples=len(points),
        geometry=identity.hexdigest(),
        valid=valid.isoformat(),
        epoch=_hour(driver.epoch).isoformat(),
    )


@dataclass(frozen=True)
class AnalysisState:
    """An immutable directory of road states, one per supported sample and draw.

    Use write to publish ordered chunks from Balanced.advance or checkpoint.
    The absolute row offset includes unsupported rows. Save a fresh directory
    for every time. The operator retains ownership of the analysis sequence.
    """

    path: Path

    @classmethod
    def write(
        cls,
        path: Path | str,
        driver: Balanced,
        points: gp.GeoDataFrame,
        valid: datetime,
        blocks: Iterable[tuple[int, xr.DataArray]],
    ) -> Self:
        """Publish checked chunks atomically. Omit only unsupported samples."""
        path = Path(path)
        valid = _hour(valid)
        meta = _layout(points, driver, valid)
        if path.exists():
            raise FileExistsError(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as temp:
            folder = Path(temp) / "analysis"
            folder.mkdir()
            data = folder / "state.npy"
            shape = (len(points), len(driver.draws), len(STATE))
            array = np.lib.format.open_memmap(data, mode="w+", dtype="<f8", shape=shape)
            mask = points.supported.to_numpy(dtype=bool)
            cursor = 0
            for offset, state in blocks:
                if "observation_update" in state.attrs:
                    raise ValueError("Analysis history must be observation-free")
                end = offset + len(state)
                if (
                    offset < cursor
                    or not len(state)
                    or end > len(points)
                    or mask[cursor:offset].any()
                    or not mask[offset:end].all()
                ):
                    raise ValueError(
                        "Missing, unsupported or overlapping analysis rows"
                    )
                replace(driver, first_row=offset)._validate_state(
                    state, points.iloc[offset:end], valid
                )
                array[cursor:offset] = 0
                array[offset:end] = state.values
                cursor = end
            if mask[cursor:].any():
                raise ValueError("Missing final analysis rows")
            array[cursor:] = 0
            array.flush()
            del array
            meta["sha256"] = checksum(data)
            manifest = folder / "analysis.json"
            manifest.write_text(json.dumps(meta, sort_keys=True, allow_nan=False))
            (folder / "SHA256").write_text(checksum(manifest))
            if path.exists():
                raise FileExistsError(path)
            folder.rename(path)
        return cls(path)

    def _open(self, points, valid, epoch=None):
        try:
            manifest = self.path / "analysis.json"
            if checksum(manifest) != (self.path / "SHA256").read_text():
                raise ValueError("Changed manifest")
            meta = json.loads(manifest.read_text())
            if not isinstance(meta, dict) or type(meta.get("schema")) is not int:
                raise ValueError("Invalid analysis schema")
            origin = _hour(epoch or datetime.fromisoformat(meta["epoch"]))
            designs = {cls.analysis_version: cls for cls in DRIVERS.values()}
            driver = designs[meta["design"]](origin)
            expected = _layout(points, driver, _hour(valid))
            data = self.path / "state.npy"
            if meta.pop("sha256") != checksum(data) or meta != expected:
                raise ValueError("Incompatible analysis metadata")
            arr = np.load(data, mmap_mode="r", allow_pickle=False)
            if arr.dtype != np.dtype("<f8") or arr.shape != (
                len(points),
                len(DESIGN),
                len(STATE),
            ):
                raise ValueError("Invalid analysis layout")
            return arr, driver
        except (OSError, KeyError, TypeError, ValueError, EOFError) as exc:
            raise StorageError(
                "Incompatible, damaged or mistimed analysis checkpoint"
            ) from exc

    def blocks(
        self,
        points: gp.GeoDataFrame,
        valid: datetime,
        *,
        block_points: int = 256,
        epoch: datetime | None = None,
        threads: int = 1,
    ) -> Iterable[tuple[Balanced, xr.DataArray]]:
        """Read verified supported chunks for advancing the independent history."""
        if block_points < 1:
            raise ValueError("Require a positive block size")
        array, driver = self._open(points, valid, epoch)
        mask = points.supported.to_numpy(dtype=bool)
        edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
        for left, right in edges.reshape(-1, 2):
            for start in range(int(left), int(right), block_points):
                batch = replace(driver, first_row=start, threads=threads)
                end = min(start + block_points, int(right))
                frame = points.iloc[start:end]
                state = xr.DataArray(
                    array[start:end],
                    dims=("sample", "physical", "field"),
                    coords=dict(
                        sample=frame.sample_id.astype(str).to_numpy(),
                        physical=list(driver.draws),
                        field=list(STATE),
                    ),
                    attrs=dict(
                        valid=_hour(valid).isoformat(),
                        identity=_identity(frame, batch._settings()),
                    ),
                )
                state.attrs["digest"] = _digest(state)
                batch._validate_state(state, frame, _hour(valid))
                yield batch, state
