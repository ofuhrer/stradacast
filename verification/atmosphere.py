"""Check atmospheric forcing against frozen SwissMetNet files. Never load pavement targets."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from stradacast.exposure import network_manifest
from stradacast.grib import MODELS
from stradacast.ogd import checksum
from stradacast.storage import Result, current

from .scores import continuous
from .smn import asset
from .station_forecast import FIELDS, geometry

COLUMNS = {"t": ("tre200s0", "tde200s0"), "h": ("gre000h0",)}
KEY = ["station_abbr", "reference_timestamp"]


def observations(
    snapshot: Path,
    sites: list[str],
    times: pd.DatetimeIndex,
    frequency: str,
    files: dict,
    series: str = "now",
) -> pd.DataFrame:
    """Return rows in station-major order, with duplicates marked before matching."""
    frames = []
    for site in sites:
        name = asset(site, frequency, series)
        entry = files[name]
        if entry["status"] == 404:
            continue
        path = snapshot / name
        if (
            entry["status"] != (206 if series == "recent" else 200)
            or checksum(path) != entry["sha256"]
        ):
            raise ValueError(f"Invalid snapshot asset {name}")
        frame = pd.read_csv(
            path, sep=";", encoding="cp1252", keep_default_na=False, dtype=str
        )
        if not frame.station_abbr.eq(site).all():
            raise ValueError(f"Station mismatch in {name}")
        frame["reference_timestamp"] = pd.to_datetime(
            frame.reference_timestamp, format="%d.%m.%Y %H:%M", utc=True, errors="raise"
        )
        if entry.get("start", 0) and (
            frame.empty or frame.reference_timestamp.min() > times.min()
        ):
            raise ValueError(
                f"Requested period may precede the retained records of {name}"
            )
        frame = frame[frame.reference_timestamp.isin(times)].copy()
        for code in COLUMNS[frequency]:
            if code not in frame:
                frame[code] = np.nan
            frame[code] = pd.to_numeric(frame[code].replace("", np.nan), errors="raise")
        frames.append(frame[[*KEY, *COLUMNS[frequency]]])
    keys = pd.MultiIndex.from_product([sites, times], names=KEY)
    if not frames:
        return pd.DataFrame(np.nan, index=keys, columns=COLUMNS[frequency]).assign(
            duplicate=False
        )
    data = pd.concat(frames, ignore_index=True)
    data["duplicate"] = data.duplicated(KEY, keep=False)
    result = data.drop_duplicates(KEY).set_index(KEY).reindex(keys)
    result["duplicate"] = result.duplicate.eq(True)
    return result


def verify_files(run: Result) -> dict:
    meta = run.metadata
    listing = run.path / "SHA256SUMS"
    if checksum(listing) != meta["checksums_digest"]:
        raise ValueError("Invalid checksum list")
    expected = {
        p.relative_to(run.path).as_posix() for p in run.path.rglob("*") if p.is_file()
    } - {"manifest.json", "SHA256SUMS"}
    for line in listing.read_text().splitlines():
        digest, key = line.split("  ", 1)
        if (
            key not in expected
            or not (run.path / key).resolve().is_relative_to(run.path.resolve())
            or checksum(run.path / key) != digest
        ):
            raise ValueError(f"Invalid file {key}")
        expected.remove(key)
    if expected:
        raise ValueError("Incomplete file listing")
    return meta


def forecasts(run: Result, network: Path, stations: Path, first: int, last: int):
    meta = verify_files(run)
    info = network_manifest(network)
    config = meta["config"]
    points = geometry(stations)
    if (
        info["version"] != meta["network_version"]
        or info["selection"]["points"] != [p.model_dump(mode="json") for p in points]
        or config["geography"]["exposure"] != "open"
        or config["physics"]["mode"] != "standard"
        or config["execution"]["initialization"] != "cold"
        or config["execution"]["scenarios"] != ["natural"]
        or meta["time_axis"]["interval_minutes"] != 60
        or meta["mode"] != "raw_ensemble"
        or meta["masked"] != 0
    ):
        raise ValueError("Expected the unmasked hourly open station experiment")
    rows = pd.read_parquet(
        network / "samples.parquet", columns=["sample_id", "elevation"]
    )
    sites = rows.sample_id.tolist()
    if sorted(sites) != sorted(p.id for p in points):
        raise ValueError("Incorrect sample identities")
    start = pd.Timestamp(meta["init_time"])
    if start.tzinfo is None or not 1 <= first <= last <= MODELS[meta["model"]][2]:
        raise ValueError("Require UTC initialization and valid positive leads")
    times = pd.date_range(
        start.tz_convert("UTC") + pd.Timedelta(hours=first),
        periods=last - first + 1,
        freq="h",
    )
    members = list(range(MODELS[meta["model"]][1]))
    if members != meta["expected_members"] or members != meta["exported_members"]:
        raise ValueError("Missing ensemble members")
    predictions = {}
    with run.open("weather/members") as ds:
        part = ds.isel(time=slice(first - 1, last))
        np.testing.assert_array_equal(part["sample"].values, np.arange(len(rows)))
        np.testing.assert_array_equal(part.member.values, members)
        np.testing.assert_array_equal(
            part.time.values, times.tz_localize(None).to_numpy()
        )
        for key in FIELDS:
            field = part[key]
            flux = key in ("direct", "diffuse")
            if (
                field.dims != ("sample", "member", "time")
                or field.attrs["units"] != ("W m-2" if flux else "degC")
                or field.attrs["statistic"] != ("mean" if flux else "point")
                or (flux and field.attrs["interval_minutes"] != 60)
            ):
                raise ValueError(f"Unexpected support or units for {key}")
            predictions[key] = (
                field.transpose("sample", "time", "member")
                .values.astype(float)
                .reshape(-1, len(members))
            )
    predictions["global_radiation"] = predictions.pop("direct") + predictions.pop(
        "diffuse"
    )
    return sites, times, np.repeat(rows.elevation.to_numpy(), len(times)), predictions


def evaluate(
    x: np.ndarray,
    observed: pd.Series,
    duplicate: pd.Series,
    include: np.ndarray,
    complete: np.ndarray,
) -> dict:
    y = observed.to_numpy(dtype=float)
    dup = duplicate.to_numpy(dtype=bool)
    exists = np.isfinite(y)
    matched = include & ~dup & exists & complete
    return dict(
        candidates=int(include.sum()),
        duplicate=int((include & dup).sum()),
        missing=int((include & ~dup & ~exists).sum()),
        incomplete_forecast=int((include & ~dup & exists & ~complete).sum()),
        sites=int(observed.index.get_level_values(0)[matched].nunique()),
        scores=continuous(x[matched], y[matched]) if matched.any() else None,
    )


def paired_sources(
    stations: Path,
    snapshot: Path,
    sites: list[str],
    times: pd.DatetimeIndex,
    earlier: Path | None,
    boundary: pd.Timestamp | None,
):
    windows = [(snapshot, "now", times)]
    if earlier is not None or boundary is not None:
        if (
            earlier is None
            or boundary is None
            or boundary.tzinfo is None
            or not times[0] < boundary <= times[-1]
        ):
            raise ValueError(
                "Specify a recent snapshot and a timezone-aware split inside the evaluation window"
            )
        windows = [
            (earlier, "recent", times[times < boundary]),
            (snapshot, "now", times[times >= boundary]),
        ]
    tables = {freq: [] for freq in COLUMNS}
    records = []
    for folder, kind, window in windows:
        index = folder / "snapshot.json"
        record = json.loads(index.read_text())
        if (
            checksum(stations) != record["stations_sha256"]
            or record.get("series", "now") != kind
        ):
            raise ValueError("Station catalogue or series changed")
        files = record["files"]
        for freq in COLUMNS:
            tables[freq].append(observations(folder, sites, window, freq, files, kind))
        records.append(
            dict(
                series=kind,
                first_time=window[0].isoformat(),
                last_time=window[-1].isoformat(),
                snapshot_sha256=checksum(index),
                snapshot_start=record["started"],
                snapshot_end=max(item["fetched"] for item in files.values()),
                unavailable_files=sum(item["status"] == 404 for item in files.values()),
            )
        )
    keys = pd.MultiIndex.from_product([sites, times], names=KEY)
    return {
        k: pd.concat(parts, verify_integrity=True).reindex(keys)
        for k, parts in tables.items()
    }, records


def report(
    run: Result,
    network: Path,
    stations: Path,
    snapshot: Path,
    first: int,
    last: int,
    earlier: Path | None = None,
    boundary: pd.Timestamp | None = None,
) -> dict:
    sites, times, elevation, pred = forecasts(run, network, stations, first, last)
    obs, records = paired_sources(stations, snapshot, sites, times, earlier, boundary)
    strata = {
        "all": np.ones(len(elevation), dtype=bool),
        "below_800m": elevation < 800,
        "800_to_below_1500m": (elevation >= 800) & (elevation < 1500),
        "1500m_and_above": elevation >= 1500,
    }
    valid = {k: np.isfinite(x).all(axis=1) for k, x in pred.items()}
    valid["air_temperature"] = valid["native_air_temperature"] = (
        valid["air_temperature"] & valid["native_air_temperature"]
    )
    fields = {}
    for key, x in pred.items():
        masks = strata.copy()
        if key == "global_radiation":
            obs_table = obs["h"]
            column = "gre000h0"
            masks["09_to_15_utc"] = np.tile(
                (times.hour >= 9) & (times.hour <= 15), len(sites)
            )
        else:
            obs_table = obs["t"]
            column = "tde200s0" if key == "dew_point" else "tre200s0"
        fields[key] = {
            name: evaluate(x, obs_table[column], obs_table.duplicate, mask, valid[key])
            for name, mask in masks.items()
        }
    meta = run.metadata
    inventory = sorted(
        (item["file"], item["bytes"], item["sha256"]) for item in meta["input_assets"]
    )
    return dict(
        source="MeteoSwiss",
        model=meta["model"],
        cycle=meta["init_time"],
        network=network.name,
        run=meta["id"],
        members=len(meta["expected_members"]),
        station_count=len(sites),
        first_lead=first,
        last_lead=last,
        station_sha256=checksum(stations),
        forecast_start=meta["generated"],
        raw_inputs=len(inventory),
        raw_inventory_sha256=hashlib.sha256(
            json.dumps(inventory, separators=(",", ":")).encode()
        ).hexdigest(),
        sources=records,
        forecast_sha256=meta["checksums_digest"],
        manifest_sha256=checksum(run.path / "manifest.json"),
        fields=fields,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("model", choices=["ch1", "ch2"])
    parser.add_argument("stations", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--first", type=int, default=6)
    parser.add_argument("--last", type=int, default=27)
    parser.add_argument("--recent", type=Path)
    parser.add_argument("--split", type=pd.Timestamp)
    args = parser.parse_args()
    result = Result(current(args.root / args.model))
    if result.metadata["model"] != args.model:
        raise ValueError("Unexpected model in forecast directory")
    network = current(args.root / "network")
    print(
        json.dumps(
            report(
                result,
                network,
                args.stations,
                args.snapshot,
                args.first,
                args.last,
                args.recent,
                args.split,
            ),
            indent=2,
            allow_nan=False,
        )
    )
