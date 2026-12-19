"""Drive independent comparators with the minute forcing seen by the road column."""

import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from stradacast.downscaling import SIGMA, vapour_pressure


# Native-endian records shared only by the local Python and Fortran processes.
def minute_inputs(ds, points):
    n, m, hours = len(points), ds.sizes["member"], ds.sizes["hour"] - 1
    if not 1 <= hours <= 120 or not np.array_equal(
        ds["sample"].values, points.sample_id
    ):
        raise ValueError("Check paired sample order and forecast period")
    steps = hours * 60
    minute = np.arange(steps)
    h = minute // 60
    weight = (minute % 60 + 0.5) / 60

    def instant(name):
        x = ds[name].values
        return x[..., h] * (1 - weight) + x[..., h + 1] * weight

    def interval(name):
        return ds[name].values[..., h + 1]

    air = instant("air_temperature")
    q = instant("specific_humidity")
    vapour = q * instant("pressure") / (0.622 + 0.378 * q)
    ratio = np.log(vapour / 611.2)
    dew = 243.5 * ratio / (17.67 - ratio)
    rh = 100 * vapour / vapour_pressure(air)
    direct = interval("direct") * ds.beam_factor.values[:, None, minute // 5]
    sw = direct + (interval("diffuse") + interval("reflected"))
    rain, solid = interval("rain"), interval("solid")
    records = np.empty(
        (n, m),
        dtype=[
            ("lat", "=f8"),
            ("lon", "=f8"),
            ("met", "=f8", (8, steps)),
            ("phase", "=i4", (steps,)),
        ],
    )
    records["lat"] = points.lat.to_numpy()[:, None]
    records["lon"] = points.lon.to_numpy()[:, None]
    # RoadSurf distinguishes rain, sleet and snow. For a mixed hour choose
    # the closest available solid fraction (0, 1/2 or 1).
    total = rain + solid
    records["phase"] = np.select(
        [total == 0, solid < 0.25 * total, solid > 0.75 * total], [0, 1, 3], default=2
    )
    fields = [
        air,
        dew,
        instant("wind_speed"),
        rh,
        total,
        sw,
        interval("longwave"),
        direct,
    ]
    for i, field in enumerate(fields):
        records["met"][:, :, i, :] = field
    if (
        not all(np.isfinite(records[key]).all() for key in ("lat", "lon", "met"))
        or np.any(rain < 0)
        or np.any(solid < 0)
    ):
        raise ValueError("Invalid comparator forcing")
    return records


def slab(records):
    """Dry lumped pavement, initialized from the first air temperature."""
    met = records["met"]
    air, sw, lw = (met[:, :, i, :] for i in (0, 5, 6))
    t = air[..., 0].copy()
    result = np.empty((*t.shape, air.shape[-1] // 60))
    for k in range(air.shape[-1]):
        t += (
            60
            * (
                0.88 * sw[..., k]
                + 0.95 * (lw[..., k] - SIGMA * (t + 273.15) ** 4)
                + 12 * (air[..., k] - t)
            )
            / 120000
        )
        if (k + 1) % 60 == 0:
            result[..., k // 60] = t
    if not np.isfinite(result).all():
        raise ValueError("Invalid slab temperature")
    return result


def roadsurf(binary: Path, records: np.ndarray, cycle: datetime):
    """Run an isolated, uncoupled batch. Output order matches sample, member, hour."""
    steps = records["phase"].shape[-1]
    times = [cycle + timedelta(minutes=k, seconds=30) for k in range(steps)]
    dates = np.array([t.timetuple()[:6] for t in times], dtype="=i4")
    with TemporaryDirectory() as folder:
        with (Path(folder) / "weather.bin").open("wb") as file:
            np.asarray([steps, records.size], dtype="=i4").tofile(file)
            dates.T.tofile(file)
            records.tofile(file)
        subprocess.run(
            [binary.resolve(), "--batch"],
            cwd=folder,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        raw = np.fromfile(Path(folder) / "hourly.bin", dtype="=f8")
    if raw.size != records.size * 6 * (steps // 60) or not np.isfinite(raw).all():
        raise ValueError("Incomplete RoadSurf output")
    values = raw.reshape(*records.shape, 6, steps // 60)
    if (np.abs(values[:, :, 0, :]) > 100).any() or (
        values[:, :, 1:, :] < -1.0e-8
    ).any():
        raise ValueError("Invalid RoadSurf temperature or storage")
    return values
