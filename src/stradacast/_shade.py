"""Small-batch experiment in partial illumination within road intervals."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256

import geopandas as gp
import numpy as np
import xarray as xr

from .downscaling import SIGMA, _sun_angles
from .ensemble import DESIGN, Balanced
from .exposure import AZIMUTHS
from .geography import TO_METRES

_VERSION = "/partial-shade-1"


def _profiles(data: xr.DataArray) -> np.ndarray:
    """Sort independently at each heading, retaining all five spatial ranks."""
    if (
        data.dims != ("sample", "position", "azimuth")
        or any(d not in data.indexes for d in data.dims)
        or not data.indexes["sample"].is_unique
        or data.indexes["sample"].hasnans
        or data.sizes["position"] != 5
        or not np.allclose(data.position, np.linspace(0, 1, 5), atol=1e-7, rtol=0)
        or data.attrs.get("units") != "degree"
        or data.dtype.kind not in "fiu"
        or not (
            np.array_equal(data.azimuth, AZIMUTHS)
            or np.array_equal(data.azimuth, np.arange(360))
        )
    ):
        raise ValueError(
            "Require five ordered positions and 24 or 360 LV95 horizons in degrees"
        )
    values = np.asarray(data.values, dtype="<f8")
    if not np.isfinite(values).all() or np.any((values < 0) | (values > 90)):
        raise ValueError("Horizon angles must be finite and between 0 and 90 degrees")
    if values.shape[-1] == 24:
        # Interpolate each position before ranking. Coarse rays cannot recover
        # narrow obstructions between sampled headings.
        return np.sort(_interpolate(values, np.arange(360) / 15), axis=1)
    return np.sort(values, axis=1)


def _interpolate(profile, index):
    left = np.floor(index).astype(int)
    f = index - left
    n = profile.shape[-1]
    lo = np.take_along_axis(
        profile,
        np.broadcast_to(left % n, (*profile.shape[:-1], index.shape[-1])),
        axis=-1,
    )
    hi = np.take_along_axis(profile, np.broadcast_to((left + 1) % n, lo.shape), axis=-1)
    return lo + (hi - lo) * f


def _minutes(points: gp.GeoDataFrame, start: datetime, hours: int):
    # Re-anchor each hour for chunk-independent geometry across New Year.
    h = start.hour + np.arange(hours)
    tod = (h % 24)[:, None] + (np.arange(60) + 0.5) / 60
    doy = np.array(
        [(start + timedelta(hours=j)).timetuple().tm_yday for j in range(hours)]
    )
    gamma = (2 * np.pi / 365 * (doy[:, None] - 1 + (tod - 12) / 24)).ravel()
    _, ha, lat, dec, sine = _sun_angles(points, tod.ravel(), gamma)
    lon, latitude = points.lon.to_numpy(), points.lat.to_numpy()
    x, y = TO_METRES.transform(lon, latitude)
    x1, y1 = TO_METRES.transform(lon, latitude + 0.0001)
    north = np.degrees(np.arctan2(x1 - x, y1 - y))[:, None]
    az = (
        180
        + np.rad2deg(
            np.arctan2(np.sin(ha), np.cos(ha) * np.sin(lat) - np.tan(dec) * np.cos(lat))
        )
        + north
    ) % 360
    return az, np.maximum(0, sine)


def _illumination(az, sine, profiles, sky):
    n = len(az)
    total = sine.reshape(n, -1, 60).mean(2, keepdims=True)
    daylight = sine.reshape(n, -1, 5).max(2) > 0
    factors = []
    for rank in range(5):
        angle = _interpolate(profiles[:, rank], az)
        visible = sine > np.sin(np.radians(angle))
        lit = (sine * visible).reshape(n, -1, 12, 5).mean(3)
        factors.append(
            np.divide(lit, total, out=np.zeros_like(lit), where=total > 0).reshape(
                n, -1
            )
        )
    # Share the median equally between the brighter and darker halves.
    result = {}
    for sign in (-1, 1):
        factor = 0.4 * (factors[2 + 2 * sign] + factors[2 + sign]) + 0.2 * factors[2]
        flag = np.where(factor > 0, 2, daylight).astype("u1")
        view = np.mean(np.cos(np.radians(sky[:, 2 + sign])) ** 2, axis=1)[:, None, None]
        result[sign] = (flag, factor, view)
    return result


@dataclass(frozen=True)
class PartialShade(Balanced):
    """Opt-in Balanced experiment with five along-road horizon profiles per sample.

    Supply labelled horizons in degrees from interval_horizons with positions=5,
    or equivalent one-degree profiles. Optional sky_horizons describe a separate
    five-position footprint for diffuse, reflected and longwave radiation.
    Use the same geometry for history and forecast. Intended for small batches.
    """

    horizons: xr.DataArray = field(kw_only=True, repr=False, compare=False)
    sky_horizons: xr.DataArray | None = field(
        default=None, kw_only=True, repr=False, compare=False
    )
    _geometry: str = field(init=False, repr=False)
    _beam: np.ndarray = field(init=False, repr=False, compare=False)
    _sky: np.ndarray = field(init=False, repr=False, compare=False)
    _ids: tuple = field(init=False, repr=False)

    def __post_init__(self):
        super().__post_init__()
        beam = _profiles(self.horizons)
        sky = beam
        if self.sky_horizons is not None:
            sky = _profiles(self.sky_horizons)
            if not np.array_equal(self.horizons["sample"], self.sky_horizons["sample"]):
                raise ValueError("Sky and beam sample order must agree")
        beam.flags.writeable = sky.flags.writeable = False
        digest = sha256()
        for array in (beam, sky):
            digest.update(array.astype("<f8", copy=False).tobytes())
        object.__setattr__(self, "_ids", tuple(self.horizons["sample"].values))
        object.__setattr__(self, "_beam", beam)
        object.__setattr__(self, "_sky", sky)
        object.__setattr__(self, "_geometry", digest.hexdigest())
        object.__setattr__(self, "design", self.design + _VERSION)

    def _settings(self):
        settings = super()._settings()
        settings["design"] += _VERSION
        settings["horizon_sha256"] = self._geometry
        return settings

    def _inputs(self, native, points, cells, start, history):
        if not np.array_equal(points.sample_id, self._ids):
            raise ValueError("Horizon sample order differs from points")
        idx = native.indexes["cell"].get_indexer(cells)
        if (idx < 0).any():
            raise ValueError("Missing atmosphere")
        toa = native.ASOD_S.values[idx, :, 1:]
        az, sine = _minutes(points, start, native.sizes["hour"] - 1)
        terms = _illumination(az, sine, self._beam, self._sky)
        for label, (model, local, w) in zip(
            self.draws,
            super()._inputs(native, points, cells, start, history),
            strict=True,
        ):
            traffic, pavement, _, _, stir = DESIGN[label]
            flag, beam, sky = terms[traffic * pavement]
            w["beam_factor"].data = beam
            w["sun"].data = flag
            # Balance beam-only and coupled paths over all sixteen draws.
            if traffic * (1 if stir else -1) > 0:
                old = local.sky_view.to_numpy()[:, None, None]
                if np.any(old <= 0) or np.any(old > 1):
                    raise ValueError("Invalid diffuse sky fraction")
                d = w.direct.values[:, :, 1:]
                b = w.diffuse.values[:, :, 1:] / old
                scattered = b * np.divide(
                    d, toa, out=np.zeros_like(d), where=toa > 0
                ).clip(0, 1)
                w.reflected.values[:, :, 1:] = 0.2 * (1 - sky) * (d + b)
                w.direct.values[:, :, 1:] = d + scattered
                w.diffuse.values[:, :, 1:] = (b - scattered) * sky
                blackbody = SIGMA * (w.air_temperature.values + 273.15) ** 4
                w.longwave.data = blackbody + (w.longwave.values - blackbody) * (
                    sky / old
                )
            yield model, local, w
