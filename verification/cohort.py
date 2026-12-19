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
from .targets import PRIMARY, identify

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
    if identify(forecasts) != PRIMARY:
        raise ValueError("Persistence requires pavement temperature")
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


def select_available(data: pd.DataFrame, minutes: int) -> tuple[pd.DataFrame, dict]:
    """Apply one predeclared deadline to each cycle before joining any observations."""
    if type(minutes) is not int or not 0 <= minutes < 120 * 60:
        raise ValueError("Supply a nonnegative cutoff within the forecast horizon")
    start = utc(data.init_time)
    valid = utc(data.time)
    deadline = start + pd.Timedelta(minutes=minutes)
    issued = data.issue_time
    if not isinstance(issued.dtype, pd.DatetimeTZDtype):
        raise ValueError("Require timezone-aware issue times")
    if data.run_id.isna().any() or (issued < start).any():
        raise ValueError("Missing run identity or issue before initialization")
    if (
        (data.groupby("run_id")[["issue_time", "init_time"]].nunique(dropna=False) > 1)
        .any()
        .any()
    ):
        raise ValueError("Conflicting times for the same run")
    reasons = np.select(
        [issued.isna(), issued.gt(deadline), valid.le(deadline)],
        ["missing_issue", "late_issue", "already_valid"],
        default="eligible",
    )
    selected = data.loc[reasons == "eligible"].copy()
    selected["cutoff_minutes"] = minutes
    counts = pd.Series(reasons).value_counts().to_dict()
    return selected, counts


def validate_cutoff(data: pd.DataFrame) -> int | None:
    if "cutoff_minutes" not in data:
        return None
    policy = data.cutoff_minutes
    if (
        policy.isna().any()
        or policy.nunique() != 1
        or not pd.api.types.is_integer_dtype(policy)
    ):
        raise ValueError("Require one integer issue cutoff")
    minutes = int(policy.iloc[0])
    eligible, _ = select_available(data, minutes)
    if len(eligible) != len(data):
        raise ValueError("Selected forecasts violate the declared issue cutoff")
    return minutes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--winter", type=int, required=True)
    parser.add_argument("--summer", type=int, required=True)
    parser.add_argument("--fold", choices=FOLDS, default="development")
    parser.add_argument("--history", type=Path)
    parser.add_argument("--issues", type=Path)
    parser.add_argument(
        "--cutoff-minutes",
        type=int,
        help="Latest issue time in minutes after initialization",
    )
    args = parser.parse_args()
    if bool(args.issues) != (bool(args.history) or args.cutoff_minutes is not None):
        parser.error("Supply --issues with --cutoff-minutes or --history")
    d = split(pd.read_parquet(args.forecasts), args.winter, args.summer)
    selected = d.loc[d.fold.eq(args.fold)].copy()
    if selected.empty:
        raise ValueError("No cases in selected fold")
    sources = {"forecast": checksum(args.forecasts)}
    availability = None
    if args.issues:
        issues = pd.read_parquet(args.issues, columns=["run_id", "issue_time"])
        if issues.run_id.isna().any() or issues.run_id.duplicated().any():
            raise ValueError("Require one issue record per identified run")
        joined = selected.merge(
            issues.rename(columns={"issue_time": "recorded"}),
            on="run_id",
            how="left",
            validate="many_to_one",
        )
        if (
            "issue_time" in joined
            and (
                joined.issue_time.notna()
                & joined.recorded.notna()
                & joined.issue_time.ne(joined.recorded)
            ).any()
        ):
            raise ValueError("Conflicting issue ledger")
        joined["issue_time"] = joined.pop("recorded")
        selected = joined
        sources["issues"] = checksum(args.issues)
        if args.cutoff_minutes is not None:
            selected, availability = select_available(selected, args.cutoff_minutes)
            if selected.empty:
                raise ValueError(
                    f"No eligible forecasts at issue cutoff. Counts {availability}"
                )
        if args.history:
            selected = persistence(selected, pd.read_parquet(args.history))
            sources["history"] = checksum(args.history)
    args.output.mkdir(parents=True, exist_ok=False)
    export = args.output / "forecast.parquet"
    selected.to_parquet(export, index=False)
    keys = ["site", "lineage", "time"]
    if "installation_id" in selected:
        keys.append("installation_id")
    if identify(selected) != PRIMARY:
        keys.extend(["target", "units", "model_depth_m"])
    selected[keys].to_parquet(args.output / "keys.parquet", index=False)
    (args.output / "cohort.json").write_text(
        json.dumps(
            dict(
                fold=args.fold,
                cutoff_minutes=args.cutoff_minutes,
                availability=availability,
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
