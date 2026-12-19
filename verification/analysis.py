"""Paired model comparisons and descriptive retrospective breakdowns."""

import numpy as np
import pandas as pd

from .cohort import validate_fold
from .installations import deployment_keys
from .scores import crps_losses


def compare(
    candidate: pd.DataFrame, other: pd.DataFrame, members: list[str], fold: str
) -> pd.DataFrame:
    """Pair by physical identity, valid time and forecast origin. Never pool releases."""
    validate_fold(other, fold)
    if {k for k in other.columns if k.startswith("m") and k[1:].isdigit()} != set(
        members
    ):
        raise ValueError("Reference population differs")
    if ("fold" in candidate) != ("fold" in other):
        raise ValueError("Require the same split definition")
    keys = [
        "site",
        "lineage",
        "time",
        "init_time",
        "model",
        "forecast_minutes",
        "lead_hours",
        *deployment_keys(candidate, other),
    ]
    if "fold" in candidate:
        keys += ["reserved_winter", "reserved_summer"]
    if any(
        df[keys].isna().any().any() or df.duplicated(["site", "time"]).any()
        for df in (candidate, other)
    ):
        raise ValueError("Ambiguous experiment keys")
    for name in ("model", "scenario", "initialization", "network_version"):
        if name in other and (other[name].nunique() != 1 or other[name].isna().any()):
            raise ValueError("Mixed comparison experiment")
    right = other[keys + members + ["complete", "run_id"]].rename(
        columns={k: "ref_" + k for k in members + ["complete", "run_id"]}
    )
    result = candidate.merge(right, on=keys, how="left", validate="one_to_one")
    reference = result[["ref_" + c for c in members]].values
    result["complete"] = (
        result.complete
        & result.ref_complete.eq(True)
        & np.isfinite(reference).all(axis=1)
    )
    result["baseline"] = reference.mean(axis=1)
    result["baseline_name"] = "paired ensemble"
    return result


def breakdown(group: pd.DataFrame, columns: list[str]) -> dict:
    """One-dimensional strata with descriptive scores, without significance claims."""
    x = group[columns].to_numpy()
    y = group.observed.to_numpy()
    frame = group.assign(
        error=x.mean(1) - y,
        abs_error=np.abs(x.mean(1) - y),
        crps=crps_losses(x, y),
        brier=((x < 0).mean(1) - (y < 0)) ** 2,
        subzero=(y < 0).astype(int),
        hour_utc=group.time.dt.hour,
    )
    if "init_time" in frame:
        frame["cycle_utc"] = frame.init_time.dt.tz_convert("UTC").dt.hour
    if "elevation_m" in frame:
        frame["elevation_band_m"] = pd.cut(
            frame.elevation_m,
            [-np.inf, 500, 1000, 1500, 2000, np.inf],
            labels=["<500", "500–999", "1000–1499", "1500–1999", "≥2000"],
            right=False,
        )
    if "sky_view" in frame:
        frame["exposure"] = pd.cut(
            frame.sky_view,
            [0, 0.5, 0.9, 1.01],
            labels=["<0.5", "0.5–0.9", "≥0.9"],
            right=False,
        )
    by = {}
    for key in (
        "model",
        "initialization",
        "scenario",
        "lead_hours",
        "cycle_utc",
        "hour_utc",
        "season",
        "season_year",
        "region",
        "road_category",
        "structure",
        "elevation_band_m",
        "weather_regime",
        "exposure",
        "site",
    ):
        if key not in frame:
            continue
        bins = frame.groupby(key, dropna=False, observed=True).agg(
            n=("observed", "size"),
            sites=("site", "nunique"),
            subzero=("subzero", "sum"),
            bias=("error", "mean"),
            mae=("abs_error", "mean"),
            crps=("crps", "mean"),
            brier=("brier", "mean"),
        )
        by[key] = {str(k): v for k, v in bins.to_dict("index").items()}
    return by


def cases(frame: pd.DataFrame, columns: list[str]) -> list[dict]:
    """One largest absolute temperature error per group and up to 3 per side of zero."""
    estimates = frame[columns].mean(axis=1)
    table = frame.assign(
        estimate=estimates,
        error=(estimates - frame.observed).abs(),
        below=frame.observed < 0,
    )
    table = table.sort_values(["error", "time", "site"], ascending=[False, True, True])
    return [
        dict(
            site=str(r.site),
            installation_id=str(r.installation_id)
            if "installation_id" in frame
            else None,
            time=r.time.isoformat(),
            estimate=float(r.estimate),
            observed=float(r.observed),
            baseline=float(r.baseline),
            run=str(getattr(r, "run_id", "synthetic")),
        )
        for r in table.groupby("below").head(3).itertuples()
    ]
