"""Offline extraction from saved, immutable runs for one scenario and selected hourly leads."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from stradacast.config import Config
from stradacast.ensemble import DESIGN, DRIVERS
from stradacast.exposure import network_manifest
from stradacast.grib import MODELS
from stradacast.ogd import checksum
from stradacast.storage import Result, StorageError

from .installations import PERIOD, in_service, reviewed_register
from .roadsurf.paired import reference as paired_reference
from .scores import holdout
from .targets import LAYERS, PRIMARY, UNITS, depths

WEATHER = {
    "ground_temperature": "height-adjusted ICON ground",
    "air_temperature": "height-adjusted ICON 2 m air",
    "native_ground_temperature": "native ICON ground",
    "native_air_temperature": "native ICON 2 m air",
}
COMPARATORS = {
    "slab_ensemble": "dry slab ensemble",
    "roadsurf_ensemble": "uncoupled RoadSurf ensemble",
}
BASELINES = {
    **COMPARATORS,
    **{k: name + " ensemble mean" for k, name in WEATHER.items()},
    **{k + "_ensemble": name + " ensemble" for k, name in WEATHER.items()},
    "road_control": "pavement temperature control member",
}


def extract(
    run: Result,
    network: Path,
    register: pd.DataFrame,
    scenario: str,
    lead: int,
    baseline: str | None = None,
    conditions: bool = False,
    through: int | None = None,
    *,
    target: str = PRIMARY,
    config: Config | None = None,
    binary: Path | None = None,
):
    """Extract consecutive hourly forecasts in time-major order. Never use observations here."""
    meta = run.metadata
    if lead < 1 or scenario not in meta["config"]["execution"]["scenarios"]:
        raise ValueError("Expected a positive hourly lead and a simulated scenario")
    balanced = meta["mode"] == "balanced"
    native = len(meta["expected_members"])
    # Runs predating the optional snow clock used the fixed solver.
    adaptive = meta["config"]["execution"].get("adaptive_snow", False)
    driver = DRIVERS.get(meta["config"]["execution"].get("ensemble", "balanced"))
    if balanced and (
        driver is None
        or type(adaptive) is not bool
        or meta.get("physical_draws") != list(DESIGN)
        or meta["restart_contract"]["engine"]
        != (driver.design if adaptive else driver.analysis_version)
        or meta.get("road_trajectories") != native * len(DESIGN)
    ):
        raise ValueError("Unexpected physical ensemble design")
    if (
        (not balanced and meta["mode"] != "raw_ensemble")
        or native
        not in (
            (1, MODELS[meta["model"]][1]) if balanced else (MODELS[meta["model"]][1],)
        )
        or meta["expected_members"] != list(range(native))
        or meta["exported_members"] != meta["expected_members"]
    ):
        raise ValueError("Require all native ensemble members in canonical order")
    if network_manifest(network)["version"] != meta["network_version"]:
        raise ValueError("Incompatible geographic version")
    mapping = reviewed_register(register, network.name)
    export = ["site", "lineage", "sample_id"]
    if "installation_id" in mapping:
        export.extend(PERIOD)
    points = pd.read_parquet(
        network / "samples.parquet",
        columns=[
            "sample_id",
            "supported",
            "category",
            "structure",
            "elevation",
            "sky_view",
        ],
    )
    indices = pd.Index(points.sample_id).get_indexer(mapping.sample_id)
    if (indices < 0).any() or not points.supported.iloc[indices].all():
        raise ValueError("Register includes missing or unsupported sample")
    end = lead if through is None else through
    if not 1 <= lead <= end <= 120:
        raise ValueError("Invalid lead bounds")
    start = pd.Timestamp(meta["init_time"]).tz_convert("UTC")
    when = pd.date_range(
        start + pd.Timedelta(hours=lead), periods=end - lead + 1, freq="h"
    )
    if when[-1] > pd.Timestamp(meta["state_time"]):
        raise ValueError("Lead beyond forecast end")
    instants = when.tz_localize(None)

    def values(group, variable, units="degC"):
        with run.open(group + "/members") as ds:
            np.testing.assert_array_equal(ds.member.values, meta["expected_members"])
            np.testing.assert_array_equal(ds["sample"].values, np.arange(len(points)))
            if variable not in ds:
                raise ValueError(f"Missing member field {variable}")
            field = ds[variable]
            if variable in LAYERS and (
                field.attrs.get("layer") != LAYERS.index(variable) + 2
                or field.attrs.get("depth_array") != "quality/layer_depth"
            ):
                raise ValueError("Unknown temperature layer")
            if variable == "precipitation":
                minutes = meta["time_axis"]["interval_minutes"]
                if (
                    field.attrs.get("units") != "mm"
                    or field.attrs.get("statistic") != "sum"
                    or field.attrs.get("interval_minutes") != minutes
                    or minutes not in (10, 15, 30, 60)
                ):
                    raise ValueError(
                        "Require complete interval amounts for threshold classifier"
                    )
                steps = 60 // minutes
                intervals = pd.date_range(
                    end=instants[-1], periods=len(when) * steps, freq=f"{minutes}min"
                )
                raw = (
                    field.sel(time=intervals)
                    .isel(sample=indices)
                    .transpose("time", "sample", "member")
                    .values
                )
                hourly = raw.reshape(len(when), steps, len(indices), -1).sum(
                    axis=1, dtype=float
                )
                return hourly.reshape(-1, len(meta["expected_members"]))
            if (
                field.attrs.get("units") != units
                or field.attrs.get("support") != "valid instant"
            ):
                raise ValueError(f"Require instantaneous {variable} in {units}")
            if variable == "conditions":
                if field.attrs.get(
                    "flag_meanings"
                ) != "damp wet standing_water has_frost has_ice has_snow slush" or list(
                    field.attrs.get("flag_masks", [])
                ) != [1, 2, 4, 8, 16, 32, 64]:
                    raise ValueError("Unrecognized condition flags")
            axes = ["time", "sample"]
            if balanced and group != "weather":
                np.testing.assert_array_equal(ds.physical.values, list(DESIGN))
                axes.append("physical")
            selected = field.sel(time=instants).isel(sample=indices)
            return selected.transpose(*axes, "member").values.reshape(
                len(when) * len(indices), -1
            )

    if target not in UNITS:
        raise ValueError("Unknown verification target")
    road = values(scenario, target, UNITS[target])
    out = pd.concat([mapping[export]] * len(when), ignore_index=True)
    out["time"] = when.repeat(len(mapping))
    out["forecast_minutes"] = 0
    out["complete"] = np.isfinite(road).all(axis=1)
    if target != PRIMARY:
        if conditions or any(arg is not None for arg in (baseline, config, binary)):
            raise ValueError("Conditions and comparators require pavement temperature")
        out["target"] = target
        out["units"] = UNITS[target]
        out["model_depth_m"] = np.tile(
            depths(run, target, indices, len(points)), len(when)
        )
    else:
        if baseline is None:
            baseline = (
                "native_air_temperature_ensemble" if balanced else "ground_temperature"
            )
        if baseline not in BASELINES:
            raise ValueError("Unknown temperature baseline")
        ensemble = baseline.endswith("_ensemble")
        if (config is not None) != (baseline in COMPARATORS) or (
            binary is not None
        ) != (baseline == "roadsurf_ensemble"):
            raise ValueError(
                "Supply the original config for slab or RoadSurf and a binary only for RoadSurf"
            )
        if config is not None:
            if scenario != "natural":
                raise ValueError(
                    "Slab and RoadSurf comparisons require the natural scenario"
                )
            reference = paired_reference(
                config,
                run,
                baseline.removesuffix("_ensemble"),
                binary,
                indices,
                lead,
                end,
            )
        elif baseline == "road_control":
            if meta["expected_members"][0] != 0:
                raise ValueError("Require member zero as control")
            reference = road[:, ::native].mean(1, keepdims=True, dtype=float)
        else:
            reference = values("weather", baseline.removesuffix("_ensemble"))
        out["complete"] &= np.isfinite(reference).all(axis=1)
        out["baseline"] = reference.mean(axis=1, dtype=float)
        out["baseline_name"] = (
            "mean of weather-control road draws"
            if balanced and baseline == "road_control"
            else BASELINES[baseline]
        )
        out["baseline_members"] = reference.shape[1] if ensemble else 1
        out["baseline_is_ensemble"] = ensemble
        if ensemble:
            for member, column in enumerate(reference.T):
                out[f"baseline_m{member}"] = column
    out["run_id"] = meta["id"]
    out["issue_time"] = meta["issue_time"]
    out["init_time"] = pd.Timestamp(meta["init_time"])
    out["reserved_site"] = out.lineage.map(holdout)
    out["scenario"] = scenario
    out["model"] = meta["model"]
    out["lead_hours"] = np.repeat(np.arange(lead, end + 1), len(mapping))
    out["initialization"] = meta["config"]["execution"]["initialization"]
    out["network_version"] = network.name
    for field, name in (
        ("category", "road_category"),
        ("structure", "structure"),
        ("elevation", "elevation_m"),
        ("sky_view", "sky_view"),
    ):
        out[name] = np.tile(points[field].to_numpy()[indices], len(when))
    if "region" in register:
        out["region"] = np.tile(register.region.to_numpy(), len(when))
    if conditions:
        bits = values(scenario, "conditions", "1")
        if (
            not np.issubdtype(bits.dtype, np.integer)
            or (bits > 127).any()
            or (bits < 0).any()
        ):
            raise ValueError("Invalid condition codes")
        for name, mask in (("wet", 2), ("ice", 16), ("snow", 32)):
            out["p_" + name] = ((bits & mask) != 0).mean(1)
        ground = values("weather", "ground_temperature")
        rain = values("weather", "precipitation")
        out["p_wet_subzero"] = ((rain >= 0.1) & (ground < 0)).mean(1)
        out.loc[~np.isfinite(ground + rain).all(1), "p_wet_subzero"] = np.nan
    out["weather_members"] = native
    out["physical_count"] = road.shape[1] // native
    out = pd.concat(
        [out, pd.DataFrame(road, columns=[f"m{i}" for i in range(road.shape[1])])],
        axis=1,
    )
    if "installation_id" in out:
        out = out.loc[in_service(out, out.time)].reset_index(drop=True)
    return out


def replay(
    paths: list[Path],
    network: Path,
    register: Path,
    destination: Path,
    scenario: str | None,
    lead: int,
    baseline: str | None = None,
    conditions: bool = False,
    through: int | None = None,
    *,
    target: str = PRIMARY,
    config: Path | None = None,
    binary: Path | None = None,
):
    """Pin experiments by run ID. Mixing models or initialization strategies is an error."""
    if not paths:
        raise ValueError("No runs supplied")
    end = lead if through is None else through
    if not 1 <= lead <= end <= 120:
        raise ValueError("Expected ordered positive lead bounds")
    sites = pd.read_parquet(register)
    plan = Config.load(config) if config is not None else None
    records = []
    frames = []
    contract = None
    for path in paths:
        run = Result(path)
        try:
            meta = run.verify()
        except StorageError as exc:
            raise ValueError("Run checksum or manifest mismatch") from exc
        if scenario is None:
            scenario = "representative" if meta["mode"] == "balanced" else "natural"
        key = (
            meta["model"],
            meta["config"]["execution"]["initialization"],
            meta["restart_contract"],
            meta["versions"],
            meta["package_version"],
            meta["revision"],
        )
        if contract is not None and contract != key:
            raise ValueError("Runs differ in model, initialization, version or physics")
        contract = key
        frames.append(
            extract(
                run,
                network,
                sites,
                scenario,
                lead,
                baseline,
                conditions,
                end,
                target=target,
                config=plan,
                binary=binary,
            )
        )
        records.append(
            dict(
                run=meta["id"],
                initialization=meta["init_time"],
                manifest=checksum(path / "manifest.json"),
                exported_site_hours=len(frames[-1]),
                outside_installation_hours=sites.site.nunique() * (end - lead + 1)
                - len(frames[-1]),
            )
        )
    forecasts = pd.concat(frames, ignore_index=True)
    if forecasts.empty:
        raise ValueError("No forecast hours within reviewed installation periods")
    if forecasts.duplicated(["site", "time"]).any():
        raise ValueError("Repeated run or ambiguous site-hour")
    destination.mkdir(parents=True, exist_ok=False)
    table = destination / "forecast.parquet"
    forecasts.sort_values(["time", "site"]).to_parquet(table, index=False)
    evidence = dict(
        status="retrospective only",
        target=target,
        units=UNITS[target],
        baseline=forecasts.baseline_name.iloc[0] if target == PRIMARY else None,
        baseline_members=int(forecasts.baseline_members.iloc[0])
        if target == PRIMARY
        else 0,
        comparator_config_sha256=checksum(config) if config else None,
        comparator_driver_sha256=checksum(binary) if binary else None,
        model=meta["model"],
        members=int(
            forecasts.weather_members.iloc[0] * forecasts.physical_count.iloc[0]
        ),
        weather_members=meta["expected_members"],
        physical_draws=meta.get("physical_draws", []),
        scenario=scenario,
        lead_hours=lead,
        through_hours=end,
        conditions=conditions,
        network=network.name,
        runs=records,
        register_sha256=checksum(register),
        dated_installations="installation_id" in sites,
        forecast_sha256=checksum(table),
        rows=len(forecasts),
    )
    (destination / "replay.json").write_text(json.dumps(evidence, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--register", type=Path, required=True)
    parser.add_argument("--scenario")
    parser.add_argument("--lead", type=int, required=True)
    parser.add_argument("--target", choices=tuple(UNITS), default=PRIMARY)
    parser.add_argument("--baseline", choices=tuple(BASELINES))
    parser.add_argument("--conditions", action="store_true")
    parser.add_argument("--through", type=int)
    parser.add_argument(
        "--config",
        type=Path,
        help="Original local cold-start plan for slab or RoadSurf replay",
    )
    parser.add_argument(
        "--roadsurf-binary", type=Path, help="Trusted local uncoupled comparison driver"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    replay(
        args.runs,
        args.network,
        args.register,
        args.output,
        args.scenario,
        args.lead,
        args.baseline,
        args.conditions,
        args.through,
        target=args.target,
        config=args.config,
        binary=args.roadsurf_binary,
    )


if __name__ == "__main__":
    main()
