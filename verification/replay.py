"""Offline extraction from saved, immutable runs for one lead and scenario."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from stradacast.exposure import network_manifest
from stradacast.ogd import checksum
from stradacast.storage import Result

from .scores import holdout

BASELINES = {
    "ground_temperature": "height-adjusted ICON ground",
    "air_temperature": "height-adjusted ICON 2 m air",
    "native_ground_temperature": "native ICON ground",
    "native_air_temperature": "native ICON 2 m air",
}


def extract(
    run: Result,
    network: Path,
    register: pd.DataFrame,
    scenario: str,
    lead: int,
    baseline: str = "ground_temperature",
):
    """Extract one forecast per site at one hourly lead. Never use observations here."""
    meta = run.metadata
    if lead < 1 or scenario not in meta["config"]["execution"]["scenarios"]:
        raise ValueError("Expected a positive hourly lead and a simulated scenario")
    if (
        meta["mode"] != "raw_ensemble"
        or meta["exported_members"] != meta["expected_members"]
    ):
        raise ValueError("Require all native ensemble members in canonical order")
    if network_manifest(network)["version"] != meta["network_version"]:
        raise ValueError("Incompatible geographic version")
    cols = ["site", "lineage", "sample_id", "network_version", "reviewed"]
    mapping = register[cols].copy()
    if (
        mapping.empty
        or mapping.isna().any().any()
        or any(mapping[k].duplicated().any() for k in ("site", "lineage", "sample_id"))
        or not mapping.reviewed.eq(True).all()
        or not mapping.network_version.eq(network.name).all()
    ):
        raise ValueError(
            "Require unique reviewed site, lineage and sample on this network"
        )
    points = pd.read_parquet(
        network / "samples.parquet", columns=["sample_id", "supported"]
    )
    indices = pd.Index(points.sample_id).get_indexer(mapping.sample_id)
    if (indices < 0).any() or not points.supported.iloc[indices].all():
        raise ValueError("Register includes missing or unsupported sample")
    when = pd.Timestamp(meta["init_time"]) + pd.Timedelta(hours=lead)
    if when > pd.Timestamp(meta["state_time"]):
        raise ValueError("Lead beyond forecast end")
    instant = when.tz_convert("UTC").tz_localize(None).to_datetime64()

    def values(group, variable):
        with run.open(group + "/members") as ds:
            np.testing.assert_array_equal(ds.member.values, meta["expected_members"])
            np.testing.assert_array_equal(ds["sample"].values, np.arange(len(points)))
            field = ds[variable]
            if (
                field.attrs.get("units") != "degC"
                or field.attrs.get("support") != "valid instant"
            ):
                raise ValueError("Require instantaneous temperatures in Celsius")
            return (
                field.sel(time=instant)
                .isel(sample=indices)
                .transpose("sample", "member")
                .values
            )

    road = values(scenario, "pavement_temperature")
    if baseline not in BASELINES:
        raise ValueError("Unknown temperature baseline")
    reference = values("weather", baseline)
    out = mapping[["site", "lineage"]].reset_index(drop=True)
    out["time"] = when
    out["forecast_minutes"] = 0
    out["complete"] = np.isfinite(road).all(axis=1) & np.isfinite(reference).all(axis=1)
    out["baseline"] = reference.mean(axis=1)
    out["baseline_name"] = BASELINES[baseline] + " ensemble mean"
    out["run_id"] = meta["id"]
    out["issue_time"] = meta["issue_time"]
    out["init_time"] = pd.Timestamp(meta["init_time"])
    out["reserved_site"] = out.lineage.map(holdout)
    for member, column in enumerate(road.T):
        out[f"m{member}"] = column
    return out


def replay(
    paths: list[Path],
    network: Path,
    register: Path,
    destination: Path,
    scenario: str,
    lead: int,
    baseline: str = "ground_temperature",
):
    """Pin experiments by run ID. Mixing models or initialization strategies is an error."""
    if not paths:
        raise ValueError("No runs supplied")
    sites = pd.read_parquet(register)
    records = []
    frames = []
    contract = None
    for path in paths:
        run = Result(path)
        meta = run.metadata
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
        if checksum(path / "SHA256SUMS") != meta["checksums_digest"]:
            raise ValueError("Damaged digest index")
        with (path / "SHA256SUMS").open() as digests:
            for line in digests:
                expected, relative = line.rstrip("\n").split("  ", 1)
                item = (path / relative).resolve()
                if (
                    not item.is_relative_to(path.resolve())
                    or checksum(item) != expected
                ):
                    raise ValueError("Run checksum mismatch")
        frames.append(extract(run, network, sites, scenario, lead, baseline))
        records.append(
            dict(
                run=meta["id"],
                initialization=meta["init_time"],
                manifest=checksum(path / "manifest.json"),
            )
        )
    forecasts = pd.concat(frames, ignore_index=True)
    if forecasts.duplicated(["site", "time"]).any():
        raise ValueError("Repeated run or ambiguous site-hour")
    destination.mkdir(parents=True, exist_ok=False)
    table = destination / "forecast.parquet"
    forecasts.sort_values(["time", "site"]).to_parquet(table, index=False)
    evidence = dict(
        status="retrospective only",
        target="pavement_temperature",
        units="degC",
        baseline=BASELINES[baseline] + " ensemble mean",
        model=meta["model"],
        members=len(meta["expected_members"]),
        scenario=scenario,
        lead_hours=lead,
        network=network.name,
        runs=records,
        register_sha256=checksum(register),
        forecast_sha256=checksum(table),
        rows=len(forecasts),
    )
    (destination / "replay.json").write_text(json.dumps(evidence, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--register", type=Path, required=True)
    parser.add_argument("--scenario", default="natural")
    parser.add_argument("--lead", type=int, required=True)
    parser.add_argument(
        "--baseline", choices=tuple(BASELINES), default="ground_temperature"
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
    )


if __name__ == "__main__":
    main()
