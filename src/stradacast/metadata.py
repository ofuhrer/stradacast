"""Metadata shared by labeled member arrays, event definitions and the manifest."""

import geopandas as gp
import numpy as np
import xarray as xr

from .config import Physics
from .physics import DIAGNOSTICS, EXTRA_DIAGNOSTICS, THERMAL_FLUX

MET_DIAGNOSTICS = (
    "native_air_temperature",
    "native_ground_temperature",
    "temperature_correction",
    "local_lapse_rate",
)
STANDARD_NAMES = {
    "native_air_temperature": "air_temperature",
    "air_temperature": "air_temperature",
    "dew_point": "dew_point_temperature",
    "wind_speed": "wind_speed",
    "wind_direction": "wind_from_direction",
    "relative_humidity": "relative_humidity",
    "specific_humidity": "specific_humidity",
    "visibility": "visibility_in_air",
    "pressure": "surface_air_pressure",
    "cloud_cover": "cloud_area_fraction",
}
ACCUMULATIONS = {
    "precipitation",
    "rain",
    "solid",
    "precipitation_residual",
    "unresolved",
    *DIAGNOSTICS[7:15],
    *(set(EXTRA_DIAGNOSTICS) - set(THERMAL_FLUX)),
}
MEANS = {
    "direct",
    "diffuse",
    "longwave",
    "reflected",
    "precipitation_intensity",
    *DIAGNOSTICS[:7],
    *THERMAL_FLUX,
}
LAYER_FIELDS = (
    "pavement_temperature",
    "temperature_l2",
    "temperature_l3",
    "temperature_l4",
)
COVERAGE = {
    "units": "1",
    "flag_values": [0, 1, 2],
    "flag_meanings": "unavailable partial complete",
}
CODE_LABELS = {
    "phase": "dry rain solid mixed unresolved",
    "sun": "dark screened illuminated",
    "snowfall_limit_flag": "resolved likely_below_terrain unresolved below_lowest_level",
}


def time_support(name: str, minutes: int) -> dict:
    """All valid times are the right endpoints of their output intervals."""
    if name in ("direct_adjustment", "gust"):
        method = "maximum" if name == "gust" else "mean"
        return dict(
            support="preceding native hour " + method,
            statistic=method,
            interval_minutes=60,
            source_end="valid time rounded up to the next whole UTC hour, exact hours unchanged",
        )
    if name in MEANS:
        method = "mean"
    elif name in ACCUMULATIONS:
        method = "sum"
    elif name in DIAGNOSTICS[-3:]:
        method = "maximum"
    elif name in ("process", "phase"):
        method = "bitwise_or" if name == "process" else "native_hour_class"
    elif name == "sun":
        return dict(
            support="last five-minute midpoint", statistic="point", offset_seconds=-150
        )
    else:
        result = dict(support="valid instant", statistic="point")
        if name in ("snowfall_limit", "snowfall_limit_flag"):
            result["sampling"] = (
                "nearest positive native endpoint, ties to the later hour"
            )
        return result
    return dict(support="output interval", statistic=method, interval_minutes=minutes)


def quality(
    points: gp.GeoDataFrame, physics: Physics, forcing: xr.Dataset, cells: np.ndarray
) -> xr.Dataset:
    """Report spatial assumptions, native grid lookup and thermal control volumes."""
    deck = (points.structure.to_numpy() == "bridge") | (physics.material == "deck")
    thickness = np.where(
        deck[:, None],
        physics.deck.thickness_m,
        getattr(physics, physics.material).thickness_m,
    )
    depth = np.cumsum(thickness, axis=1) - 0.5 * thickness
    reason = np.select(
        [points.structure == "tunnel", points.structure == "covered"], [1, 2], default=0
    ).astype("u1")
    q = xr.Dataset(
        coords={"sample": forcing["sample"], "layer": np.arange(1, 5, dtype="u1")}
    )
    q["layer_depth"] = (
        ("sample", "layer"),
        depth,
        dict(
            units="m",
            positive="down",
            reference="top of pavement",
            location="layer centre",
            fields=LAYER_FIELDS,
        ),
    )
    q["source_cell"] = ("sample", cells, dict(units="1", index_base=0))
    q["elevation_difference"] = (
        "sample",
        forcing.elevation_difference.values,
        dict(units="m", description="road minus ICON terrain"),
    )
    q["coverage_reason"] = (
        "sample",
        reason,
        dict(
            units="1", flag_values=[0, 1, 2], flag_meanings="supported tunnel covered"
        ),
    )
    flags = {
        "supported": points.supported,
        "mapping_uncertain": forcing.mapping_uncertain,
        "terrain_incomplete": points.terrain_incomplete,
        "local_incomplete": points.local_incomplete,
        "missing_bearing": points.bearing.isna(),
        "near_portal": points.portal,
        "assumed_construction": np.ones(len(points), bool),
        "deck_profile": deck,
    }
    for name, values in flags.items():
        q[name] = (
            "sample",
            np.asarray(values, dtype="u1"),
            dict(units="1", flag_values=[0, 1], flag_meanings="false true"),
        )
    return q
