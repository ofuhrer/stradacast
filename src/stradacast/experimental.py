"""Small-batch sensitivity experiments for unknown exposure along a road interval."""

import hashlib
import json
from pathlib import Path
from typing import Literal

import geopandas as gp
import numpy as np
import shapely as sh
import xarray as xr

from .config import SCENARIOS, Physics, Scenario
from .downscaling import downscale
from .exposure import AZIMUTHS, RAY_VERSION, exposure
from .geography import LV95
from .physics import ColumnModel, cold_start

_COLUMNS = [f"horizon_{d:03}" for d in AZIMUTHS]


def _validate(points: gp.GeoDataFrame) -> None:
    if (
        points.empty
        or points.crs is None
        or points.crs.to_epsg() != LV95
        or not points.sample_id.is_unique
        or points.sample_id.isna().any()
        or not points.supported.fillna(False).all()
        or not points.structure.isin(["open", "bridge"]).all()
        or not points.length_m.gt(0).all()
        or points.road_id.isna().any()
    ):
        raise ValueError("Require unique supported LV95 road intervals")


def interval_horizons(
    points: gp.GeoDataFrame,
    roads: gp.GeoDataFrame,
    cache: Path,
    *,
    positions: int = 21,
    mode: Literal["terrain", "surface"] = "surface",
) -> xr.DataArray:
    """Read evenly spaced horizon profiles along the original 3D centrelines."""
    _validate(points)
    if type(positions) is not int or positions < 3 or positions % 2 == 0:
        raise ValueError("Use an odd number of positions including both endpoints")
    if mode not in ("terrain", "surface"):
        raise ValueError("Unknown exposure mode")
    if roads.crs is None or roads.crs.to_epsg() != LV95:
        raise ValueError("Require LV95 road centrelines")
    # Clipping can produce several pieces of one original line. Chainage still
    # refers to the original, so retain source_geometry from select_roads.
    if "source_geometry" in roads:
        roads = gp.GeoDataFrame(
            roads.drop_duplicates(["road_id", "source_geometry"]),
            geometry="source_geometry",
            crs=LV95,
        )
    lines = roads.loc[roads.road_id.isin(points.road_id)]
    if not lines.road_id.is_unique or not points.road_id.isin(lines.road_id).all():
        raise ValueError("Require one source line per selected road identifier")
    source = lines.set_index("road_id").loc[points.road_id].geometry.to_numpy()
    fraction = np.linspace(0, 1, positions)
    centre_m = points.distance_m.to_numpy()[:, None]
    distance = centre_m + points.length_m.to_numpy()[:, None] * (fraction - 0.5)
    length = sh.length(source)[:, None]
    if (
        not (sh.get_type_id(source) == 1).all()
        or not sh.has_z(source).all()
        or not np.isfinite(distance).all()
        or (distance < -1e-6).any()
        or (distance > length + 1e-6).any()
    ):
        raise ValueError("Require 3D source lines covering the complete road interval")
    locations = sh.line_interpolate_point(source[:, None], np.clip(distance, 0, length))
    centre = locations[:, positions // 2]
    if not (
        sh.distance(centre, points.geometry.to_numpy()) <= 1e-3
    ).all() or not np.allclose(sh.get_z(centre), points.elevation, atol=0.001, rtol=0):
        raise ValueError("Road line and stored midpoint disagree")
    z = sh.get_z(locations.ravel())
    if not np.isfinite(z).all():
        raise ValueError("Incomplete centreline elevations")
    sites = gp.GeoDataFrame(
        dict(elevation=z), geometry=sh.force_2d(locations.ravel()), crs=LV95
    )
    rays, sources = exposure(sites, cache, mode)
    if rays.terrain_incomplete.any() or (
        mode == "surface" and rays.local_incomplete.any()
    ):
        raise ValueError("Incomplete horizon coverage along interval")
    return xr.DataArray(
        rays[_COLUMNS].to_numpy().reshape(len(points), positions, len(AZIMUTHS)),
        dims=("sample", "position", "azimuth"),
        coords=dict(
            sample=("sample", points.sample_id.to_numpy()),
            position=fraction,
            azimuth=AZIMUTHS,
        ),
        name="horizon",
        attrs=dict(
            units="degree",
            mode=mode,
            algorithm=RAY_VERSION,
            sources=json.dumps(sources, sort_keys=True),
        ),
    )


def interval_forecast(
    native: xr.Dataset,
    points: gp.GeoDataFrame,
    cells: np.ndarray,
    horizons: xr.DataArray,
    *,
    physics: Physics,
    scenario: Scenario = "natural",
    minutes: int = 60,
    threads: int = 1,
    thermal_sensitivity: bool = False,
) -> xr.Dataset:
    """Cold-start pavement temperatures, keeping location distinct from weather.

    With thermal_sensitivity=True, cross the configured and air-based dry
    starts with two exchange assumptions. Each combination uses the same
    weather trajectories and scenario. Summary fields use equal weights.
    """
    if type(thermal_sensitivity) is not bool:
        raise ValueError("thermal_sensitivity must be a boolean")
    _validate(points)
    n = horizons.sizes.get("position", 0)
    if (
        horizons.dims != ("sample", "position", "azimuth")
        or n < 3
        or n % 2 == 0
        or not np.array_equal(horizons["sample"], points.sample_id)
        or not np.array_equal(horizons["azimuth"], AZIMUTHS)
        or not np.allclose(
            horizons["position"], np.linspace(0, 1, n), rtol=0, atol=1e-7
        )
        or horizons.attrs.get("units") != "degree"
        or not np.isfinite(horizons.values).all()
        or np.any((horizons.values < 0) | (horizons.values > 90))
    ):
        raise ValueError(
            "Require ordered sample, position and azimuth horizons in degrees"
        )
    if (
        cells.shape != (len(points),)
        or scenario not in SCENARIOS
        or type(threads) is not int
        or threads < 1
    ):
        raise ValueError("Check cell mapping, scenario and thread count")
    model = ColumnModel(physics)
    # Keep the original weather, geography and material fixed. Copy the
    # pavement field so the full solver outputs can be released each iteration.
    angles_by_position = np.asarray(horizons.values)
    metadata = {}

    def solve(
        x: xr.Dataset, local: gp.GeoDataFrame, initial: np.ndarray | None
    ) -> xr.DataArray:
        output, _ = model.simulate(x, local, scenario, initial, minutes, threads)
        metadata.update(output.attrs)
        return output.pavement_temperature.copy(deep=True)

    runs = []
    for j in range(n):
        local = points.copy()
        angles = angles_by_position[:, j]
        local[_COLUMNS] = angles
        local["sky_view"] = np.mean(np.cos(np.radians(angles)) ** 2, axis=1)
        forcing = downscale(native, local, cells)

        if not thermal_sensitivity:
            runs.append(solve(forcing, local, None))
            continue

        # Change only the speed used for turbulent transfer. Keep the
        # atmospheric trajectory and the original wind components intact.
        speeds = xr.IndexVariable("mixing_speed", [0.0, 3.0], attrs={"units": "m s-1"})
        stirred = forcing.assign(wind_speed=np.hypot(forcing.wind_speed, 3.0))
        air = cold_start(forcing.assign(ground_temperature=forcing.air_temperature))
        profiles = xr.IndexVariable("profile", [physics.cold_profile, "air"])
        runs.append(
            xr.concat(
                [
                    xr.concat(
                        [solve(forcing, local, state), solve(stirred, local, state)],
                        dim=speeds,
                        join="exact",
                    )
                    for state in (None, air)
                ],
                dim=profiles,
                join="exact",
            )
        )
    axes = ["member", "position"]
    if thermal_sensitivity:
        axes[1:1] = ["profile", "mixing_speed"]
    t = xr.concat(runs, dim=horizons["position"], join="exact").transpose(
        "sample", "member", "time", *axes[1:]
    )
    t.attrs = {"units": "degC"}
    ds = xr.Dataset(
        dict(
            pavement_temperature=t,
            temperature_mean=t.mean(axes),
            subzero_fraction=(t < 0).mean(axes),
        )
    )
    ds.temperature_mean.attrs["units"] = "degC"
    ds.subzero_fraction.attrs["units"] = "1"
    # Total variance, conditioning first on weather, then (optionally)
    # on start profile and stirring. Position is the innermost axis.
    field = t
    names = {
        "member": "weather",
        "profile": "profile",
        "mixing_speed": "mixing",
        "position": "exposure",
    }
    for j in reversed(range(len(axes))):
        axis = axes[j]
        variance = field.var(axis)
        if j:
            variance = variance.mean(axes[:j])
        ds[names[axis] + "_variance"] = variance.assign_attrs(units="K2")
        field = field.mean(axis)
    if thermal_sensitivity:
        ds.attrs["thermal_weighting"] = "uniform discrete profiles and mixing speeds"
    ds.attrs.update(
        metadata,
        cycle=native.attrs["cycle"],
        model=native.attrs["model"],
        physics=physics.model_dump_json(),
        initialization="cold",
        horizon_sha256=hashlib.sha256(
            angles_by_position.astype("<f8", copy=False).tobytes()
        ).hexdigest(),
        position_weighting="uniform discrete",
        status="experimental, uncalibrated",
    )
    return ds
