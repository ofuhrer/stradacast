"""Separate development and reserved forecast keys before accessing any targets."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from stradacast.ogd import checksum

from .coverage import coverage
from .installations import PERIOD, deployment_keys, in_service
from .scores import holdout

FOLDS = ("development", "site", "period", "intersection")


def utc(values: pd.Series) -> pd.Series:
    if not isinstance(values.dtype, pd.DatetimeTZDtype) or values.isna().any():
        raise ValueError("Require complete timezone-aware times")
    return values.dt.tz_convert("UTC")


def split(data: pd.DataFrame, winter: int, summer: int) -> pd.DataFrame:
    """Winter is labelled by its January year. Only earlier winters are developmental."""
    d = data.copy()
    if (
        d.empty
        or d[["site", "lineage"]].isna().any().any()
        or d.duplicated(["site", "time"]).any()
    ):
        raise ValueError("Require unique identified site-hours")
    if d.groupby("site").lineage.nunique().max() > 1:
        raise ValueError("Ambiguous site lineage")
    d["time"] = utc(d.time)
    if not set(PERIOD).isdisjoint(d.columns):
        if not set(PERIOD).issubset(d) or d.installation_id.isna().any():
            raise ValueError("Missing installation identity or validity")
        for key in ("valid_from", "valid_until"):
            d[key] = utc(d[key])
        if not in_service(d, d.time).all():
            raise ValueError("Forecast outside installation period")
    site = d.lineage.map(holdout)
    if "reserved_site" in d and not d.reserved_site.eq(site).fillna(False).all():
        raise ValueError("Incorrect reserved site marker")
    t = d.time.dt
    djf = t.month.isin([12, 1, 2])
    year = t.year + t.month.eq(12).astype(int)
    jja = t.month.isin([6, 7, 8])
    reserved = (djf & year.eq(winter)) | (jja & t.year.eq(summer))
    earlier = (
        djf
        & year.lt(winter)
        & (d.time < pd.Timestamp(year=summer, month=6, day=1, tz="UTC"))
    )
    d["fold"] = np.select(
        [earlier & ~site, earlier & site, reserved & ~site, reserved & site],
        FOLDS,
        default="outside",
    )
    d["season"] = np.select([djf, jja], ["DJF", "JJA"], default="other")
    d["season_year"] = year
    d["reserved_site"] = site
    d["reserved_winter"] = winter
    d["reserved_summer"] = summer
    return d


def validate_fold(data: pd.DataFrame, requested: str) -> None:
    if requested not in FOLDS:
        raise ValueError("Unknown fold")
    if "fold" not in data:
        if (
            requested != "development"
            or "reserved_site" in data
            and data.reserved_site.fillna(True).any()
        ):
            raise ValueError("Separate reserved cases before scoring")
        if "lineage" in data and data.lineage.map(holdout).any():
            raise ValueError("Unmarked reserved lineage")
        return
    if data.empty or any(
        data[k].isna().any() or data[k].nunique() != 1
        for k in ("reserved_winter", "reserved_summer")
    ):
        raise ValueError("Require one declared holdout policy")
    checked = split(
        data, int(data.reserved_winter.iloc[0]), int(data.reserved_summer.iloc[0])
    )
    if (
        not checked.fold.eq(requested).all()
        or not data.fold.eq(requested).fillna(False).all()
    ):
        raise ValueError("Mixed or incorrect reserved fold")


def persistence(forecasts: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Use the latest eligible *measurement*, accounting for out-of-order arrival."""
    if any(
        c.startswith("baseline_m") and c.removeprefix("baseline_m").isdigit()
        for c in forecasts
    ):
        raise ValueError("Select persistence separately from an ensemble baseline")
    f = forecasts.copy()
    h = history.copy()
    for name in ("init_time", "issue_time", "time"):
        f[name] = utc(f[name])
    if not ((f.init_time <= f.issue_time) & (f.issue_time < f.time)).all():
        raise ValueError("Issue must be between initialization and the valid instant")
    for k in ("time", "available_time"):
        h[k] = utc(h[k])
    keys = ["site", "lineage", *deployment_keys(f, h)]
    if any(x[keys].isna().any().any() for x in (f, h)):
        raise ValueError("Missing physical identity")
    if (h.available_time < h.time).any():
        raise ValueError("Observation available before measurement")
    ok = (
        ~h.duplicated(keys + ["time"], keep=False)
        & h.quality_ok.eq(True)
        & h.mapping_ok.eq(True)
        & np.isfinite(h.observed)
        & h.observation_minutes.eq(0)
        & h.distance_m.between(0, 50)
        & h.depth_difference_m.abs().le(0.01)
        & h.elevation_difference_m.abs().le(10)
    )
    h = h.loc[ok, keys + ["time", "available_time", "observed"]].sort_values(
        ["available_time", "time"]
    )
    # A late arrival must never replace a more recent eligible measurement.
    h = h[h.time.eq(h.groupby(keys).time.cummax())].rename(
        columns=dict(time="measurement_time", observed="persisted")
    )
    matched = pd.merge_asof(
        f.assign(_pos=np.arange(len(f))).sort_values("issue_time"),
        h,
        by=keys,
        left_on="issue_time",
        right_on="available_time",
        direction="backward",
    ).sort_values("_pos")
    if "installation_id" in matched:
        permitted = in_service(matched, matched.measurement_time)
        for column in ("persisted", "measurement_time", "available_time"):
            matched[column] = matched[column].where(permitted)
    matched["baseline"] = matched.pop("persisted")
    matched["baseline_name"] = "issue-time observation persistence"
    matched["complete"] = matched.complete & matched.baseline.notna()
    return matched.drop(columns="_pos").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--winter", type=int, required=True)
    parser.add_argument("--summer", type=int, required=True)
    parser.add_argument("--fold", choices=FOLDS, default="development")
    parser.add_argument("--history", type=Path)
    parser.add_argument("--issues", type=Path)
    args = parser.parse_args()
    if bool(args.history) != bool(args.issues):
        parser.error(
            "Supply both the verified issue ledger and observation history for persistence"
        )
    d = split(pd.read_parquet(args.forecasts), args.winter, args.summer)
    selected = d.loc[d.fold.eq(args.fold)].copy()
    if selected.empty:
        raise ValueError("No cases in selected fold")
    sources = {"forecast": checksum(args.forecasts)}
    if args.history:
        issues = pd.read_parquet(args.issues, columns=["run_id", "issue_time"])
        joined = selected.merge(
            issues.rename(columns={"issue_time": "recorded"}),
            on="run_id",
            how="left",
            validate="many_to_one",
        )
        if (
            "issue_time" in joined
            and (
                joined.issue_time.notna() & joined.issue_time.ne(joined.recorded)
            ).any()
        ):
            raise ValueError("Conflicting issue ledger")
        joined["issue_time"] = joined.pop("recorded")
        selected = persistence(joined, pd.read_parquet(args.history))
        sources.update(issues=checksum(args.issues), history=checksum(args.history))
    args.output.mkdir(parents=True, exist_ok=False)
    export = args.output / "forecast.parquet"
    selected.to_parquet(export, index=False)
    keys = ["site", "lineage", "time"]
    if "installation_id" in selected:
        keys.append("installation_id")
    selected[keys].to_parquet(args.output / "keys.parquet", index=False)
    (args.output / "cohort.json").write_text(
        json.dumps(
            dict(
                fold=args.fold,
                counts=d.fold.value_counts().to_dict(),
                coverage=coverage(selected),
                winter=args.winter,
                summer=args.summer,
                sources=sources,
                selected=checksum(export),
            ),
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
