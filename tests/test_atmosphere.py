"""Synthetic station files and independent full-ensemble forcing diagnostics."""

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from examples.synthetic import fixture_messages
from stradacast.grib import Request
from stradacast.ogd import checksum
from verification import smn
from verification.atmosphere import forecasts, observations, report
from verification.station_forecast import forecast, geometry

STATIONS = """station_abbr;station_coordinates_wgs84_lon;station_coordinates_wgs84_lat;station_height_masl
BBB;9.46;47.11;1580
AAA;9.45;47.10;480
"""
T = "station_abbr;reference_timestamp;tre200s0;tde200s0\n"
H = "station_abbr;reference_timestamp;gre000h0\n"


def test_station_scores_use_exact_instants_and_hourly_means(tmp_path, monkeypatch):
    stations = tmp_path / "sites.csv"
    stations.write_text(STATIONS)
    raw = tmp_path / "raw"
    raw.mkdir()
    cycle = datetime(2026, 1, 1, 12, tzinfo=UTC)
    req = Request("ch1", cycle, 2)
    (raw / "input.grib2").write_bytes(b"".join(m for _, m in fixture_messages(req)))
    run = forecast(stations, raw, tmp_path, "ch1", cycle, 2, 2)
    network = tmp_path / "network" / run.metadata["network_version"]
    names, times, z, pred = forecasts(run, network, stations, 1, 2)
    assert names == ["AAA", "BBB"]
    assert list(times.hour) == [13, 14]
    np.testing.assert_array_equal(z, [480, 480, 1580, 1580])
    np.testing.assert_allclose(pred["global_radiation"][:, 0], [100, 300, 100, 300])
    assert pred["air_temperature"].shape == (4, 11)
    assert pred["air_temperature"][2, 0] < pred["native_air_temperature"][2, 0]
    data = {
        ("AAA", "t"): T
        + "AAA;01.01.2026 12:50;88;88\nAAA;01.01.2026 13:00;1;\nAAA;01.01.2026 14:00;2;-1\n",
        ("BBB", "t"): T
        + "BBB;01.01.2026 13:00;3;-1\nBBB;01.01.2026 13:00;3;-1\nBBB;01.01.2026 14:00;;-3\n",
        ("AAA", "h"): H + "AAA;01.01.2026 13:00;95\nAAA;01.01.2026 14:00;295\n",
    }
    snap = tmp_path / "obs"

    def fetch(url, dest):
        site, kind = dest.stem.split("_")[1:3]
        value = data.get((site.upper(), kind))
        assert url.endswith(dest.name)
        if value is None:
            return dict(status=404)
        dest.write_text(value)
        return dict(status=200, sha256=checksum(dest))

    monkeypatch.setattr(smn, "retrieve", fetch)
    monkeypatch.setattr(smn, "sleep", lambda _: None)
    smn.snapshot(stations, snap)
    with pytest.raises(FileExistsError):
        smn.snapshot(stations, snap)
    result = report(run, network, stations, snap, 1, 2)
    json.dumps(result, allow_nan=False)
    fields = result["fields"]
    for key in ("air_temperature", "native_air_temperature"):
        air = fields[key]["all"]
        assert air["missing"] == air["duplicate"] == air["sites"] == 1
        assert air["scores"]["n"] == 2
        assert air["scores"]["bias"] == pytest.approx(-0.65, abs=1e-4)
    assert fields["dew_point"]["all"]["scores"]["n"] == 2
    sw = fields["global_radiation"]
    assert sw["all"]["missing"] == 2
    assert sw["1500m_and_above"]["scores"] is None
    assert sw["09_to_15_utc"]["scores"]["mae"] == pytest.approx(5)
    assert sw["all"]["scores"]["crps"] == pytest.approx(5)
    path = snap / smn.asset("AAA", "t")
    path.write_text("changed")
    with pytest.raises(ValueError, match="snapshot asset"):
        report(run, network, stations, snap, 1, 2)
    (run.path / "SHA256SUMS").write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        forecasts(run, network, stations, 1, 2)


def test_station_identity_and_absent_series(tmp_path):
    stations = tmp_path / "sites.csv"
    stations.write_text(STATIONS.replace("AAA", "BBB"))
    with pytest.raises(ValueError, match="distinct"):
        geometry(stations)
    times = pd.date_range("2026-01-01T00:00Z", periods=2, freq="h")
    name = smn.asset("BBB", "h")
    no_data = observations(tmp_path, ["BBB"], times, "h", {name: dict(status=404)})
    assert no_data.gre000h0.isna().all()
    file = tmp_path / name
    file.write_text(H + "AAA;01.01.2026 01:00;2\n")
    with pytest.raises(ValueError, match="Station mismatch"):
        observations(
            tmp_path,
            ["BBB"],
            times,
            "h",
            {name: dict(status=200, sha256=checksum(file))},
        )


def test_resume_snapshot_rechecks_completed_files(tmp_path, monkeypatch):
    stations = tmp_path / "stations.csv"
    stations.write_text(STATIONS)
    out = tmp_path / "snapshot"
    calls = []

    def collect(url, path):
        calls.append(path.name)
        if len(calls) == 2:
            raise TimeoutError()
        path.write_text(T)
        return dict(status=200, sha256=checksum(path))

    monkeypatch.setattr(smn, "retrieve", collect)
    monkeypatch.setattr(smn, "sleep", lambda _: None)
    with pytest.raises(TimeoutError):
        smn.snapshot(stations, out)
    first = out / calls[0]
    assert first.exists() and not (out / "snapshot.json").exists()
    first.write_text("wrong")
    with pytest.raises(ValueError, match="Changed measurement"):
        smn.snapshot(stations, out)
    first.write_text(T)
    smn.snapshot(stations, out)
    files = json.loads((out / "snapshot.json").read_text())["files"]
    assert len(files) == 4 and len(calls) == 5 and calls.count(first.name) == 1


def test_exact_time_and_finite_support(tmp_path):
    from verification.atmosphere import evaluate

    times = pd.date_range("2026-01-01T00:00Z", periods=4, freq="h")
    name = smn.asset("AAA", "h")
    path = tmp_path / name
    path.write_text(
        H
        + "AAA;01.01.2026 00:00;-1\nAAA;01.01.2026 01:00;inf\nAAA;01.01.2026 02:10;5\nAAA;01.01.2026 03:00;9\n"
    )
    obs = observations(
        tmp_path, ["AAA"], times, "h", {name: dict(status=200, sha256=checksum(path))}
    )
    x = np.array([[0.0, 0.0], [0.0, 0.0], [5.0, 5.0], [9.0, np.nan]])
    summary = evaluate(
        x,
        obs.gre000h0,
        obs.duplicate,
        np.ones(4, dtype=bool),
        np.isfinite(x).all(axis=1),
    )
    assert summary["scores"]["n"] == 1 and summary["scores"]["bias"] == 1
    assert summary["missing"] == 2 and summary["incomplete_forecast"] == 1


def test_disjoint_snapshot_windows_and_station_order(tmp_path):
    from verification.atmosphere import paired_sources

    stations = tmp_path / "stations.csv"
    stations.write_text(STATIONS)
    times = pd.date_range("2026-01-01T00:00Z", periods=2, freq="h")
    sites = ["BBB", "AAA"]
    for version, offset in (("now", 10), ("recent", 0)):
        folder = tmp_path / version
        folder.mkdir()
        records = {}
        for index, site in enumerate(sites):
            for freq, header in (("h", H), ("t", T)):
                name = smn.asset(site, freq, version)
                file = folder / name
                rows = [
                    f"{site};01.01.2026 0{hour}:00;{index + offset}"
                    + (";3" if freq == "t" else "")
                    for hour in [0, 1]
                ]
                file.write_text(header + "\n".join(rows) + "\n")
                records[name] = dict(
                    status=200 if version == "now" else 206,
                    sha256=checksum(file),
                    fetched="2026-01-01T07:00Z",
                )
        (folder / "snapshot.json").write_text(
            json.dumps(
                dict(
                    series=version,
                    stations_sha256=checksum(stations),
                    started="2026-01-01T06:00Z",
                    files=records,
                )
            )
        )
    obs, meta = paired_sources(
        stations, tmp_path / "now", sites, times, tmp_path / "recent", times[1]
    )
    assert obs["h"].gre000h0.tolist() == [0, 10, 1, 11]
    assert obs["t"].tre200s0.tolist() == [0, 10, 1, 11]
    assert meta[0]["last_time"] < meta[1]["first_time"]
    with pytest.raises(ValueError, match="timezone-aware split"):
        paired_sources(
            stations, tmp_path / "now", sites, times, tmp_path / "recent", None
        )


def test_recent_tail_preserves_header_and_rejects_version_change(tmp_path, monkeypatch):
    from io import BytesIO

    destination = tmp_path / "test.csv"
    head = H.encode()
    row = b"AAA;01.01.2026 01:00;1\r\n"
    body = head + row * 3200

    class Range(BytesIO):
        status = 206
        headers: dict

    tag = '"initial"'

    def request(req, timeout):
        start, end = map(int, req.headers["Range"].removeprefix("bytes=").split("-"))
        data = Range(body[start : end + 1])
        data.headers = {
            "ETag": tag if start else '"initial"',
            "Content-Range": f"bytes {start}-{end}/{len(body)}",
        }
        if start:
            assert req.get_header("If-match") == '"initial"'
        return data

    monkeypatch.setattr(smn, "urlopen", request)
    meta = smn.recent_tail("https://example.org/test.csv", destination)
    assert meta["sha256"] == checksum(destination)
    contents = destination.read_bytes()
    assert contents.startswith(head + row)
    assert contents.endswith(row)
    assert len(contents) < len(body)
    tag = '"changed"'
    with pytest.raises(ValueError, match="Inconsistent version"):
        smn.recent_tail("https://example.org/test.csv", destination)
