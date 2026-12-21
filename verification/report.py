"""Offline temperature scorecard. Input tables must already be authorized and mapped."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from stradacast import evaluation

from .analysis import breakdown, cases, compare
from .cohort import FOLDS, validate_cutoff, validate_fold
from .hazards import conditions, episodes
from .scores import bootstrap, continuous, crps_losses, events, match_with_coverage
from .targets import PRIMARY, UNITS, identify, prepare


def demo() -> tuple[pd.DataFrame, pd.DataFrame]:
    time = pd.date_range("2025-01-01", periods=21 * 24, tz="UTC", freq="h")
    x = pd.DataFrame({"time": time.repeat(4), "site": np.tile(list("ABCD"), len(time))})
    i = np.tile(np.arange(4), len(time))
    base = 3 * np.sin(np.arange(len(x)) * np.pi / 48) + i - 1.5
    f = x.assign(
        complete=True,
        forecast_minutes=0,
        baseline=base + 0.75,
        p_wet=(np.arange(len(x)) // 4 % 11) / 10,
        p_ice=np.clip(0.4 - base * 0.2, 0, 1),
        p_snow=np.clip(0.2 - base * 0.15, 0, 1),
    )
    for m in range(11):
        f[f"m{m}"] = base + (m - 5) * 0.2
    obs = x.assign(
        observed=base + np.cos(np.arange(len(x)) / 19) * 0.55 + i * 0.11,
        quality_ok=True,
        mapping_ok=True,
        treatment="untreated",
        distance_m=15.0,
        elevation_difference_m=3.0,
        depth_difference_m=0.0,
        observation_minutes=0,
        lat=46.2 + i * 0.32,
        lon=7.1 + i * 0.85,
    )
    obs.loc[::17, "quality_ok"] = False
    for n, key in enumerate(("wet", "ice", "snow")):
        obs["observed_" + key] = (np.arange(len(x)) // 4 % (9 + n)) < 3
        obs["observed_" + key + "_ok"] = obs.quality_ok
    return f, obs


def _reference_columns(f: pd.DataFrame, columns: list[str]) -> list[str]:
    """An old replay supplies a scalar. A member replay must retain its full axis."""
    native = len(columns)
    if "weather_members" in f or "physical_count" in f:
        if f.empty or not {"weather_members", "physical_count"} <= set(f):
            raise ValueError("Missing ensemble axes")
        axes = f[["weather_members", "physical_count"]].drop_duplicates()
        if len(axes) != 1 or axes.isna().any().any():
            raise ValueError("Mixed ensemble axes")
        n, d = axes.iloc[0]
        if n not in (1, 11, 21) or d not in (1, 16) or n * d != len(columns):
            raise ValueError("Inconsistent ensemble axes")
        native = int(n)
    members = [f"baseline_m{i}" for i in range(native)]
    present = {
        name
        for name in f
        if name.startswith("baseline_m") and name.removeprefix("baseline_m").isdigit()
    }
    if (
        "baseline_is_ensemble" in f
        and not f.baseline_is_ensemble.eq(bool(present)).fillna(False).all()
    ):
        raise ValueError("Missing or unexpected baseline ensemble")
    width = native if present else 1
    if (present and (present != set(members) or "baseline_members" not in f)) or (
        "baseline_members" in f and not f.baseline_members.eq(width).fillna(False).all()
    ):
        raise ValueError("Require the complete declared baseline ensemble")
    if not present:
        return ["baseline"]
    x = f[members].to_numpy(dtype=float)
    valid = np.isfinite(x).all(axis=1)
    means = x[valid].mean(axis=1)
    if not np.allclose(
        f.baseline.to_numpy(dtype=float)[valid], means, rtol=0, atol=1e-6
    ):
        raise ValueError("Baseline mean differs from the supplied ensemble")
    return members


def summarize(data: pd.DataFrame, columns: list[str], reference: list[str]) -> dict:
    x = data[columns].to_numpy(dtype=float)
    y = data.observed.values
    p = (x < 0).mean(axis=1)
    ref = data[reference].to_numpy(dtype=float)
    err = abs(x.mean(1) - y) - abs(ref.mean(1) - y)
    lineages = data["lineage"] if "lineage" in data else data.site
    target = y < 0
    baseline_event = (ref < 0).mean(1)
    brier_diff = (p - target) ** 2 - (baseline_event - target) ** 2
    trajectories = data.assign(p_subzero=p, observed_subzero=target)
    return dict(
        subzero_timing=episodes(trajectories, "p_subzero", "observed_subzero"),
        paired_by_issue=evaluation.paired(
            x, ref, y, lineages.to_numpy(), data.init_time.to_numpy()
        )
        if "init_time" in data
        else None,
        pinball=evaluation.distribution(x, y)["pinball"],
        temperature=continuous(x, y),
        baseline=continuous(ref, y),
        baseline_subzero=events(baseline_event, target),
        subzero=events(p, y < 0, baseline_event),
        paired_mae_delta=bootstrap(err, lineages, data.time),
        paired_crps_delta=bootstrap(
            crps_losses(x, y) - crps_losses(ref, y), lineages, data.time
        ),
        paired_brier_delta=bootstrap(brier_diff, lineages, data.time)
        if np.unique(target).size == 2
        else None,
        events_below_zero=int(target.sum()),
    )


def report(
    f: pd.DataFrame,
    o: pd.DataFrame,
    root: Path,
    label: str,
    expected: int,
    *,
    fold: str = "development",
    sources: dict | None = None,
    reference: pd.DataFrame | None = None,
) -> dict:
    columns = [f"m{i}" for i in range(expected)]
    f = f.copy()
    if "baseline_name" in f and (
        f.baseline_name.isna().any() or f.baseline_name.nunique() != 1
    ):
        raise ValueError("Require one named comparator per report")
    validate_fold(f, fold)
    cutoff = validate_cutoff(f)
    if reference is not None and validate_cutoff(reference) != cutoff:
        raise ValueError("Require a common issue cutoff for paired forecasts")
    if {k for k in f.columns if k.startswith("m") and k[1:].isdigit()} != set(columns):
        raise ValueError("Require exactly the declared member columns")
    if "reserved_site" in f and "fold" not in f and "lineage" not in f:
        raise ValueError("Require physical lineage for site partitioning")
    if any(
        f[k].isna().any() or f[k].nunique() != 1
        for k in ("model", "scenario", "initialization", "network_version")
        if k in f
    ):
        raise ValueError("One model, scenario, initialization and network per report")
    if "fold" in f:
        if (
            not pd.MultiIndex.from_frame(o[["site", "time"]])
            .isin(pd.MultiIndex.from_frame(f[["site", "time"]]))
            .all()
        ):
            raise ValueError("Observation outside selected cohort")
    target = identify(f)
    if reference is not None and (target != PRIMARY or identify(reference) != PRIMARY):
        raise ValueError("Paired comparisons require pavement temperature")
    data = dict(
        label=label,
        fold=fold,
        sources=sources or {},
        time_basis="retrospective",
        cutoff_minutes=cutoff,
        selection={
            k: str(f[k].iloc[0])
            for k in (
                "model",
                "scenario",
                "initialization",
                "network_version",
                "reserved_winter",
                "reserved_summer",
            )
            if k in f
        },
        runs=sorted(f.run_id.unique().tolist()) if "run_id" in f else [],
        protocol=hashlib.sha256(
            Path(__file__).with_name("PROTOCOL.md").read_bytes()
        ).hexdigest(),
        target=target,
        units=UNITS[target],
        members=expected,
    )
    if target != PRIMARY:
        if "fold" not in f:
            raise ValueError("Select a cohort before scoring secondary targets")
        screened = prepare(f, o, target, columns)
        valid, counts, support = match_with_coverage(f, screened)
        rows = [
            dict(
                treatment=str(treatment),
                model_depth_m=float(depth),
                **continuous(frame[columns], frame.observed),
            )
            for (treatment, depth), frame in valid.groupby(
                ["treatment", "model_depth_m"], observed=True
            )
        ]
        data.update(conditions={}, inclusion=counts, coverage=support, scores=rows)
        return write_report(root, data)
    if identify(o) != PRIMARY or (
        "units" in o and not o.units.eq("degC").fillna(False).all()
    ):
        raise ValueError("Expected pavement temperature in degC")
    ref_columns = _reference_columns(f, columns)
    if reference is not None:
        if ref_columns != ["baseline"]:
            raise ValueError("Select a paired run separately from an ensemble baseline")
        f = compare(f, reference, columns, fold)
        ref_columns = ["ref_" + c for c in columns]
    hazards = conditions(f, o)
    f["complete"] = f.complete & np.isfinite(
        f[columns + ref_columns].to_numpy(dtype=float)
    ).all(axis=1)
    valid, counts, support = match_with_coverage(f, o)
    groups = {}
    sites = []
    for treatment, group in valid.groupby("treatment"):
        for name, frame in (
            ("all", group),
            ("near_freezing", group[group.observed.abs() <= 2]),
        ):
            if len(frame):
                row = summarize(frame, columns, ref_columns)
                row["cases"] = cases(frame, columns)
                if name == "all":
                    row["strata"] = breakdown(frame, columns)
                if name == "near_freezing":
                    del row["subzero_timing"]
                groups[f"{treatment} / {name}"] = row
        split_by = ["site"] + (
            ["installation_id"] if "installation_id" in group else []
        )
        for _, sub in group.groupby(split_by):
            sites.append(
                dict(
                    site=str(sub.site.iloc[0]),
                    installation_id=str(sub.installation_id.iloc[0])
                    if "installation_id" in sub
                    else None,
                    treatment=str(treatment),
                    n=len(sub),
                    lat=float(sub.lat.mean()),
                    lon=float(sub.lon.mean()),
                    bias=float((sub[columns].mean(axis=1) - sub.observed).mean()),
                )
            )
    data.update(
        conditions=hazards,
        comparator_members=len(ref_columns),
        comparator=str(f.baseline_name.iloc[0])
        if "baseline_name" in f
        else "supplied baseline",
        comparison_runs=sorted(f.ref_run_id.dropna().unique().tolist())
        if reference is not None
        else [],
        inclusion=counts,
        coverage=support,
        scores=groups,
        sites=sites,
    )
    return write_report(root, data)


def write_report(root, data):
    root.mkdir(parents=True, exist_ok=True)
    body = json.dumps(data, allow_nan=False, indent=2)
    (root / "scores.json").write_text(body + "\n")
    template = Path(__file__).with_name("report.html").read_text()
    (root / "index.html").write_text(
        template.replace("DATA_SLOT", body.replace("<", "\\u003c"))
    )
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--forecasts", type=Path)
    parser.add_argument("--members", type=int, choices=(1, 11, 21, 16, 176, 336))
    parser.add_argument("--label")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--fold", choices=FOLDS, default="development")
    args = parser.parse_args()
    if any(
        [args.forecasts, args.observations, args.members, args.label, args.reference]
    ):
        if not all([args.forecasts, args.observations, args.members, args.label]):
            parser.error(
                "Supply both tables, expected member count and immutable run label."
            )
        from stradacast.ogd import checksum

        forecasts = pd.read_parquet(args.forecasts)
        if "fold" not in forecasts:
            parser.error("Select forecast keys with verification.cohort before scoring")
        validate_fold(forecasts, args.fold)
        sources = {
            "forecast": checksum(args.forecasts),
            "observations": checksum(args.observations),
        }
        ref = None
        if args.reference:
            ref = pd.read_parquet(args.reference)
            sources["reference"] = checksum(args.reference)
            validate_fold(ref, args.fold)
        report(
            forecasts,
            pd.read_parquet(args.observations),
            args.output,
            args.label,
            args.members,
            fold=args.fold,
            sources=sources,
            reference=ref,
        )
    else:
        report(
            *demo(),
            args.output,
            "Synthetic verification example · no measured observations",
            11,
        )


if __name__ == "__main__":
    main()
