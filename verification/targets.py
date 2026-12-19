"""Physical targets for retrospective road verification."""

import numpy as np
import pandas as pd

from stradacast.metadata import LAYER_FIELDS

PRIMARY = "pavement_temperature"
LAYERS = LAYER_FIELDS[1:]
UNITS = {
    **dict.fromkeys(LAYER_FIELDS, "degC"),
    "water": "mm",
    "frost": "mm",
    "snow_depth": "cm",
}


def depths(run, target, indices, size):
    """Read each sample's own layer centre, including distinct bridge profiles."""
    if target not in LAYERS:
        return np.zeros(len(indices))
    with run.open("quality") as quality:
        np.testing.assert_array_equal(quality["sample"].values, np.arange(size))
        depth = quality.layer_depth
        expected = dict(
            units="m",
            positive="down",
            reference="top of pavement",
            location="layer centre",
        )
        if (
            depth.dims != ("sample", "layer")
            or any(depth.attrs.get(k) != v for k, v in expected.items())
            or tuple(depth.attrs.get("fields", ())) != LAYER_FIELDS
            or not np.array_equal(depth.layer.values, np.arange(1, 5))
        ):
            raise ValueError("Unknown layer depth convention")
        selected = depth.isel(sample=indices, layer=LAYER_FIELDS.index(target)).values
        if not (np.isfinite(selected) & (selected > 0)).all():
            raise ValueError("Invalid model depth")
        return selected


def identify(f: pd.DataFrame) -> str:
    """Legacy pavement tables have no target column."""
    if "target" not in f:
        if "model_depth_m" in f:
            raise ValueError("Missing target")
        return PRIMARY
    if (
        f.empty
        or f.target.isna().any()
        or f.target.nunique() != 1
        or f.target.iloc[0] not in UNITS
    ):
        raise ValueError("Require one known target")
    return f.target.iloc[0]


def prepare(f, observations, target, columns):
    """Validate physical identity before screening individual observations."""
    o = observations.copy()
    for frame in (f, o):
        for key, value in (("target", target), ("units", UNITS[target])):
            if key not in frame or not frame[key].eq(value).fillna(False).all():
                raise ValueError(f"Require {key} {value}")
    if "sensor_depth_m" not in o or "model_depth_m" in o or "model_depth_m" not in f:
        raise ValueError("Supply sensor_depth_m separately from forecast model_depth_m")
    layer = target in LAYERS
    depth = f.model_depth_m
    if (
        not (np.isfinite(depth) & (depth.gt(0) if layer else depth.eq(0)))
        .fillna(False)
        .all()
        or not f.forecast_minutes.eq(0).fillna(False).all()
    ):
        raise ValueError("Require instantaneous forecasts at the declared depth")
    values = f[columns].to_numpy(dtype=float)
    f["complete"] = f.complete & np.isfinite(values).all(axis=1)
    if not layer:
        f["complete"] &= (values >= 0).all(axis=1)
        o["quality_ok"] = o.quality_ok.eq(True) & o.observed.ge(0)
    sensor = o.sensor_depth_m
    o["mapping_ok"] = (
        o.mapping_ok.eq(True)
        & np.isfinite(sensor)
        & (sensor.gt(0) if layer else sensor.eq(0))
    )
    # Align by key before screening, even if observations are duplicated or reordered.
    d = f.set_index(["site", "time"]).model_depth_m
    model = d.reindex(pd.MultiIndex.from_frame(o[["site", "time"]])).to_numpy(
        dtype=float
    )
    o["depth_difference_m"] = (sensor.astype(float) - model).round(8)
    return o.drop(columns=["target", "units"])
