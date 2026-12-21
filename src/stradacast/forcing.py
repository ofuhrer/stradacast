"""Loader protocols and native, hourly, member-preserving fields."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import numpy as np
import xarray as xr

from .config import Weather
from .grib import (
    GRID,
    INSTANT,
    INTERVAL,
    MEANS,
    SUMS,
    InputError,
    Key,
    Message,
    Request,
    files,
    index,
    interval,
)

Inventory = dict[Key, Message]


class Loader(Protocol):
    def load(self, request: Request, source: Weather) -> Inventory: ...


class Directory:
    def load(self, request: Request, source: Weather) -> Inventory:
        return index(request, files(source.path, source.pattern))


class OpenData:
    def load(self, request: Request, source: Weather) -> Inventory:
        return index(request, request.download(source.path))


@contextmanager
def inputs(
    request: Request, source: Weather, loader: Loader | None = None
) -> Generator[Inventory, None, None]:
    """Keep a nonpersistent download alive exactly as long as the caller needs."""
    if source.cache == "cells":
        raise ValueError("Use Forecast with a prepared network for the cells cache")
    loader = loader or (Directory() if source.loader == "directory" else OpenData())
    if source.loader == "ogd" and not source.cache:
        with TemporaryDirectory() as tmp:
            yield loader.load(request, source.model_copy(update={"path": Path(tmp)}))
    else:
        yield loader.load(request, source)


def normalized(
    request: Request, messages: Inventory, indices: np.ndarray
) -> xr.Dataset:
    """Densify one native cell selection. Hour zero has no preceding interval."""
    dims = ("cell", "member", "hour")
    shape = (len(indices), len(request.members), request.hours + 1)
    ds = xr.Dataset(
        coords=dict(
            cell=indices,
            member=list(request.members),
            hour=np.arange(request.hours + 1),
        )
    )
    ds.attrs.update(
        cycle=request.cycle.isoformat(),
        model=request.model,
        grid=messages["CLAT", 0, 0].grid,
    )
    for f in GRID:
        ds[f] = ("cell", messages[f, 0, 0].read(indices))
    data = {
        f: np.full(shape, np.nan)
        for f in INSTANT
        + INTERVAL
        + (
            "direct_adjustment",
            "precipitation_residual",
            "unresolved",
        )
    }
    # Keep at most one raw value vector per cumulative field and member.
    # A new normalization call (including each spill batch) starts empty.
    previous: dict[Key, np.ndarray] = {}
    for h in range(1, request.hours + 1):
        for m in request.members:
            for f in INSTANT:
                data[f][:, m, h] = messages[f, h, m].read(indices)
            bounds = {}
            for f in INTERVAL:
                x, err = interval(messages, f, h, m, indices, _previous=previous)
                bounds[f] = err
                if f != "ASWDIR_S" and np.any(x < -err - 1e-8):
                    raise InputError(
                        f"Negative {f} beyond packing error at +{h}, member {m}"
                    )
                data[f][:, m, h] = x

            def residual(fields, data=data, h=h, m=m):
                return data[fields[0]][:, m, h] - sum(
                    data[f][:, m, h] for f in fields[1:]
                )

            p = residual(SUMS)
            tol = sum(bounds[f] for f in SUMS) + 1.0e-8
            if np.any(p < -tol) or np.any(
                abs(residual(MEANS[:3])) > sum(bounds[f] for f in MEANS[:3]) + 1e-8
            ):
                raise InputError(
                    f"Invalid radiation or precipitation closure at +{h}, member {m}"
                )
            raw_beam = data["ASWDIR_S"][:, m, h].copy()
            for f in INTERVAL:
                data[f][:, m, h] = np.maximum(0, data[f][:, m, h])
            # ICON can redistribute cumulative direct and diffuse radiation.
            # Project the split onto the feasible interval only after validating
            # raw closure, preserving the total flux before terrain corrections.
            total = data["ASOD_S"][:, m, h]
            beam = np.minimum(data["ASWDIR_S"][:, m, h], total)
            data["direct_adjustment"][:, m, h] = beam - raw_beam
            data["ASWDIR_S"][:, m, h] = beam
            data["ASWDIFD_S"][:, m, h] = total - beam
            data["precipitation_residual"][:, m, h] = p
            data["unresolved"][:, m, h] = np.where(p > tol, p, 0)
    del previous
    # The left boundary is an integration aid, never an ICON analysis.
    # Repeat the first prediction for instantaneous values only. Amounts
    # and fluxes at index 1 already describe the full first hour.
    for f in INSTANT:
        data[f][:, :, 0] = data[f][:, :, 1]
    for f, x in data.items():
        if f != "SNOWLMT" and not np.isfinite(x[..., int(f not in INSTANT) :]).all():
            raise InputError(f"Nonfinite {f}")
        ds[f] = (dims, x)
        ds[f].attrs["support"] = "instant" if f in INSTANT else "preceding hour"
    if request.advanced:
        for f in ("T", "P", "QV", "HHL"):
            levels = range(1, 82 if f == "HHL" else 81)
            if f == "HHL":
                ds[f] = (
                    ("cell", "interface"),
                    np.stack(
                        [messages[f"{f}:{k}", 0, 0].read(indices) for k in levels],
                        axis=-1,
                    ),
                )
            else:
                x = np.empty((*shape, 80))
                for h in range(1, request.hours + 1):
                    for m in request.members:
                        for k in levels:
                            x[:, m, h, k - 1] = messages[f"{f}:{k}", h, m].read(indices)
                x[:, :, 0, :] = x[:, :, 1, :]
                if not np.isfinite(x).all():
                    raise InputError(f"Nonfinite profile {f}")
                ds[f] = ((*dims, "level"), x)
    ds.CLCT.attrs["units"] = "%"
    return ds
