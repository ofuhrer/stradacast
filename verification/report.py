"""Offline temperature scorecard. Input tables must already be authorized and mapped."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .scores import bootstrap, continuous, crps_losses, events, match


def demo() -> tuple[pd.DataFrame, pd.DataFrame]:
    time = pd.date_range("2025-01-01", periods=21 * 24, tz="UTC", freq="h")
    x = pd.DataFrame({"time": time.repeat(4), "site": np.tile(list("ABCD"), len(time))})
    i = np.tile(np.arange(4), len(time))
    base = 3 * np.sin(np.arange(len(x)) * np.pi / 48) + i - 1.5
    f = x.assign(complete=True, forecast_minutes=0, baseline=base + 0.75)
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
    return f, obs


def summarize(data: pd.DataFrame, columns: list[str]) -> dict:
    x = data[columns].values
    y = data.observed.values
    p = (x < 0).mean(axis=1)
    baseline = data.baseline.values
    err = abs(x.mean(1) - y) - abs(baseline - y)
    lineages = data["lineage"] if "lineage" in data else data.site
    target = y < 0
    baseline_event = (baseline < 0).astype(float)
    brier_diff = (p - target) ** 2 - (baseline_event - target) ** 2
    return dict(
        temperature=continuous(x, y),
        baseline=continuous(baseline[:, None], y),
        subzero=events(p, y < 0, (baseline < 0).astype(float)),
        paired_mae_delta=bootstrap(err, lineages, data.time),
        paired_crps_delta=bootstrap(
            crps_losses(x, y) - abs(baseline - y), lineages, data.time
        ),
        paired_brier_delta=bootstrap(brier_diff, lineages, data.time)
        if np.unique(target).size == 2
        else None,
        events_below_zero=int(target.sum()),
    )


def report(
    f: pd.DataFrame, o: pd.DataFrame, root: Path, label: str, expected: int
) -> dict:
    columns = [f"m{i}" for i in range(expected)]
    f = f.copy()
    if "baseline_name" in f and (
        f.baseline_name.isna().any() or f.baseline_name.nunique() != 1
    ):
        raise ValueError("Require one named comparator per report")
    if "reserved_site" in f and f["reserved_site"].fillna(True).any():
        raise ValueError(
            "Separate reserved sites before producing an exploratory scorecard"
        )
    f["complete"] = f.complete & np.isfinite(f[columns + ["baseline"]]).all(axis=1)
    valid, counts = match(f, o)
    groups = {}
    sites = []
    for treatment, group in valid.groupby("treatment"):
        for name, frame in (
            ("all", group),
            ("near_freezing", group[group.observed.abs() <= 2]),
        ):
            if len(frame):
                groups[f"{treatment} / {name}"] = summarize(frame, columns)
        for site, sub in group.groupby("site"):
            sites.append(
                dict(
                    site=str(site),
                    treatment=str(treatment),
                    n=len(sub),
                    lat=float(sub.lat.mean()),
                    lon=float(sub.lon.mean()),
                    bias=float((sub[columns].mean(axis=1) - sub.observed).mean()),
                )
            )
    data = dict(
        label=label,
        comparator=str(f.baseline_name.iloc[0])
        if "baseline_name" in f
        else "supplied baseline",
        runs=sorted(f.run_id.unique().tolist()) if "run_id" in f else [],
        protocol=hashlib.sha256(
            Path(__file__).with_name("PROTOCOL.md").read_bytes()
        ).hexdigest(),
        inclusion=counts,
        scores=groups,
        sites=sites,
    )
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
    parser.add_argument("--members", type=int, choices=(1, 11, 21))
    parser.add_argument("--label")
    args = parser.parse_args()
    if any([args.forecasts, args.observations, args.members, args.label]):
        if not all([args.forecasts, args.observations, args.members, args.label]):
            parser.error(
                "Supply both tables, expected member count and immutable run label."
            )
        report(
            pd.read_parquet(args.forecasts),
            pd.read_parquet(args.observations),
            args.output,
            args.label,
            args.members,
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
