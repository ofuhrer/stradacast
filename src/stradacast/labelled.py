"""Small in-memory, hourly weather inputs for the standard driver."""

from datetime import UTC, datetime
from hashlib import sha256

import geopandas as gp
import numpy as np
import xarray as xr

from .grib import GRID, INSTANT, INTERVAL, MEANS, SUMS, InputError, Request

UNITS = dict(
    CLAT="degrees_north",
    CLON="degrees_east",
    HSURF="m",
    FR_LAND="1",
    T_2M="K",
    TD_2M="K",
    T_G="K",
    PS="Pa",
    CLCT="%",
    VIS="m",
    SNOWLMT="m",
    U_10M="m s-1",
    V_10M="m s-1",
    VMAX_10M="m s-1",
    **dict.fromkeys(MEANS, "W m-2"),
    **dict.fromkeys(SUMS, "mm"),
)
DIMS = ("cell", "member", "time")


def _support(field):
    if field in GRID:
        return "static"
    if field in INSTANT:
        return "instant"
    if field in SUMS:
        return "hourly amount"
    return "hourly mean" if field in MEANS else "hourly maximum"


def _times(cycle, hours):
    return np.datetime64(cycle.astimezone(UTC).replace(tzinfo=None), "ns") + np.arange(
        1, hours + 1
    ) * np.timedelta64(1, "h")


def _label(data, samples, cells):
    data = data.assign_coords(
        sample=("sample", np.asarray(samples, str)), source_cell=("sample", cells)
    )
    data.time.attrs["timezone"] = "UTC"
    for k, u in UNITS.items():
        data[k].attrs = dict(units=u, support=_support(k))
    return data


def labelled_weather(
    native: xr.Dataset, points: gp.GeoDataFrame, cells: np.ndarray
) -> xr.Dataset:
    """Convert one complete standard forcing_blocks selection to editable hourly weather."""
    if "HHL" in native:
        raise InputError("Labelled input requires standard two-dimensional weather")
    t = _times(datetime.fromisoformat(native.attrs["cycle"]), native.sizes["hour"] - 1)
    ds = (
        native[list(UNITS)]
        .isel(hour=slice(1, None))
        .rename(hour="time")
        .assign_coords(time=t)
    )
    # Preserve normalization diagnostics from packed GRIB, including unresolved amounts.
    for k in ("unresolved", "direct_adjustment"):
        ds[k] = (DIMS, native[k].values[:, :, 1:])
    return _label(ds, points.sample_id, cells)


def example_weather(
    model: str = "ch1",
    cycle: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    hours: int = 2,
    *,
    control: bool = False,
) -> xr.Dataset:
    """Synthetic weather for the installed valley point. All amounts refer to one hour."""
    req = Request(model, cycle, hours, control)
    ds = xr.Dataset(
        coords=dict(cell=[0], member=list(req.members), time=_times(cycle, hours))
    )
    values = dict(
        CLAT=47.1,
        CLON=9.45,
        HSURF=480,
        FR_LAND=1,
        TD_2M=271,
        T_G=272,
        T_2M=273
        + 0.1 * np.arange(len(req.members))[:, None]
        + np.minimum(1, np.arange(hours)),
        PS=95500,
        CLCT=65,
        VIS=2000,
        SNOWLMT=550,
        U_10M=2,
        V_10M=1,
        VMAX_10M=6,
        ASOD_S=100,
        ASWDIR_S=60,
        ASWDIFD_S=40,
        ATHD_S=300,
        TOT_PREC=0.2,
        RAIN_GSP=0.1,
        SNOW_GSP=0.1,
        GRAU_GSP=0,
    )
    for k, v in values.items():
        dims = ("cell",) if k in GRID else DIMS
        ds[k] = (
            dims,
            np.broadcast_to(v, tuple(ds.sizes[d] for d in dims)).astype(float),
        )
    return _label(ds, ["valley"], [0])


def normalize(
    ds: xr.Dataset, req: Request, points: gp.GeoDataFrame
) -> tuple[xr.Dataset, np.ndarray, str]:
    """Validate before any positional indexing. Hash the exact normalized inputs."""
    if req.advanced or set(ds.sizes) != {"sample", *DIMS}:
        raise InputError(
            "Expected sample, cell, member and time axes for standard weather"
        )
    for k in ds.sizes:
        ix = ds.indexes.get(k)
        if ix is None or not len(ix) or not ix.is_unique or ix.hasnans:
            raise InputError(f"Missing or duplicate {k} labels")
    endpoints = _times(req.cycle, req.hours)
    boundary = ds.sizes["time"] == req.hours + 1
    if boundary:
        endpoints = np.insert(endpoints, 0, endpoints[0] - np.timedelta64(1, "h"))
    if (
        ds.time.attrs.get("timezone") != "UTC"
        or not np.array_equal(ds.time, endpoints)
        or ds.member.dtype.kind not in "iu"
        or not np.array_equal(ds.member, list(req.members))
    ):
        raise InputError(
            "Expected consecutive UTC hourly endpoints and ordered weather members"
        )
    if (
        not np.array_equal(ds["sample"], points.sample_id.astype(str))
        or "source_cell" not in ds.coords
        or ds.source_cell.dims != ("sample",)
        or ds.source_cell.dtype.kind not in "iu"
        or ds.cell.dtype.kind not in "iu"
        or set(ds.cell.values) != set(ds.source_cell.values)
        or np.min(ds.cell.values) < 0
        or np.max(ds.cell.values) > np.iinfo("i4").max
    ):
        raise InputError(
            "Expected the complete prepared sample order and matching integer source cells"
        )
    if set(ds.data_vars) - set(UNITS) - {"direct_adjustment", "unresolved"}:
        raise InputError("Unrecognized weather fields")
    cells = ds.source_cell.values.astype("i8")
    native = xr.Dataset(
        coords=dict(
            cell=ds.cell.values.astype("i8"),
            member=list(req.members),
            hour=np.arange(req.hours + 1),
        ),
        attrs=dict(model=req.model, cycle=req.cycle.isoformat()),
    )
    values = {}
    for k, unit in UNITS.items():
        dims = ("cell",) if k in GRID else DIMS
        if (
            k not in ds.data_vars
            or set(ds[k].dims) != set(dims)
            or ds[k].attrs.get("units") != unit
            or ds[k].attrs.get("support") != _support(k)
        ):
            raise InputError(
                f"Require {k} in {unit} with {_support(k)} support and axes {dims}"
            )
        if ds[k].dtype.kind not in "fiu":
            raise InputError(f"Expected numeric values for {k}")
        x = ds[k].transpose(*dims).values.astype(float)
        if boundary and k in INTERVAL:
            if not np.isnan(x[..., 0]).all():
                raise InputError(
                    f"No preceding interval at the initial boundary for {k}"
                )
            x = x[..., 1:]
        if not np.isfinite(x).all() or (k in INTERVAL and np.any(x < 0)):
            raise InputError(f"Invalid or missing {k}")
        values[k] = x
    for k, lo, hi in (
        ("CLAT", -90, 90),
        ("CLON", -180, 180),
        ("CLCT", 0, 100),
        ("FR_LAND", 0, 1),
        ("PS", 20000, 120000),
        ("T_2M", 150, 350),
        ("TD_2M", 130, 350),
        ("T_G", 150, 380),
    ):
        if np.any((values[k] < lo) | (values[k] > hi)):
            raise InputError(f"Out of range {k}")
    residual = values["TOT_PREC"] - sum(values[k] for k in SUMS[1:])
    if np.any(
        abs(values["ASOD_S"] - values["ASWDIR_S"] - values["ASWDIFD_S"]) > 1e-7
    ) or np.any(residual < -1e-6):
        raise InputError("Inconsistent hourly radiation or precipitation amounts")
    values["precipitation_residual"] = residual
    for k, default in (
        ("direct_adjustment", np.zeros_like(residual)),
        ("unresolved", np.maximum(residual, 0)),
    ):
        if k in ds and set(ds[k].dims) != set(DIMS):
            raise InputError(f"Invalid {k} axes")
        x = ds[k].transpose(*DIMS).values.astype(float) if k in ds else default
        if boundary and k in ds:
            x = x[..., 1:]
        if not np.isfinite(x).all() or (
            k == "unresolved"
            and (np.any(x < 0) or not np.allclose(x, default, atol=1e-6))
        ):
            raise InputError(f"Inconsistent {k}")
        values[k] = x
    grid = sha256(native.cell.values.astype("<i8").tobytes())
    for k in GRID:
        native[k] = ("cell", values[k])
        grid.update(values[k].astype("<f8").tobytes())
    native.attrs["grid"] = "labelled-" + grid.hexdigest()
    digest = sha256(native.attrs["grid"].encode() + cells.astype("<i8").tobytes())
    digest.update(
        req.cycle.isoformat().encode()
        + req.model.encode()
        + bytes([req.hours, len(req.members)])
    )
    native.attrs["initial_endpoint"] = boundary
    for k, x in values.items():
        if k in GRID:
            continue
        left = x[..., :1] if k in INSTANT else np.full_like(x[..., :1], np.nan)
        native[k] = (
            ("cell", "member", "hour"),
            x if boundary and k in INSTANT else np.concatenate((left, x), axis=-1),
        )
        digest.update(k.encode() + native[k].values.astype("<f8").tobytes())
    native.CLCT.attrs["units"] = "%"
    return native, cells, digest.hexdigest()
