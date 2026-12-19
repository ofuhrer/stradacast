"""Secondary verification endpoints with separate truth and time support."""

import numpy as np
import pandas as pd

from .scores import events, match_with_coverage, timing

TARGETS = ("wet", "ice", "snow")


def episodes(group: pd.DataFrame, probability: str, target: str) -> dict:
    """Never join two runs, two sites or the edges of an observation gap."""
    rows = []
    missed = false_events = segments = 0
    by = ["site"]
    if "installation_id" in group:
        by.append("installation_id")
    if "run_id" in group:
        by.append("run_id")
    for _, trajectory in group.groupby(by, dropna=False):
        data = trajectory.sort_values("time")
        breaks = data.time.diff().ne(pd.Timedelta(hours=1)).cumsum()
        for _, section in data.groupby(breaks):
            score = timing(
                section[probability].to_numpy() >= 0.5, section[target].to_numpy()
            )
            rows.extend(score["pairs"])
            missed += score["missed"]
            false_events += score["false_events"]
            segments += 1
    summary = dict(
        matched=len(rows), missed=missed, false_events=false_events, segments=segments
    )
    for key in ("onset", "clearance", "duration"):
        x = [p[key] for p in rows if p[key] is not None]
        summary[key] = dict(
            n=len(x),
            bias_minutes=float(np.mean(x)) if x else None,
            mae_minutes=float(np.mean(np.abs(x))) if x else None,
        )
    return summary


def conditions(forecasts: pd.DataFrame, observations: pd.DataFrame) -> dict:
    """Missing state reports neither imply dry roads nor exclude temperature data."""
    scores = {}
    for key in TARGETS:
        truth = "observed_" + key
        if truth not in observations:
            continue
        probability = "p_" + key
        if probability not in forecasts or truth + "_ok" not in observations:
            raise ValueError(f"Require {probability} and explicit {truth}_ok")
        o = observations.copy()
        o["observed"] = o[truth].where(o[truth].isin([0, 1])).astype(float)
        o["quality_ok"] = o[truth + "_ok"].eq(True) & o.observed.notna()
        f = forecasts.copy()
        f["complete"] = f.complete & f[probability].between(0, 1)
        data, counts, support = match_with_coverage(f, o)
        strata = {}
        for treatment, group in data.groupby("treatment"):
            event = events(group[probability], group.observed)
            event["timing"] = episodes(group, probability, "observed")
            if key == "ice" and "p_wet_subzero" in group:
                paired = group.loc[group.p_wet_subzero.between(0, 1)]
                if len(paired):
                    event["paired_threshold"] = events(
                        paired.p_ice, paired.observed, paired.p_wet_subzero
                    )
                    event["threshold"] = events(paired.p_wet_subzero, paired.observed)
            strata[treatment] = event
        scores[key] = dict(inclusion=counts, coverage=support, groups=strata)
    return scores
