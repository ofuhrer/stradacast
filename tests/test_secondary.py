"""Offline continuous targets must retain their physical meaning through replay."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from examples.synthetic import fixture_messages
from stradacast import Forecast
from stradacast.metadata import LAYER_FIELDS
from verification import cohort, replay, report
from verification.targets import depths


def test_secondary_replay(tmp_path, monkeypatch):
    plan = Path(__file__).resolve().parents[1] / "examples" / "offline.toml"
    fc = Forecast.from_config(
        plan,
        execution=dict(ensemble="single", scenarios=["natural"]),
        cache=tmp_path / "cache",
        geography={"network": tmp_path / "roads"},
        weather={"path": tmp_path / "raw"},
        output={"path": tmp_path / "runs", "products": "members", "profile": "full"},
    )
    start = datetime(2026, 1, 1, tzinfo=UTC)
    fc.config.weather.path.mkdir()
    (fc.config.weather.path / "fixture.grib").write_bytes(
        b"".join(m for _, m in fixture_messages(fc.config.plan("ch1", start)))
    )
    network = fc.prepare()
    run = fc.run("ch1", start)
    register = tmp_path / "register.parquet"
    sites = pd.DataFrame(
        dict(
            site=["s1"],
            lineage=["A"],
            network_version=[network.name],
            sample_id=["valley"],
            reviewed=[True],
        )
    )
    sites.to_parquet(register)
    for target, units, depth in (
        ("temperature_l2", "degC", 0.05),
        ("temperature_l3", "degC", 0.15),
        ("temperature_l4", "degC", 0.4),
        ("water", "mm", 0),
        ("frost", "mm", 0),
        ("snow_depth", "cm", 0),
    ):
        out = tmp_path / target
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "replay",
                "--network",
                str(network),
                "--register",
                str(register),
                "--lead",
                "1",
                "--through",
                "2",
                "--target",
                target,
                "--output",
                str(out),
                str(run.path),
            ],
        )
        replay.main()
        manifest = json.loads((out / "replay.json").read_text())
        assert (manifest["target"], manifest["units"], manifest["baseline"]) == (
            target,
            units,
            None,
        )
        selected = out / "development"
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "cohort",
                str(out / "forecast.parquet"),
                str(selected),
                "--winter",
                "2027",
                "--summer",
                "2026",
            ],
        )
        cohort.main()
        f = pd.read_parquet(selected / "forecast.parquet")
        assert "baseline" not in f and len(f) == 2
        keys = pd.read_parquet(selected / "keys.parquet")
        np.testing.assert_allclose(keys.pop("model_depth_m"), depth)
        assert keys.units.eq(units).all() and keys.target.eq(target).all()
        observed = keys.assign(
            quality_ok=True,
            mapping_ok=True,
            treatment="untreated",
            distance_m=0,
            elevation_difference_m=0,
            observation_minutes=0,
            sensor_depth_m=depth,
            observed=f[[f"m{i}" for i in range(11)]].astype(float).mean(axis=1) + 1,
        )
        observed.to_parquet(out / "obs.parquet")
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "report",
                str(out / "score"),
                "--forecasts",
                str(selected / "forecast.parquet"),
                "--observations",
                str(out / "obs.parquet"),
                "--members",
                "11",
                "--label",
                "Synthetic",
            ],
        )
        report.main()
        data = json.loads((out / "score" / "scores.json").read_text())
        assert data["units"] == units and data["conditions"] == {}
        (row,) = data["scores"]
        assert row["n"] == 2 and row["bias"] == pytest.approx(-1)
        assert row["crps"] >= 0 and "subzero" not in row
        with pytest.raises(ValueError, match="units"):
            report.report(f, observed.assign(units="m"), out, "Synthetic", 11)
        with pytest.raises(ValueError, match="target"):
            report.report(f, observed.assign(target="other"), out, "Synthetic", 11)
        if depth:
            obs = observed.assign(
                sensor_depth_m=[depth + 0.01, depth + 0.011], depth_difference_m=0
            )
            result = report.report(f, obs.iloc[::-1], out / "screen", "Synthetic", 11)
            assert result["inclusion"] == {"included": 1, "footprint": 1}
        else:
            result = report.report(
                f.assign(m1=[np.nan, 0]),
                observed.assign(observed=[0, -1]),
                out / "screen",
                "Synthetic",
                11,
            )
            assert result["inclusion"] == {"quality": 1, "missing": 1}
            assert not result["scores"]
    with pytest.raises(ValueError, match="pavement temperature"):
        replay.extract(
            run, network, sites, "natural", 1, target="water", conditions=True
        )
    with pytest.raises(ValueError, match="pavement temperature"):
        cohort.persistence(f, observed)
    with pytest.raises(ValueError, match="pavement temperature"):
        report.report(f, observed, tmp_path, "Synthetic", 11, reference=f)


def test_layer_conventions():
    quality = xr.Dataset(
        {
            "layer_depth": (
                ("sample", "layer"),
                [[0.01, 0.05, 0.15, 0.4], [0.01, 0.04, 0.09, 0.16]],
                dict(
                    units="m",
                    positive="down",
                    reference="top of pavement",
                    location="layer centre",
                    fields=LAYER_FIELDS,
                ),
            )
        },
        coords={"sample": [0, 1], "layer": [1, 2, 3, 4]},
    )

    class Run:
        def open(self, name):
            assert name == "quality"
            return quality

    np.testing.assert_allclose(depths(Run(), "temperature_l2", [1, 0], 2), [0.04, 0.05])
    quality.layer_depth.attrs["positive"] = "up"
    with pytest.raises(ValueError, match="depth convention"):
        depths(Run(), "temperature_l2", [0], 2)


def test_depth_pairing_by_site_and_treatment(tmp_path):
    # A single layer number can correspond to different depths within a network.
    f = cohort.split(
        pd.DataFrame(
            dict(
                site=["ordinary", "deck", "third"],
                time=pd.Timestamp("2026-01-01T02:00Z"),
                lineage="A",
                model_depth_m=[0.05, 0.04, 0.05],
                forecast_minutes=0,
                complete=True,
                m0=[1, 2, 3],
                target="temperature_l2",
                units="degC",
            )
        ),
        2027,
        2026,
    )
    o = f[["site", "time", "lineage", "target", "units"]].assign(
        quality_ok=True,
        mapping_ok=True,
        distance_m=0,
        elevation_difference_m=0,
        observation_minutes=0,
        sensor_depth_m=[0.06, 0.03, 0.055],
        observed=1,
        treatment=["untreated", "untreated", "unknown"],
    )
    result = report.report(f, o.iloc[::-1], tmp_path, "Synthetic", 1)
    assert {
        (s["model_depth_m"], s["treatment"]): s["bias"] for s in result["scores"]
    } == {
        (0.05, "untreated"): 0,
        (0.04, "untreated"): 1,
        (0.05, "unknown"): 2,
    }
    assert report.report(f, o.iloc[:0], tmp_path, "Synthetic", 1)["scores"] == []
