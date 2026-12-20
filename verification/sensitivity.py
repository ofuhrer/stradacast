"""Measure single-factor pavement forecast changes without using observations."""

import argparse
import json
from pathlib import Path

import numpy as np

from stradacast.config import Config
from stradacast.downscaling import downscale
from stradacast.exposure import AZIMUTHS
from stradacast.ogd import checksum
from stradacast.physics import ColumnModel, cold_start
from stradacast.storage import Result

from .matched import check_pavement, matched


def _accumulate(stats: dict, base: np.ndarray, variant: np.ndarray) -> None:
    """Each sample and endpoint has equal weight. Member zero is the control."""
    if (
        base.ndim != 3
        or base.shape[1] < 2
        or variant.shape not in (base.shape, base[:, :1].shape)
        or not base.size
        or not np.isfinite(base).all()
        or not np.isfinite(variant).all()
    ):
        raise ValueError("Expected complete sample, member, time arrays")
    delta = variant.mean(axis=1) - base.mean(axis=1)
    prob = (variant < 0).mean(axis=1) - (base < 0).mean(axis=1)
    for key, change in (
        ("delta_K", delta.sum()),
        ("absolute_delta_K", np.abs(delta).sum()),
        ("absolute_subzero_probability_delta", np.abs(prob).sum()),
    ):
        stats[key] = stats.get(key, 0.0) + float(change)
    stats["max_absolute_delta_K"] = max(
        stats.get("max_absolute_delta_K", 0.0), float(abs(delta).max())
    )
    stats["changed_subzero_probabilities"] = stats.get(
        "changed_subzero_probabilities", 0
    ) + int(np.count_nonzero(prob))
    stats["sample_times"] = stats.get("sample_times", 0) + delta.size


def _finish(stats: dict) -> dict:
    result = stats.copy()
    for key in ("delta_K", "absolute_delta_K", "absolute_subzero_probability_delta"):
        result["mean_" + key] = result.pop(key) / stats["sample_times"]
    return result


def experiment(config: Config, run: Result, block: int = 64) -> dict:
    """Reproduce a stored natural trajectory, then vary one factor per comparison."""
    meta = run.metadata
    results = {}
    below_zero = 0
    mixed = 0
    lo, hi = np.inf, -np.inf
    minutes = config.output.interval_minutes
    with matched(config, run, block) as (points, cycle, archive, req, key):
        for start in range(0, len(points), block):
            region = slice(start, start + block)
            sites = points.iloc[region]
            mask = sites.supported.to_numpy()
            if not mask.any():
                continue
            native = cycle.read(region)
            cells = cycle.mapping[region]
            forcing = downscale(native, sites, cells)
            initial = ColumnModel(config.physics).initial_state(forcing, sites)

            def solve(
                inputs=forcing,
                profile=config.physics,
                scenario="natural",
                state=initial,
                sites=sites,
                mask=mask,
            ):
                ds, _ = ColumnModel(profile).simulate(
                    inputs,
                    sites,
                    scenario,
                    state,
                    minutes,
                    config.execution.threads or 1,
                )
                np.testing.assert_array_equal(ds.time.values, archive.time.values)
                return ds.pavement_temperature.values[mask]

            base = solve()
            below_zero += int(np.count_nonzero((base < 0).any(axis=1)))
            mixed += int(
                np.count_nonzero((base < 0).any(axis=1) & (base >= 0).any(axis=1))
            )
            lo, hi = min(lo, float(base.min())), max(hi, float(base.max()))
            check_pavement(archive, region, mask, base)

            def add(label, values, base=base):
                _accumulate(results.setdefault(label, {}), base, values)

            # Keep the same initial state and site geometry in the forcing contrasts.
            level = sites.assign(elevation=native.HSURF.sel(cell=cells).values)
            add("without_height_adjustment", solve(downscale(native, level, cells)))
            horizon = sites.assign(**{f"horizon_{d:03}": 0.0 for d in AZIMUTHS})
            add("without_direct_shadows", solve(downscale(native, horizon, cells)))
            add("representative_traffic", solve(scenario="representative"))
            heavy = config.physics.model_copy(update={"material": "heavy_asphalt"})
            add("heavy_asphalt", solve(profile=heavy))
            air_start = cold_start(
                forcing.assign(ground_temperature=forcing.air_temperature)
            )
            add("air_temperature_start", solve(state=air_start))
            add("control_only", base[:, :1])
    if not results:
        raise ValueError("No supported road samples")
    return dict(
        status="paired forecast changes only, no observations or skill estimates",
        model=req.model,
        cycle=req.cycle.isoformat(),
        hours=req.hours,
        interval_minutes=minutes,
        members=len(req.members),
        supported_samples=int(points.supported.sum()),
        excluded_samples=int((~points.supported).sum()),
        reference=dict(
            sample_times=int(points.supported.sum()) * req.hours * (60 // minutes),
            any_member_below_zero=below_zero,
            members_on_both_sides_of_zero=mixed,
            min_member_temperature_degC=lo,
            max_member_temperature_degC=hi,
        ),
        exposure=config.geography.exposure,
        network=key["network"],
        engine=key["engine"],
        parameters=meta["versions"]["parameters"],
        forcing=key["forcing_version"],
        package=meta["package_version"],
        manifest_sha256=checksum(run.path / "manifest.json"),
        comparisons={k: _finish(v) for k, v in results.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("--block", type=int, default=64)
    args = parser.parse_args()
    print(
        json.dumps(
            experiment(Config.load(args.config), Result(args.run), args.block),
            indent=2,
            allow_nan=False,
        )
    )
