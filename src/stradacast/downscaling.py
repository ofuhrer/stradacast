"""Local atmosphere, solar geometry and conservative phase partition."""

from datetime import datetime

import geopandas as gp
import numpy as np
import xarray as xr

from .exposure import AZIMUTHS
from .snow import classify_limit, wet_bulb

K0 = 273.15
SIGMA = 5.670374419e-8
DIMS = ("sample", "member", "hour")


def vapour_pressure(t: np.ndarray) -> np.ndarray:
    """Magnus saturation pressure over water in Pa for Celsius input."""
    return 611.2 * np.exp(17.67 * t / (t + 243.5))


def _solar(points: gp.GeoDataFrame, start: datetime, hours: int):
    times = np.arange(hours * 12) / 12 + start.hour + 1 / 24
    gamma = 2 * np.pi / 365 * (start.timetuple().tm_yday - 1 + (times - 12) / 24)
    return _sun_angles(points, times, gamma)


def _sun_angles(points: gp.GeoDataFrame, times: np.ndarray, gamma: np.ndarray):
    """Solar angles given UTC hours and fractional-year angles in radians."""
    correction = 229.18 * (
        0.000075
        + 0.001868 * np.cos(gamma)
        - 0.032077 * np.sin(gamma)
        - 0.014615 * np.cos(2 * gamma)
        - 0.040849 * np.sin(2 * gamma)
    )
    dec = (
        0.006918
        - 0.399912 * np.cos(gamma)
        + 0.070257 * np.sin(gamma)
        - 0.006758 * np.cos(2 * gamma)
        + 0.000907 * np.sin(2 * gamma)
        - 0.002697 * np.cos(3 * gamma)
        + 0.00148 * np.sin(3 * gamma)
    )
    angle = np.radians(
        times * 15 + correction / 4 + points.lon.to_numpy()[:, None] - 180
    )
    lat = np.radians(points.lat.to_numpy()[:, None])
    sine = np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(angle)
    return gamma, angle, lat, dec, sine


def sunshine(
    points: gp.GeoDataFrame, start: datetime, hours: int
) -> tuple[np.ndarray, np.ndarray]:
    """Five-minute solar midpoints. 0 dark, 1 screened, 2 direct sun."""
    _, angle, lat, dec, sine = _solar(points, start, hours)
    azimuth = (
        180
        + np.degrees(
            np.arctan2(
                np.sin(angle), np.cos(angle) * np.sin(lat) - np.tan(dec) * np.cos(lat)
            )
        )
    ) % 360
    ix = np.rint(azimuth / 15).astype(int) % 24
    terrain = np.take_along_axis(
        points[[f"horizon_{d:03}" for d in AZIMUTHS]].to_numpy(), ix, axis=1
    )
    flag = np.where(
        sine <= 0, 0, np.where(sine <= np.sin(np.radians(terrain)), 1, 2)
    ).astype("u1")
    potential = np.maximum(0, sine).reshape(len(points), hours, 12)
    mean = potential.mean(axis=-1, keepdims=True)
    weight = np.divide(
        potential, mean, out=np.zeros_like(potential), where=mean > 0
    ).reshape(flag.shape)
    return flag, np.where(flag == 2, weight, 0)


def partition(
    total: np.ndarray,
    rain: np.ndarray,
    snow: np.ndarray,
    unresolved: np.ndarray,
    tw: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Normalize small packing differences. Apply a wet-bulb ramp to unknown mass only."""
    resolved = rain + snow
    fraction = np.divide(rain, resolved, out=np.zeros_like(total), where=resolved > 0)
    unknown = np.where(resolved > 0, np.minimum(total, unresolved), total)
    liquid = (total - unknown) * fraction + unknown * np.clip((tw + 0.5) / 2, 0, 1)
    return liquid, np.maximum(0, total - liquid)


def downscale(
    native: xr.Dataset, points: gp.GeoDataFrame, cells: np.ndarray
) -> xr.Dataset:
    """Project a batch onto sites, with one grid selection for every member."""
    match = native.indexes["cell"].get_indexer(cells)
    if (match < 0).any():
        raise ValueError("Missing native cell")
    out = xr.Dataset(
        coords={
            "sample": points.sample_id.to_numpy(dtype=str),
            "member": native.member.values,
            "hour": native.hour.values,
        },
        attrs=native.attrs,
    )

    def v(name):
        return native[name].values[match]

    dz = points.elevation.to_numpy()[:, None, None] - v("HSURF")[:, None, None]
    ta = v("T_2M")
    p = v("PS") * np.exp(-9.80665 * dz / (287.05 * ta))
    e = vapour_pressure(v("TD_2M") - K0)
    q = 0.622 * e / (v("PS") - 0.378 * e)
    lapse = -0.0065
    max_wet = None
    if "HHL" in native:
        h = native.HHL.values
        z = (h[:, :-1] + h[:, 1:]) / 2
        if not np.isfinite(h).all() or np.any(np.diff(h, axis=-1) >= 0):
            raise ValueError("Nonmonotonic interface heights")
        base = native.T.values
        depth = (z[:, -5] - z[:, -1])[:, None, None]
        lapse = np.clip((base[..., -5] - base[..., -1]) / depth, -0.01, 0.01)[match]
        humidity = native.QV.values
        if (
            not np.isfinite(base).all()
            or np.any(base <= 0)
            or not np.isfinite(humidity).all()
            or np.any((humidity < 0) | (humidity >= 1))
            or not np.isfinite(native.P.values).all()
            or np.any(native.P.values <= 0)
        ):
            raise ValueError("Invalid T, QV or P profile")
        gradient = ((humidity[..., -5] - humidity[..., -1]) / depth)[match]
        q = np.clip(q + gradient * np.clip(dz, -300, 300), 0.5 * q, 1.5 * q)
        prof = wet_bulb(base, native.P.values, humidity)
        max_wet = np.max(np.where(z[:, None, None, :] < 8000, prof, -np.inf), axis=-1)[
            match
        ]
    correction = np.clip(dz * lapse, -5.0, 5.0)
    t = ta + correction
    e = np.minimum(vapour_pressure(t - K0), q * p / (0.622 + 0.378 * q))
    q = 0.622 * e / (p - 0.378 * e)
    u = np.log(e / 611.2)
    td = 243.5 * u / (17.67 - u)
    tw = wet_bulb(t, p, q)
    sky = points.sky_view.to_numpy()[:, None, None]
    sw = v("ASOD_S")
    total = v("TOT_PREC")
    liquid, solid = partition(
        total, v("RAIN_GSP"), v("SNOW_GSP") + v("GRAU_GSP"), v("unresolved"), tw
    )
    uu, vv = v("U_10M"), v("V_10M")
    speed = np.hypot(uu, vv)
    bearing = np.deg2rad(points.bearing.to_numpy(dtype=float)[:, None, None])
    limit = v("SNOWLMT")
    fields = {
        "native_air_temperature": ta - K0,
        "native_ground_temperature": v("T_G") - K0,
        "temperature_correction": np.broadcast_to(correction, t.shape),
        "local_lapse_rate": np.broadcast_to(lapse, t.shape),
        "air_temperature": t - K0,
        "ground_temperature": v("T_G") + correction - K0,
        "dew_point": td,
        "wet_bulb": tw,
        "relative_humidity": 100 * e / vapour_pressure(t - K0),
        "pressure": p,
        "specific_humidity": q,
        "wind_u": uu,
        "wind_v": vv,
        "wind_speed": speed,
        "wind_direction": np.where(
            speed < 0.1, np.nan, np.degrees(np.arctan2(-uu, -vv)) % 360
        ),
        "gust": v("VMAX_10M"),
        "crosswind": np.abs(uu * np.cos(bearing) - vv * np.sin(bearing)),
        "cloud_cover": v("CLCT"),
        "visibility": v("VIS"),
        "snowfall_limit": limit,
        "snowfall_limit_flag": classify_limit(
            limit, v("CLAT")[:, None, None], v("CLON")[:, None, None], max_wet
        ),
        "precipitation": total,
        "rain": liquid,
        "solid": solid,
        "unresolved": v("unresolved"),
        "precipitation_residual": v("precipitation_residual"),
        "phase": np.select(
            [total <= 1e-6, v("unresolved") > 1e-6, liquid <= 1e-6, solid <= 1e-6],
            [0, 4, 2, 1],
            default=3,
        ).astype("u1"),
        "direct_adjustment": v("direct_adjustment"),
        "direct": v("ASWDIR_S"),
        "diffuse": v("ASWDIFD_S") * sky,
        "reflected": sw * (1 - sky) * 0.2,
        "longwave": v("ATHD_S") * sky + (1 - sky) * SIGMA * t**4,
    }
    for name, x in fields.items():
        out[name] = (DIMS, x)
    flag, factor = sunshine(
        points, datetime.fromisoformat(native.attrs["cycle"]), native.sizes["hour"] - 1
    )
    out["sun"] = (("sample", "slot"), flag)
    out["beam_factor"] = (("sample", "slot"), factor)
    out["bearing_rad"] = ("sample", bearing[:, 0, 0])
    out["elevation_difference"] = ("sample", dz[:, 0, 0])
    out["mapping_uncertain"] = (
        "sample",
        (np.abs(dz[:, 0, 0]) > 300) | (v("FR_LAND") < 0.5),
    )
    return out
