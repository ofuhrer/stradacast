"""The default installed forecast must match the explicit scientific driver."""

from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest
import xarray as xr
from test_workflow import case

from examples.synthetic import fixture_messages
from stradacast import AnalysisState, Balanced, BalancedV2, Forecast, StorageError
from stradacast.config import Config, Physics
from stradacast.ensemble import DESIGN
from stradacast.grib import GRID
from stradacast.physics import STATE


def default_plan(tmp_path, request):
    file, raw = case(tmp_path, request)
    file.write_text(
        file.read_text().replace('ensemble="single"\nscenarios=["natural"]', "")
    )
    return file, raw


def test_selection():
    assert Config().execution.ensemble == "balanced-v2"
    assert Config().execution.scenarios == ("representative",)
    with pytest.raises(ValueError):
        Physics.model_validate({"engine": "column-2"})
    with pytest.raises(ValueError, match="fixed physics"):
        Config(physics=Physics(material="heavy_asphalt"))
    with pytest.raises(ValueError, match="epoch"):
        Config.model_validate(
            {"execution": {"ensemble": "single", "epoch": "2025-01-01T00:00Z"}}
        )
    with pytest.raises(ValueError, match="epoch"):
        Config.model_validate({"execution": {"epoch": "2025-01-01T00:30Z"}})


@pytest.mark.parametrize("system", ["ch1", "ch2"])
def test_default_ensemble(tmp_path, request_ch1, system):
    req = replace(
        request_ch1,
        model=system,
        control=False,
        hours=1,
        cycle=request_ch1.cycle.replace(hour=12),
    )
    file, _ = default_plan(tmp_path, req)
    options = dict(
        products="both",
        members=[2, 0],
        variables=["pavement_temperature", "state", "rain"],
        reductions=[
            dict(
                name="wet_freeze",
                all_of=[
                    dict(variable="pavement_temperature", operator="lt", threshold=0),
                    dict(variable="rain", operator="ge", threshold=0),
                ],
            )
        ],
    )
    fc = Forecast.from_config(file, output=options)
    fc.prepare()
    result = fc.run(system, req.cycle)
    meta = result.verify()
    n = 16 * len(req.members)
    assert meta["road_trajectories"] == n
    assert meta["restart_contract"]["engine"] == BalancedV2.design
    assert meta["physical_draws"] == list(DESIGN)
    assert np.load(result.path / "state.npy").shape == (2, 1, n, len(STATE))
    ((first, points, native, cells),) = fc.forcing_blocks(system, req.cycle)
    expected = BalancedV2(req.cycle.replace(hour=0), first_row=first).forecast(
        native, points.iloc[:1], cells[:1], minutes=10
    )
    axes = ("physical", "member")
    with (
        result.open("representative/members") as road,
        result.open("representative/summaries") as summary,
        result.open("representative/events") as events,
    ):
        assert road.pavement_temperature.dims == ("sample", *axes, "time")
        assert list(road.physical.values) == list(DESIGN)
        assert list(road.member.values) == [2, 0]
        for name in ["pavement_temperature", "state"]:
            np.testing.assert_array_equal(
                road[name].values[:1],
                expected[name].sel(member=[2, 0]).values.astype(road[name].dtype),
            )
        assert np.isnan(road.pavement_temperature.values[1]).all()
        assert (road.state.values[1] == 0).all()
        np.testing.assert_allclose(
            summary.pavement_temperature_mean.values[:1],
            expected.pavement_temperature.mean(axes),
            atol=1e-6,
        )
        for count in [summary.state_count, events.wet_freeze_count]:
            assert (count.values[0] == n).all() and (count.values[1] == 0).all()
        np.testing.assert_allclose(
            events.wet_freeze.values[:1], (expected.pavement_temperature < 0).mean(axes)
        )
    with result.open("weather/summaries") as weather:
        assert (weather.rain_count.values[0] == len(req.members)).all()


@pytest.mark.parametrize("adaptive", [False, True])
def test_resume_across_year(tmp_path, request_ch1, adaptive):
    req = replace(
        request_ch1, hours=1, cycle=request_ch1.cycle.replace(month=12, day=31, hour=23)
    )
    file, raw = default_plan(tmp_path, req)
    first = Forecast.from_config(file, execution={"adaptive_snow": adaptive})
    first.prepare()
    initial = first.run(req.model, req.cycle)
    later = replace(req, cycle=req.cycle + timedelta(hours=1))
    with raw.open("ab") as f:
        for (name, _, _), data in fixture_messages(later):
            if name not in GRID:
                f.write(data)
    restart = dict(
        initialization="restart", restart=initial.path, adaptive_snow=adaptive
    )
    with pytest.raises(StorageError, match="restart"):
        Forecast.from_config(
            file, execution={**restart, "adaptive_snow": not adaptive}
        ).validate(later.model, later.cycle)
    with pytest.raises(StorageError, match="restart"):
        Forecast.from_config(
            file, execution=dict(**restart, epoch=later.cycle)
        ).validate(later.model, later.cycle)
    with pytest.raises(StorageError, match="restart"):
        Forecast.from_config(
            file, execution=dict(**restart, ensemble="balanced")
        ).validate(later.model, later.cycle)
    resumed = Forecast.from_config(
        file, execution=restart, output=dict(products="both", block_points=2)
    ).run(later.model, later.cycle)
    replay = Forecast.from_config(
        file,
        execution=dict(
            initialization="spinup", history=[req.cycle], adaptive_snow=adaptive
        ),
    ).run(later.model, later.cycle)
    assert resumed.metadata["restart_contract"] == initial.metadata["restart_contract"]
    np.testing.assert_array_equal(
        np.load(resumed.path / "state.npy"), np.load(replay.path / "state.npy")
    )
    with (
        resumed.open("representative/members") as a,
        replay.open("representative/members") as b,
    ):
        xr.testing.assert_identical(a.load(), b.load())


@pytest.mark.parametrize("system", ["ch1", "ch2"])
def test_analysis_fork(tmp_path, request_ch1, system):
    req = replace(request_ch1, model=system, control=False, hours=2)
    file, _ = default_plan(tmp_path, req)
    fc = Forecast.from_config(file)
    fc.prepare()
    ((_, points, native, cells),) = fc.forcing_blocks(system, req.cycle)
    supported = points.iloc[:1]
    epoch = req.cycle - timedelta(hours=2)
    d = BalancedV2(epoch)
    analysis = native.isel(member=[0]).assign_attrs(
        cycle=epoch.isoformat(), model="external"
    )
    state = d.advance(analysis, supported, cells[:1])
    target = tmp_path / "analysis"
    with pytest.raises(ValueError, match="Missing"):
        AnalysisState.write(target, d, points, req.cycle, [])
    assert not target.exists()
    saved = AnalysisState.write(target, d, points, req.cycle, [(0, state)])
    with pytest.raises(FileExistsError):
        AnalysisState.write(target, d, points, req.cycle, [(0, state)])
    with pytest.raises(StorageError):
        list(saved.blocks(points.iloc[::-1], req.cycle))
    with pytest.raises(StorageError):
        list(saved.blocks(points, epoch))
    ((other, loaded),) = saved.blocks(points, req.cycle)
    assert other == d
    xr.testing.assert_equal(loaded, state)
    expected = d.forecast(native, supported, cells[:1], state, minutes=10)
    api = Forecast.from_config(
        file,
        execution=dict(initialization="analysis", analysis="analysis"),
        output=dict(block_points=2),
    )
    with pytest.raises(StorageError, match="analysis checkpoint"):
        Forecast.from_config(
            file,
            execution=dict(
                initialization="analysis", analysis=target, ensemble="balanced"
            ),
        ).validate(system, req.cycle)
    with pytest.raises(ValueError, match="checkpoint"):
        Balanced(epoch).forecast(native, supported, cells[:1], state)
    res = api.run(system, req.cycle)
    with res.open("representative/members") as x:
        np.testing.assert_array_equal(
            x.surface_temperature.values[:1],
            expected.surface_temperature.values.astype("f4"),
        )
        assert np.isnan(x.surface_temperature.values[1]).all()
    (target / "state.npy").write_bytes(b"damaged")
    with pytest.raises(StorageError, match="analysis checkpoint"):
        api.validate(system, req.cycle)


def test_repartition_deterministic_history(tmp_path, request_ch1):
    file, _ = default_plan(tmp_path, request_ch1)
    file.write_text(
        file.read_text().replace('structure="tunnel"', 'structure="bridge"')
    )
    fc = Forecast.from_config(file)
    fc.prepare()
    ((_, p, n, c),) = fc.forcing_blocks("ch1", request_ch1.cycle)
    d = BalancedV2(request_ch1.cycle)
    end = d.advance(n, p, c)
    t = request_ch1.cycle + timedelta(hours=2)
    saved = AnalysisState.write(tmp_path / "a", d, p, t, [(0, end)])
    chunks = [(driver.first_row, x) for driver, x in saved.blocks(p, t, block_points=1)]
    again = AnalysisState.write(tmp_path / "b", d, p, t, chunks)
    ((_, state),) = again.blocks(p, t)
    xr.testing.assert_identical(state, end)
    assert (saved.path / "SHA256").read_bytes() == (again.path / "SHA256").read_bytes()


@pytest.mark.parametrize(
    "profile", ["compact", "probabilistic", "members", "research", "diagnostic"]
)
def test_viewport_and_size(tmp_path, request_ch1, profile):
    file, _ = default_plan(tmp_path, request_ch1)
    file.write_text(file.read_text().split("[output]")[0])
    fc = Forecast.from_config(file, output=dict(profile=profile))
    fc.prepare()
    args = (request_ch1.model, request_ch1.cycle)
    estimate = fc.validate(*args)["disk"]["estimated_uncompressed_product_bytes"]
    res = fc.run(*args)
    total = 0
    for name in res.metadata["groups"]:
        if name.startswith("quality"):
            continue
        with res.open(name) as ds:
            total += sum(a.nbytes for a in ds.data_vars.values())
    assert total == estimate
    if profile in ("compact", "probabilistic"):
        assert not (res.path / "state.npy").exists()
        events = res.window(
            "representative/events",
            ["subzero", "wet_subzero", "subzero_count"],
            samples=[1, 0],
            times=slice(0, 1),
        )
        assert events.sizes["time"] == 1
        assert events.subzero_count.values[:, 0].tolist() == [0, 16]
        assert events.wet_subzero.values[1, 0] <= events.subzero.values[1, 0]
        with pytest.raises(ValueError):
            res.window("representative/events", [], samples=[0])
    else:
        road = res.window(
            "representative/members", ["pavement_temperature"], samples=[0]
        )
        assert road.sizes["physical"] == 16
        if profile in ("diagnostic", "research"):
            assert "native_air_temperature" in res.window(
                "weather/members", ["native_air_temperature"], samples=[0]
            )


@pytest.mark.parametrize(
    "system,control,adaptive",
    [
        ("ch1", True, True),
        ("ch1", False, True),
        ("ch2", False, True),
        ("ch1", False, False),
    ],
)
def test_joint_replay(tmp_path, request_ch1, system, control, adaptive):
    from types import SimpleNamespace

    import pandas as pd

    from verification.replay import extract, replay
    from verification.report import _reference_columns

    req = replace(request_ch1, model=system, control=control, hours=1)
    file, _ = default_plan(tmp_path, req)
    file.write_text(file.read_text().split("[output]")[0])
    fc = Forecast.from_config(
        file,
        execution=dict(adaptive_snow=adaptive),
        output=dict(profile="research", products="members"),
    )
    network = fc.prepare()
    run = fc.run(system, req.cycle)
    register = tmp_path / "register.parquet"
    pd.DataFrame(
        [
            dict(
                site="site",
                lineage="A",
                network_version=network.name,
                sample_id="test1",
                reviewed=True,
            )
        ]
    ).to_parquet(register)
    replay([run.path], network, register, tmp_path / "export", None, 1, conditions=True)
    invalid = dict(run.metadata)
    invalid["config"] = {"execution": dict(run.metadata["config"]["execution"])}
    invalid["config"]["execution"]["adaptive_snow"] = not adaptive
    with pytest.raises(ValueError, match="physical ensemble design"):
        extract(
            SimpleNamespace(metadata=invalid),
            network,
            pd.read_parquet(register),
            "representative",
            1,
        )
    f = pd.read_parquet(tmp_path / "export" / "forecast.parquet")
    n = len(req.members)
    cols = [f"m{i}" for i in range(n * 16)]
    assert len(f) == 1 and f.physical_count.iloc[0] == 16
    assert len(_reference_columns(f, cols)) == n
    with run.open("representative/members") as ds:
        np.testing.assert_array_equal(
            f[cols].values[0], ds.pavement_temperature.values[0].ravel()
        )
    with pytest.raises(ValueError, match="axes"):
        _reference_columns(f, cols[:-1])
    with pytest.raises(ValueError, match="baseline"):
        _reference_columns(f.drop(columns="baseline_m0"), cols)


def test_material_draws_and_exported_water(tmp_path, request_ch1):
    from collections import Counter

    from stradacast.products import classify

    file, _ = default_plan(tmp_path, request_ch1)
    file.write_text(
        file.read_text().replace('structure="tunnel"', 'structure="bridge"')
    )
    fc = Forecast.from_config(file)
    fc.prepare()
    ((_, p, n, c),) = fc.forcing_blocks("ch1", request_ch1.cycle)
    driver = BalancedV2(request_ch1.cycle)
    models = [driver._model(draw).cfg for draw in DESIGN.values()]
    assert Counter(m.asphalt.retention_mm for m in models) == {
        0.08: 4,
        0.15: 4,
        0.18: 4,
        0.30: 4,
    }
    assert Counter(round(sum(m.deck.thickness_m), 2) for m in models) == {
        0.32: 8,
        0.52: 8,
    }
    for m in models:
        assert m.deck.conductivity[:2] == m.asphalt.conductivity[:2]
        assert m.deck.heat_capacity[:2] == m.asphalt.heat_capacity[:2]
        assert m.deck.retention_mm == m.asphalt.retention_mm
    road, _ = driver._batch(n, p, c, None, 60, frozenset({"water"}))
    # Flood the exported film so each draw must use its own capacity.
    road.water.values[:] = 0.5
    result = classify(
        road,
        p.supported.to_numpy(),
        frozenset({"retained_water", "free_water"}),
        _owned_native=True,
    )
    cap = np.repeat([m.asphalt.retention_mm for m in models], len(n.member))
    np.testing.assert_array_equal(
        result.retained_water.values,
        np.broadcast_to(cap[None, :, None], road.water.shape),
    )
    np.testing.assert_allclose(result.retained_water + result.free_water, 0.5)


def test_explicit_legacy_forecast(tmp_path, request_ch1):
    file, _ = default_plan(tmp_path, request_ch1)
    source = Forecast.from_config(file, execution={"ensemble": "balanced"})
    source.prepare()
    t = request_ch1.cycle
    result = source.run("ch1", t)
    assert result.verify()["restart_contract"]["engine"] == Balanced.design
    ((_, p, n, c),) = source.forcing_blocks("ch1", t)
    expected = Balanced(t.replace(month=1, day=1, hour=0)).forecast(
        n, p.iloc[:1], c[:1], minutes=10
    )
    with result.open("representative/members") as road:
        np.testing.assert_array_equal(
            road.surface_temperature.values[:1],
            expected.surface_temperature.values.astype("f4"),
        )
