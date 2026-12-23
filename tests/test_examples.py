import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from stradacast import Forecast
from stradacast.config import Config

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
START = datetime(2026, 1, 1, tzinfo=UTC)


def test_plans():
    for path in EXAMPLES.glob("*.toml"):
        config = Config.load(path)
        for model, maximum, count in (("ch1", 33, 11), ("ch2", 120, 21)):
            request = config.plan(model, START)
            if path.name == "national.toml":
                assert request.hours == maximum
                assert len(request.members) == count
                assert config.output.products == "members"
                assert config.execution.scenarios == ("representative",)


def test_experiment(tmp_path):
    import shutil

    for name in ("point.toml", "offline.toml", "experiment.toml", "synthetic.py"):
        shutil.copy(EXAMPLES / name, tmp_path)
    subprocess.run(
        [sys.executable, str(tmp_path / "synthetic.py")], check=True, cwd=tmp_path
    )
    fc = Forecast.from_config(tmp_path / "experiment.toml")
    fc.prepare()
    result = fc.run("ch1", START)
    for scenario, expected in (
        ("natural", 0),
        ("representative", 0),
        ("preventive_salting", 10),
        ("winter_maintenance", 10),
    ):
        with result.open(scenario + "/members") as data:
            assert (data.salt_added.sum("time").values == expected).all()


def test_replay(tmp_path):
    import pandas as pd
    import pytest

    from examples.synthetic import fixture_messages
    from stradacast.storage import StorageError
    from verification.replay import replay
    from verification.report import report
    from verification.sensitivity import experiment

    fc = Forecast.from_config(
        EXAMPLES / "offline.toml",
        execution=dict(ensemble="single", scenarios=["natural"]),
        physics=dict(cold_profile="ground"),
        cache=tmp_path / "cache",
        geography={"network": tmp_path / "roads"},
        weather={"path": tmp_path / "raw"},
        output={"path": tmp_path / "runs", "products": "members", "diagnostics": True},
    )
    req = fc.config.plan("ch1", START)
    fc.config.weather.path.mkdir()
    (fc.config.weather.path / "fixture.grib").write_bytes(
        b"".join(m for _, m in fixture_messages(req))
    )
    network = fc.prepare()
    run = fc.run("ch1", START)
    assert run.metadata["source"] == "Synthetic GRIB / User points"
    contrasts = experiment(fc.config, run)
    assert contrasts["reference"]["sample_times"] == 8
    assert (
        contrasts["comparisons"]["without_direct_shadows"]["max_absolute_delta_K"]
        == 0.0
    )
    assert (
        contrasts["comparisons"]["air_temperature_start"]["mean_absolute_delta_K"] > 0
    )
    with pytest.raises(ValueError, match="physics"):
        experiment(
            Config.load(
                EXAMPLES / "offline.toml",
                cache=fc.config.cache,
                geography={"network": fc.config.geography.network},
                weather={"path": fc.config.weather.path},
                execution=dict(ensemble="single", scenarios=["natural"]),
                physics={"step_seconds": 30, "cold_profile": "ground"},
            ),
            run,
        )
    register = tmp_path / "register.parquet"
    site = pd.DataFrame(
        dict(
            site=["s1"],
            lineage=["A"],
            network_version=[network.name],
            sample_id=["valley"],
            reviewed=[True],
        )
    )
    site.to_parquet(register)
    replay([run.path], network, register, tmp_path / "export", "natural", 1)
    values = pd.read_parquet(tmp_path / "export" / "forecast.parquet")
    assert len(values) == 1 and values.iloc[0].time == pd.Timestamp("2026-01-01T01:00Z")
    assert values.complete.all()
    assert run.metadata["versions"]["parameters"] == 3
    with pytest.raises(ValueError, match="member columns"):
        report(values, pd.DataFrame(), tmp_path / "wrong-members", "synthetic", 1)
    assert values.iloc[0].run_id == run.metadata["id"]
    assert values.issue_time.isna().all()
    replay(
        [run.path],
        network,
        register,
        tmp_path / "conditions",
        "natural",
        1,
        conditions=True,
        through=2,
    )
    condition = pd.read_parquet(tmp_path / "conditions" / "forecast.parquet")
    assert condition.lead_hours.tolist() == [1, 2]
    assert condition.p_wet_subzero.tolist() == [1, 1]
    with run.open("natural/members") as road:
        for key, mask in [("wet", 2), ("ice", 16), ("snow", 32)]:
            field = road.conditions.isel(sample=0, time=[3, 7]).values
            assert (
                condition["p_" + key].tolist()
                == ((field & mask) != 0).mean(axis=0).tolist()
            )
    for baseline, expected in (
        ("native_air_temperature", 0.35),
        ("native_ground_temperature", -1.15),
        ("air_temperature", 0.35),
    ):
        replay(
            [run.path], network, register, tmp_path / baseline, "natural", 1, baseline
        )
        other = pd.read_parquet(tmp_path / baseline / "forecast.parquet")
        assert other.baseline.iloc[0] == pytest.approx(expected, abs=1e-4)
        pd.testing.assert_series_equal(other.m0, values.m0)
    obs = values[["site", "time"]].assign(
        observed=-1.0,
        quality_ok=True,
        mapping_ok=True,
        treatment="untreated",
        distance_m=0.0,
        elevation_difference_m=0.0,
        depth_difference_m=0.0,
        observation_minutes=0,
        lat=47.1,
        lon=9.45,
    )
    with pytest.raises(ValueError, match="reserved"):
        report(
            values.assign(reserved_site=True),
            obs,
            tmp_path / "invalid",
            "synthetic",
            11,
        )
    output = report(
        values.assign(reserved_site=False), obs, tmp_path / "report", "synthetic", 11
    )
    assert output["inclusion"] == {"included": 1}
    assert output["scores"]["untreated / all"]["paired_brier_delta"] is None
    plan = tmp_path / "paired.toml"
    plan.write_text(
        f'include=["{EXAMPLES / "offline.toml"}"]\ncache="cache"\n[weather]\npath="raw"\n[geography]\nnetwork="roads"\n[execution]\nensemble="single"\nscenarios=["natural"]\n[physics]\ncold_profile="ground"\n'
    )
    replay(
        [run.path],
        network,
        register,
        tmp_path / "slab",
        "natural",
        1,
        "slab_ensemble",
        through=2,
        config=plan,
    )
    slab = pd.read_parquet(tmp_path / "slab" / "forecast.parquet")
    assert slab.lead_hours.tolist() == [1, 2]
    assert slab.baseline_members.tolist() == [11, 11]
    assert slab.complete.all()
    assert slab.baseline.iloc[0] != slab.baseline.iloc[1]
    with pytest.raises(ValueError, match="binary"):
        replay(
            [run.path],
            network,
            register,
            tmp_path / "missing",
            "natural",
            1,
            "roadsurf_ensemble",
            config=plan,
        )
    for option in ("road_control", "native_air_temperature_ensemble"):
        replay([run.path], network, register, tmp_path / option, "natural", 1, option)
        data = pd.read_parquet(tmp_path / option / "forecast.parquet")
        summary = report(data, obs, tmp_path / option / "result", option, 11)
        if option == "road_control":
            assert data.baseline.iloc[0] == data.m0.iloc[0]
            assert summary["comparator_members"] == 1
        else:
            assert summary["comparator_members"] == 11
            with run.open("weather/members") as met:
                assert [
                    data[f"baseline_m{i}"].iloc[0] for i in range(11)
                ] == pytest.approx(
                    met.native_air_temperature.isel(sample=0, time=3).values
                )
    pd.concat([site, site]).to_parquet(register)
    with pytest.raises(ValueError, match="unique reviewed"):
        replay([run.path], network, register, tmp_path / "repeat", "natural", 1)
    with pytest.raises(StorageError):
        doc = run.path / "manifest.json"
        doc.write_text(doc.read_text().replace('"schema": 2', '"schema": 4'))
        run.open("weather/members")


def test_component_guide(tmp_path):
    """Execute the published code blocks outside the checkout with only local GRIBs."""
    import re
    import shutil

    examples = tmp_path / "examples"
    examples.mkdir()
    for name in ("point.toml", "offline.toml", "synthetic.py"):
        shutil.copy(EXAMPLES / name, examples)
    subprocess.run([sys.executable, "examples/synthetic.py"], check=True, cwd=tmp_path)
    guide = (EXAMPLES.parent / "docs/guide/components.md").read_text()
    blocks = re.findall(r"```python\n(.*?)```", guide, re.DOTALL)
    assert len(blocks) == 4
    # Both exposure examples require a road interval. Supply a 3D line and
    # synthetic raster profiles at the two data boundaries, without OGD.
    road_fixture = """
from unittest.mock import patch
from shapely.geometry import LineString
from stradacast.geography import sample
from stradacast.exposure import AZIMUTHS

x, y = sites.geometry.iloc[0].coords[0]
line = LineString([(x-50, y, 480), (x+50, y, 480)])
lines = gp.GeoDataFrame(
    dict(road_id=["segment"], category=["road"], structure=["open"]),
    geometry=[line], crs=2056,
)
sites = sample(lines).assign(
    supported=True, lat=47.1, lon=9.45, sky_view=1.0,
    **{f"horizon_{k:03}": 0.0 for k in AZIMUTHS},
)
def exposure_fixture(locations, cache, mode):
    angles = {f"horizon_{k:03}": np.linspace(0, 60, len(locations)) for k in AZIMUTHS}
    return locations.assign(**angles, terrain_incomplete=False, local_incomplete=False), {}
patch("stradacast.geography.select_roads", return_value=lines).start()
patch("stradacast.experimental.exposure", side_effect=exposure_fixture).start()
"""
    script = tmp_path / "guide.py"
    script.write_text(
        "\n".join(
            [
                *blocks[:2],
                road_fixture,
                blocks[2],
                "assert trial.pavement_temperature.shape == (1, 11, 2, 21)",
                "assert float(trial.exposure_variance.max()) > 0",
                blocks[3],
                "assert trial.pavement_temperature.shape == (1, 16, 11, 2)",
                "assert trial.attrs['model_version'].endswith('partial-shade-1')",
            ]
        )
    )
    subprocess.run([sys.executable, str(script)], check=True, cwd=tmp_path)


def test_dictionary_and_annotations():
    import ast
    import re

    from stradacast.products import ROAD_FIELDS, WEATHER_FIELDS

    root = EXAMPLES.parent
    dictionary = (root / "docs/guide/data.md").read_text().lower()
    names = set(re.findall(r"[a-z][a-z0-9_]*", dictionary))
    assert (WEATHER_FIELDS | ROAD_FIELDS) <= names
    for file in (root / "src/stradacast").glob("*.py"):
        tree = ast.parse(file.read_text())
        for item in tree.body:
            for f in item.body if isinstance(item, ast.ClassDef) else [item]:
                if (
                    not isinstance(f, ast.FunctionDef)
                    or f.name.startswith("_")
                    and f.name != "__init__"
                ):
                    continue
                args = f.args
                params = [
                    *args.posonlyargs,
                    *args.args,
                    *args.kwonlyargs,
                    args.vararg,
                    args.kwarg,
                ]
                assert all(
                    arg.annotation
                    for arg in params
                    if arg and arg.arg not in ("self", "cls")
                ), (file.name, f.name)
                if f.name != "__init__":
                    assert f.returns, (file.name, f.name)


def test_storage_profiles():
    from stradacast.config import ROAD_EXPORT, Output, Weather

    assert Weather().cache is False
    assert Output().export_variables == ROAD_EXPORT
    assert Output(diagnostics=True).export_variables is None
    assert Output(variables=("wind_speed",)).export_variables == ("wind_speed",)
    for filename in ("national.toml", "regional.toml"):
        assert Config.load(EXAMPLES / filename).output.export_variables is None


def test_national_benchmark_plans(tmp_path):
    from tools.benchmark_plan import plan

    for model, hours, seed_hours, members in (("ch1", 33, 3, 11), ("ch2", 120, 6, 21)):
        for mode in ("open", "surface"):
            configs = []
            for seed in (True, False):
                path = tmp_path / "plan.toml"
                path.write_text(plan(model, mode, START.date(), seed))
                cfg = Config.load(path)
                init = START.replace(hour=6 - seed_hours if seed else 6)
                request = cfg.plan(model, init)
                assert request.hours == (seed_hours if seed else hours)
                assert len(request.members) == members
                assert cfg.weather.path.name == f"{model}-{init:%Y%m%d%H}"
                assert cfg.geography.exposure == mode
                assert cfg.output.products == "members" and cfg.output.checkpoint
                assert len(cfg.execution.scenarios) == 4
                configs.append(cfg)
            first, second = configs
            assert first.output.export_variables == ("state",)
            assert second.output.export_variables is None
            assert second.execution.restart == first.output.path
            assert first.geography == second.geography
            assert first.physics == second.physics

            path.write_text(plan(model, mode, START.date(), False, parallel_128=True))
            trial = Config.load(path)
            assert trial.execution.threads == 128
            assert trial.execution.spatial_workers == (4 if model == "ch1" else 8)
            assert trial.output.compression == "zstd"
            assert trial.output.path != second.output.path
            # Keep the scientific workload, restart and chunk geometry fixed.
            settings = {
                "execution": {"threads", "spatial_workers"},
                "output": {"compression", "path"},
            }
            assert trial.model_dump(exclude=settings) == second.model_dump(
                exclude=settings
            )
            path.write_text(plan(model, mode, START.date(), False, overlap_256=True))
            overlap = Config.load(path)
            assert overlap.execution.threads == 256
            assert overlap.execution.spatial_workers == 8
            assert overlap.execution.overlap_writes
            assert overlap.output.compression == "zstd"
            assert overlap.output.path not in (trial.output.path, second.output.path)
            settings["execution"].add("overlap_writes")
            assert overlap.model_dump(exclude=settings) == second.model_dump(
                exclude=settings
            )


def test_skipped_delivery(tmp_path):
    from examples.continuous import demo

    assert demo(tmp_path) == [
        (START.replace(hour=h), model, n)
        for h in (1, 3)
        for model, n in (("ch1", 176), ("ch2", 336))
    ]
