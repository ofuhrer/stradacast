"""Paired hourly slab and uncoupled RoadSurf temperatures on archived road forecasts."""

import argparse
import json
from pathlib import Path

import numpy as np

from stradacast.config import Config
from stradacast.downscaling import downscale
from stradacast.ogd import checksum
from stradacast.physics import ColumnModel, cold_start
from stradacast.storage import Result

from ..matched import check_pavement, matched
from ..sensitivity import _accumulate, _finish
from .forcing import minute_inputs, roadsurf, slab


def trajectories(config, run, binary, indices=None, block=64):
    """Yield arrays in sample, member, hour order on comparable open road sections."""
    if config.physics.step_seconds != 60:
        raise ValueError("Comparator requires a 60 s reference solver step")
    with matched(config, run, block) as (points, cycle, archive, req, _):
        eligible = (points.supported & points.structure.eq("open")).to_numpy()
        if indices is not None:
            if not eligible[indices].all():
                raise ValueError(
                    "Restrict comparator registers to supported open road sections"
                )
            selected = np.zeros(len(points), dtype=bool)
            selected[indices] = True
            eligible = selected
        if not eligible.any():
            raise ValueError("No comparable open road sections")
        minutes = config.output.interval_minutes
        stride = 60 // minutes
        # Bound temporary minute arrays even for 120 h and 21 members.
        size = min(block, max(1, 200000 // (60 * req.hours * len(req.members))))
        for start in range(0, len(points), size):
            region = slice(start, start + size)
            mask = eligible[region]
            if not mask.any():
                continue
            cells = cycle.mapping[region][mask]
            sites = points.iloc[region].iloc[mask]
            forcing = downscale(cycle.read(region), sites, cells)
            model = ColumnModel(config.physics)

            def solve(initial, model=model, forcing=forcing, sites=sites):
                ds, _ = model.simulate(
                    forcing,
                    sites,
                    "natural",
                    initial,
                    minutes,
                    config.execution.threads or 1,
                )
                np.testing.assert_array_equal(ds.time.values, archive.time.values)
                return ds.pavement_temperature.values

            base = solve(None)
            check_pavement(archive, region, mask, base)
            inputs = minute_inputs(forcing, sites)
            values = {"slab": slab(inputs)}
            if binary is not None:
                fmi = roadsurf(binary, inputs, req.cycle)
                values["roadsurf"] = fmi[:, :, 0, :]
            if indices is None:
                air = solve(
                    cold_start(
                        forcing.assign(ground_temperature=forcing.air_temperature)
                    )
                )
                values["air_start"] = air[..., stride - 1 :: stride]
                values["reference"] = base[..., stride - 1 :: stride]
                if binary is not None:
                    values["snow_mm"] = fmi[:, :, 1, :]
                values["phase"] = inputs["phase"][..., ::60]
                values["precipitation"] = inputs["met"][:, :, 4, ::60]
            yield start + np.flatnonzero(mask), values


def reference(config, run, baseline, binary, indices, lead, end):
    """Extract only registered samples. A sensor move can reuse a sample."""
    if baseline not in ("slab", "roadsurf") or (baseline == "roadsurf") != (
        binary is not None
    ):
        raise ValueError(
            "Supply the RoadSurf executable only for a RoadSurf comparison"
        )
    unique, order = np.unique(indices, return_inverse=True)
    members = len(run.metadata["expected_members"])
    out = np.full((len(unique), members, end - lead + 1), np.nan)
    for rows, data in trajectories(config, run, binary, unique):
        out[np.searchsorted(unique, rows)] = data[baseline][..., lead - 1 : end]
    if not np.isfinite(out).all():
        raise ValueError("Incomplete comparator trajectories")
    return out[order].transpose(2, 0, 1).reshape(-1, members)


def study(config: Config, run: Result, binary: Path, block: int) -> dict:
    meta = run.metadata
    stats = {}
    count = wet = mixed = snow = trace = 0
    for rows, v in trajectories(config, run, binary, block=block):
        count += len(rows)
        wet += int(np.count_nonzero(v["precipitation"] > 0))
        trace += int(
            np.count_nonzero((v["precipitation"] > 0) & (v["precipitation"] <= 0.05))
        )
        mixed += int(np.count_nonzero(v["phase"] == 2))
        snow += int(np.count_nonzero(v["snow_mm"] > 0))
        for key in ("slab", "roadsurf"):
            for start in ("reference", "air_start"):
                _accumulate(
                    stats.setdefault(f"{key}_minus_{start}", {}), v[start], v[key]
                )
    return dict(
        scope="Model differences only, no observational skill estimates",
        cycle=meta["init_time"],
        model=meta["model"],
        package=meta["package_version"],
        engine=meta["restart_contract"]["engine"],
        network=meta["network_version"],
        exposure=config.geography.exposure,
        members=len(meta["expected_members"]),
        samples=count,
        excluded=meta["samples"] - count,
        positive_precipitation_member_hours=wet,
        positive_up_to_005_mm_member_hours=trace,
        sleet_code_member_hours=mixed,
        roadsurf_snow_member_hours=snow,
        manifest_sha256=checksum(run.path / "manifest.json"),
        driver_sha256=checksum(binary),
        comparisons={k: _finish(v) for k, v in stats.items()},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("config", type=Path)
    p.add_argument("run", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("--block", type=int, default=64)
    args = p.parse_args()
    print(
        json.dumps(
            study(Config.load(args.config), Result(args.run), args.binary, args.block),
            indent=2,
            allow_nan=False,
        )
    )
