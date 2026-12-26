"""Accuracy, replay boundaries and provenance of the forecast snow clock."""

import json
from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest
import xarray as xr
from test_balanced_workflow import default_plan

from stradacast import AnalysisState, Balanced, Forecast, StorageError, _core
from stradacast.config import Config
from stradacast.ensemble import ADAPTIVE_VERSION, VERSION
from stradacast.ogd import checksum
from tools.snow_study import check_split, difference, solve, synthetic


@pytest.mark.parametrize(
    "regime",
    ["cold", "accumulate", "thaw", "freeze", "contact", "dry", "treated", "sunbreak"],
)
def test_cold_step_accuracy_and_restarts(regime):
    case = synthetic(regime, 57424, n=12)
    base, _, _ = solve(case, _core)
    fast, end, _ = solve(case, _core, adaptive=True)
    check_split(case, _core, True, fast, end)
    if regime in ("treated", "dry"):
        np.testing.assert_array_equal(fast.view("u8"), base.view("u8"))
    if regime in ("cold", "accumulate"):
        assert not np.array_equal(fast[:, 0], base[:, 0])
    delta = difference(fast, base)
    assert delta["state"] < 0.005
    for key in ("pavement", "skin", "ice", "snow"):
        assert delta[key][1] <= (0.1 if key in ("pavement", "skin") else 0.05)
    for minutes in (15, 30, 60):
        actual, state, _ = solve(case, _core, adaptive=True, minutes=minutes, threads=1)
        np.testing.assert_array_equal(state.view("u8"), end.view("u8"))
        np.testing.assert_array_equal(
            actual[:, :11, 60 // minutes - 1 :: 60 // minutes].view("u8"),
            fast[:, :11, 5::6].view("u8"),
        )


def test_fine_step_and_salted_fallback():
    case = synthetic("cold", 125, n=5)
    case.initial[:, 8] = 0.005
    for dt in (60, 25):
        a, _, _ = solve(case, _core, dt=dt)
        b, _, _ = solve(case, _core, adaptive=True, dt=dt)
        np.testing.assert_array_equal(a.view("u8"), b.view("u8"))
        case.initial[:, 8] = 0.0


def test_adaptive_lineage(tmp_path, request_ch1, monkeypatch):
    assert Config().execution.adaptive_snow
    assert not Config.model_validate(
        {"execution": {"ensemble": "single"}}
    ).execution.adaptive_snow
    with pytest.raises(ValueError, match="Only Balanced"):
        Config.model_validate(
            {"execution": {"ensemble": "single", "adaptive_snow": True}}
        )
    with pytest.raises(ValueError, match="boolean"):
        Balanced(request_ch1.cycle, adaptive_snow=1)
    req = replace(request_ch1, hours=2)
    file, _ = default_plan(tmp_path, req)
    api = Forecast.from_config(file, execution={"adaptive_snow": True})
    api.prepare()
    ((_, points, native, cells),) = api.forcing_blocks(req.model, req.cycle)
    epoch = req.cycle - timedelta(hours=2)
    driver = Balanced(epoch)
    fixed = Balanced(epoch, adaptive_snow=False)
    assert driver.design == ADAPTIVE_VERSION
    assert fixed.design == VERSION
    calls = []
    original = _core.advance_fields

    def capture(*args):
        calls.append(args[-1])
        return original(*args)

    monkeypatch.setattr(_core, "advance_fields", capture)
    p = points.iloc[:1]
    analysis = native.isel(member=[0]).assign_attrs(
        cycle=epoch.isoformat(), model="external"
    )
    state = driver.advance(analysis, p, cells[:1])
    assert calls and not any(calls)
    xr.testing.assert_identical(state, fixed.advance(analysis, p, cells[:1]))
    assert not any(calls)
    calls.clear()
    fixed.forecast(native, p, cells[:1], state)
    assert calls and not any(calls)
    calls.clear()
    folder = tmp_path / "fast"
    saved = AnalysisState.write(folder, driver, points, req.cycle, [(0, state)])
    ((loaded, resumed),) = saved.blocks(points, req.cycle)
    assert loaded == driver
    np.testing.assert_array_equal(resumed, state)
    opts = dict(initialization="analysis", analysis=folder, ensemble="balanced")
    Forecast.from_config(file, execution=dict(**opts, adaptive_snow=False)).validate(
        req.model, req.cycle
    )
    result = Forecast.from_config(file, execution=opts).run(req.model, req.cycle)
    assert calls and all(calls)
    assert result.metadata["restart_contract"]["engine"] == ADAPTIVE_VERSION
    expected = driver.forecast(native, p, cells[:1], state, minutes=10)
    with result.open("representative/members") as output:
        np.testing.assert_array_equal(
            output.surface_temperature.values[:1],
            expected.surface_temperature.values.astype("f4"),
        )

    manifest = folder / "analysis.json"
    meta = json.loads(manifest.read_text())
    assert meta["design"] == VERSION
    meta["design"] = VERSION + "/adaptive-snow-1"
    manifest.write_text(json.dumps(meta))
    (folder / "SHA256").write_text(checksum(manifest))
    with pytest.raises(StorageError, match="analysis checkpoint"):
        list(saved.blocks(points, req.cycle))


def test_sudden_skin_change_holds_fine_steps_then_releases():
    # Inspect native minute endpoints irrespective of product cadence.
    case = synthetic("sunbreak", 42, n=12)
    fine, _, _ = solve(case, _core, minutes=1)
    fast, _, _ = solve(case, _core, minutes=1, adaptive=True)
    assert abs(fine[0, 10, 0] - case.initial[0, 10]) > 2
    np.testing.assert_array_equal(fast[0, :, 0].view("u8"), fine[0, :, 0].view("u8"))
    assert abs(fine[0, 10, 1] - fast[0, 10, 1]) > 1e-5


def test_inherited_ice_can_change_an_hourly_flag_without_any_snow_step():
    # With no snow or liquid, frost shielding the ice from sublimation and
    # subzero pavement, ice declines exponentially under the wheel wear law.
    # Choose two incoming stores 0.1% apart straddling an hourly crossing.
    case = synthetic("cold", 20261224, n=2, hours=6)
    case.initial[:] = 0
    case.initial[:, :4] = -9
    case.initial[:, 10] = -9
    case.initial[:, 6] = 0.08
    case.material[:] = case.material[1]
    case.material[:, -1] = 0.15
    case.met[:] = [-6, 0.0025, 95000, 1, 0, 0, 0, 0, 235, -7, 1]
    case.initial[:, 5] = np.array([1.0005, 0.9995]) * 0.01 * np.exp(0.319 * 0.15 * 5)
    control, _, _ = solve(case, _core, minutes=1)
    adaptive, _, _ = solve(case, _core, minutes=1, adaptive=True)
    np.testing.assert_array_equal(control.view("u8"), adaptive.view("u8"))
    assert (control[:, 6] > 0.01).all()
    assert (control[:, 0] < 0).all()
    np.testing.assert_allclose(
        control[:, 5, 299], [0.010005, 0.009995], atol=1e-14, rtol=0
    )
    np.testing.assert_array_equal(
        control[:, 5, [239, 299, 359]] >= 0.01,
        [[True, True, False], [True, False, False]],
    )
