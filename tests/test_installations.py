"""Synthetic installation changes. No observation source is needed."""

import json
import sys

import numpy as np
import pandas as pd
import pytest

from examples.synthetic import fixture_messages
from stradacast import Forecast
from verification import cohort
from verification.analysis import compare
from verification.hazards import episodes
from verification.installations import reviewed_register
from verification.replay import replay
from verification.report import report
from verification.scores import match

START = pd.Timestamp("2026-01-01T00:00Z")
HOUR = pd.Timedelta(hours=1)


def installations(version="v"):
    return pd.DataFrame(
        dict(
            site=["station", "station"],
            lineage="A",
            sample_id=["low", "high"],
            network_version=version,
            installation_id=["first", "second"],
            valid_from=[START, START + 2 * HOUR],
            valid_until=[START + 2 * HOUR, START + 4 * HOUR],
            reviewed=True,
            validation_authorized=True,
        )
    )


def test_register_requires_review_and_non_overlapping_periods():
    x = installations()
    assert reviewed_register(x.iloc[::-1], "v").equals(x.iloc[::-1])
    invalid = [
        x.assign(reviewed=1),
        x.drop(columns=["installation_id", "valid_from", "valid_until"]).assign(
            valid_from_utc=START
        ),
        x.assign(validation_authorized=[True, False]),
        x.assign(validation_authorized=pd.array([True, None], dtype="boolean")),
        x.assign(valid_from=x.valid_from.dt.tz_localize(None)),
        x.assign(valid_from=x.valid_until),
        x.assign(valid_from=[START, START + HOUR]),
        x.assign(lineage=["A", "B"]),
        x.assign(installation_id=["a", "a"]),
        x.assign(site=["", "station"]),
        x.drop(columns="valid_until"),
        x.assign(valid_until=[pd.NaT, START + 3 * HOUR]),
    ]
    for register in invalid:
        with pytest.raises(ValueError):
            reviewed_register(register, "v")
    overlap = x.assign(
        valid_from=START, site=["a", "b"], lineage=["a", "b"], sample_id="low"
    )
    with pytest.raises(ValueError, match="sample_id"):
        reviewed_register(overlap, "v")
    with pytest.raises(ValueError, match="lineage"):
        reviewed_register(overlap.assign(sample_id=x.sample_id, lineage="A"), "v")


def observations(f):
    return f[["site", "lineage", "installation_id", "time"]].assign(
        quality_ok=True,
        mapping_ok=True,
        observed=-1.0,
        treatment="untreated",
        distance_m=0.0,
        elevation_difference_m=0.0,
        depth_difference_m=0.0,
        observation_minutes=0,
        lat=47.1,
        lon=9.45,
    )


def test_replay_is_valid_at_each_instant_and_follows_the_road(tmp_path, monkeypatch):
    from stradacast.config import Config

    cfg = Config.model_validate(
        dict(
            cache=tmp_path / "cache",
            weather=dict(loader="directory", path=tmp_path / "raw"),
            geography=dict(
                network=tmp_path / "network",
                exposure="open",
                points=[
                    dict(id=name, lon=9.45, lat=47.1, elevation=h)
                    for name, h in [("low", 480), ("high", 610)]
                ],
            ),
            execution=dict(hours=4, ensemble="single", scenarios=["natural"]),
            output=dict(path=tmp_path / "runs", profile="full", interval_minutes=15),
        )
    )
    api = Forecast(cfg)
    req = cfg.plan("ch1", START.to_pydatetime())
    cfg.weather.path.mkdir()
    (cfg.weather.path / "inputs.grib").write_bytes(
        b"".join(v for _, v in fixture_messages(req))
    )
    network = api.prepare()
    run = api.run(req.model, req.cycle)
    register = tmp_path / "reviewed.parquet"
    dates = installations(network.name)
    dates["valid_from"] = dates.valid_from.dt.tz_convert("Europe/Zurich")
    dates.iloc[::-1].to_parquet(register)
    out = tmp_path / "export"
    replay([run.path], network, register, out, "natural", 1, conditions=True, through=4)
    exported = pd.read_parquet(out / "forecast.parquet")
    assert exported.installation_id.tolist() == ["first", "second", "second"]
    assert exported.sample_id.tolist() == ["low", "high", "high"]
    assert exported.elevation_m.tolist() == [480, 610, 610]
    assert exported.lead_hours.tolist() == [1, 2, 3]
    assert exported.reserved_site.nunique() == 1
    doc = json.loads((out / "replay.json").read_text())
    assert doc["dated_installations"]
    assert doc["runs"][0]["outside_installation_hours"] == 1
    with run.open("natural/members") as src:
        expected = src.pavement_temperature.isel(member=0).values
        labels = pd.read_parquet(
            network / "samples.parquet", columns=["sample_id"]
        ).sample_id
        rows = pd.Index(labels).get_indexer(exported.sample_id)
        np.testing.assert_equal(exported.m0.to_numpy(), expected[rows, [3, 7, 11]])
    with pytest.raises(ValueError, match="No forecast hours"):
        replay([run.path], network, register, tmp_path / "outside", "natural", 4)
    cohort_dir = tmp_path / "cohort"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cohort",
            str(out / "forecast.parquet"),
            str(cohort_dir),
            "--winter",
            "2027",
            "--summer",
            "2026",
        ],
    )
    cohort.main()
    selected = pd.read_parquet(cohort_dir / "forecast.parquet")
    keys = pd.read_parquet(cohort_dir / "keys.parquet")
    assert keys.installation_id.tolist() == exported.installation_id.tolist()
    with pytest.raises(ValueError, match="outside installation"):
        cohort.split(selected.assign(valid_until=selected.time), 2027, 2026)
    actual = observations(selected)
    actual.loc[1, "installation_id"] = "first"
    actual.loc[1, "observed"] = -100
    actual.loc[2, "lat"] = 46.0
    actual["observed_wet"] = True
    actual["observed_wet_ok"] = True
    result = report(selected, actual, tmp_path / "report", "moves", 11)
    assert result["inclusion"] == {"included": 2, "physical_site": 1}
    assert result["conditions"]["wet"]["inclusion"] == result["inclusion"]
    assert sorted(s["lat"] for s in result["sites"]) == [46.0, 47.1]
    with pytest.raises(ValueError, match="installation_id"):
        match(selected, actual.drop(columns="installation_id"))
    other = selected.copy()
    other.loc[1, "installation_id"] = "different"
    paired = compare(selected, other, [f"m{i}" for i in range(11)], "development")
    assert paired.complete.tolist() == [True, False, True]


def test_persistence_and_episodes_do_not_cross_a_replacement():
    f = installations().assign(
        time=[START + HOUR, START + 2 * HOUR],
        init_time=START,
        issue_time=START,
        complete=True,
    )
    h = observations(f).assign(time=START, available_time=START)
    saved = cohort.persistence(f, h)
    assert saved.complete.tolist() == [True, False]
    assert pd.isna(saved.baseline.iloc[1]) and pd.isna(saved.measurement_time.iloc[1])
    with pytest.raises(ValueError, match="installation_id"):
        cohort.persistence(f, h.drop(columns="installation_id"))
    timing = episodes(f.assign(p=[1.0, 1.0], truth=[True, True]), "p", "truth")
    assert timing["segments"] == timing["matched"] == 2
    assert timing["duration"]["n"] == 0
