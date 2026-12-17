"""Measure sensitivity to the first hourly forcing boundary using two CLI benchmark JSONs."""

import json
import sys
from pathlib import Path

import numpy as np

from stradacast.storage import Result


def compare(before: Result, after: Result) -> dict:
    a, b = before.metadata, after.metadata
    for key in (
        "model",
        "init_time",
        "network_version",
        "expected_members",
        "state_time",
        "exported_members",
    ):
        if a[key] != b[key]:
            raise ValueError(f"Mismatched {key}")
    if a.get("forcing_version", 1) != 1 or b["forcing_version"] != 2:
        raise ValueError("Supply the original and the positive-lead runs in order")
    if (
        a["config"]["physics"] != b["config"]["physics"]
        or a["config"]["execution"] != b["config"]["execution"]
    ):
        raise ValueError("Model or execution settings changed")
    assets = {p["file"]: p["sha256"] for p in a["input_assets"]}
    if not all(assets.get(p["file"]) == p["sha256"] for p in b["input_assets"]):
        raise ValueError("Changed inputs")
    results = {}
    for scenario in a["config"]["execution"]["scenarios"]:
        name = scenario + "/members"
        with before.open(name) as x, after.open(name) as y:
            for dim in ("sample", "member", "time"):
                np.testing.assert_array_equal(x[dim].values, y[dim].values)
            old, new = [
                data.surface_temperature.values.astype(float) for data in (x, y)
            ]
            np.testing.assert_array_equal(np.isfinite(old), np.isfinite(new))
            delta = np.abs(new - old)
            results[scenario] = dict(
                valid_trajectories_per_endpoint=np.isfinite(delta)
                .sum(axis=(0, 1))
                .tolist(),
                mean_absolute_change_K=np.nanmean(delta, axis=(0, 1)).tolist(),
                max_absolute_change_K=np.nanmax(delta, axis=(0, 1)).tolist(),
                subzero_switches=((old < 0) != (new < 0)).sum(axis=(0, 1)).tolist(),
                state_changes=(x.state.values != y.state.values)
                .sum(axis=(0, 1))
                .tolist(),
            )
    return dict(
        model=a["model"],
        init_time=a["init_time"],
        network=a["network_version"],
        assets_before=len(a["input_assets"]),
        assets_after=len(b["input_assets"]),
        scenarios=results,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            compare(
                *(
                    Result(Path(json.loads(Path(f).read_text())["result"]))
                    for f in sys.argv[1:]
                )
            ),
            indent=2,
        )
    )
