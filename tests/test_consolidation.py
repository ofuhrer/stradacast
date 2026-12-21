from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest
import xarray as xr
from test_physics import setup, solve
from test_workflow import case

from stradacast import Balanced, Forecast, RoadDriver, evaluation
from stradacast.config import Action, Config, Physics
from stradacast.ensemble import DESIGN, _balance, _column, _signal
from stradacast.physics import OUTPUT, STATE


def test_design():
    assert len(DESIGN) == 16
    for stir in [0, 3]:
        signal = _signal(stir, 4, 0, 3000, 0)
        np.testing.assert_array_equal(
            _signal(stir, 2, 1439, 1500, 1), signal[1:3, :, 1439:2939]
        )
        expected = np.random.default_rng([20261220, stir]).random((4, 1440))[:, 1:]
        np.testing.assert_array_equal(
            signal[:, 0, :1439],
            np.where(expected < (1 - np.exp(-1 / 6)) / 2, -1, 1).cumprod(1),
        )
    d, b, c, limit = np.array(
        [[0, 200.0, 400], [0, 100.0, 30], [0.9, 0.4, 0.2], [0, 500.0, 400]]
    )
    pair = np.array([_balance(d, b, c, limit, sign) for sign in [-1, 1]])
    np.testing.assert_allclose(pair.mean(0), [d, b, c, np.zeros_like(d)])
    assert (pair[:, :3] >= 0).all() and (pair[:, 2] <= 1).all()
    with pytest.raises(ValueError):
        _balance(d, b, c + np.nan, limit, 1)


@pytest.mark.parametrize("air", [-8.0, 3.0])
def test_winter(air):
    f, p = setup(
        air, hours=5, solid=1.2, rain=0.2, diffuse=80.0, specific_humidity=0.0005
    )
    cfg = Physics(engine="column-3")
    ds, end = solve(f, p, cfg, scenario="representative", cadence=10)
    assert set(OUTPUT) <= set(ds)
    assert ds.energy_error.max() < 1e-5 and ds.water_error.max() < 1e-10
    assert ds.solid_export.sum() > 0
    if air > 0:
        assert ds.contact_melt.sum() > 0
    else:
        assert ds.snow_sublimation.sum() > 0
    np.testing.assert_allclose(
        ds.vapour_transfer,
        ds.condensation
        + ds.frost_deposition
        - ds.evaporation
        - ds.snow_sublimation
        - ds.ice_sublimation
        - ds.frost_sublimation,
        atol=1e-12,
    )
    np.testing.assert_allclose(
        ds.traffic_heat, ds.traffic_bare + ds.traffic_ice + ds.traffic_snow, atol=1e-12
    )
    from datetime import datetime

    maintenance = Physics(
        actions=(
            Action(
                time=datetime.fromisoformat(f.attrs["cycle"]),
                salt_g_m2=10,
                plough_fraction=0.4,
            ),
        )
    )
    treated, _ = solve(f, p, maintenance, scenario="winter_maintenance", state=end)
    assert treated.salt_added.sum() > 0
    assert treated.salt_error.max() < 1e-12
    assert treated.water_error.max() < 1e-10
    assert treated.energy_error.max() < 1e-5
    with pytest.raises(ValueError, match="untreated"):
        Config.model_validate({"execution": {"scenarios": ["winter_maintenance"]}})


def test_balanced(tmp_path, request_ch1):
    r = replace(request_ch1, control=False)
    file, _ = case(tmp_path, r)
    file.write_text(
        file.read_text().replace('structure="tunnel"', 'structure="bridge"')
    )
    fc = Forecast.from_config(file, physics=dict(engine="column-3"))
    fc.prepare()
    result = fc.run(r.model, r.cycle)
    assert result.verify()["restart_contract"]["engine"] == "column-3"
    ((offset, p, x, cells),) = fc.forcing_blocks(r.model, r.cycle)
    assert offset == 0
    d = Balanced(epoch=r.cycle)
    ctrl = x.isel(member=[0])
    assert ctrl.CLCT.attrs["units"] == "%"
    with pytest.raises(ValueError, match="CLCT units"):
        d.history(ctrl.assign(CLCT=ctrl.CLCT.assign_attrs(units="unknown")), p, cells)
    history = d.history(ctrl, p, cells)
    transposed = ctrl.transpose("hour", "member", "cell")
    xr.testing.assert_identical(history, d.history(transposed, p, cells))
    for invalid in (
        ctrl.drop_indexes("member"),
        ctrl.assign_coords(member=[np.nan]),
        ctrl.isel(member=[0, 0]),
    ):
        with pytest.raises(ValueError, match="member labels"):
            d.forecast(invalid, p, cells)
    with pytest.raises(ValueError, match="T_2M"):
        d.history(ctrl.assign(T_2M=ctrl.T_2M.isel(member=0, drop=True)), p, cells)
    fractional = ctrl.assign(CLCT=(ctrl.CLCT / 100).assign_attrs(units="1"))
    xr.testing.assert_identical(history, d.history(fractional, p, cells))
    # Exercise the conversion when the solar envelope is positive.
    midday = dict(cycle=r.cycle.replace(hour=12).isoformat())
    subset = Balanced(r.cycle, draws=("LLLL0", "HHHH3"))
    daylight = subset.forecast(ctrl.assign_attrs(**midday), p, cells)
    xr.testing.assert_identical(
        daylight, subset.forecast(fractional.assign_attrs(**midday), p, cells)
    )
    invalid = ctrl.assign(CLCT=(ctrl.CLCT * 2).assign_attrs(units="%"))
    with pytest.raises(ValueError, match="Cloud cover"):
        subset.forecast(invalid, p, cells)
    state = d.advance(ctrl, p, cells)
    hour = timedelta(hours=1)
    with pytest.raises(ValueError, match="deterministic"):
        d.advance(x, p, cells)
    standard = RoadDriver(scenario="natural")
    single = standard.advance(ctrl, p, cells)
    with pytest.raises(ValueError, match="checkpoint"):
        RoadDriver().forecast(
            x.assign_attrs(cycle=(r.cycle + 2 * hour).isoformat()), p, cells, single
        )
    with pytest.raises(ValueError, match="epoch"):
        Balanced(r.cycle + hour).forecast(x, p, cells)
    half = d.advance(ctrl.isel(hour=slice(0, 2)), p, cells)
    last = (
        ctrl.isel(hour=slice(1, 3))
        .assign_coords(hour=[0, 1])
        .assign_attrs(cycle=(r.cycle + hour).isoformat())
    )
    xr.testing.assert_identical(state, d.advance(last, p, cells, half))
    xr.testing.assert_identical(state, d.checkpoint(history, r.cycle + 2 * hour))
    assert state.shape == (2, 16, len(STATE))
    path = tmp_path / "road-state.nc"
    state.to_netcdf(path, engine="scipy")
    restored = xr.load_dataarray(path, engine="scipy")
    xr.testing.assert_identical(state, restored)
    next_weather = x.assign_attrs(cycle=(r.cycle + 2 * hour).isoformat())
    y = d.forecast(next_weather, p, cells, restored, minutes=15)
    # Forecast and no-forecast paths must reach the same next history state.
    continued = next_weather.isel(member=[0])
    xr.testing.assert_identical(
        d.advance(continued, p, cells, state), d.advance(continued, p, cells, restored)
    )
    assert y.pavement_temperature.dims == ("sample", "physical", "member", "time")
    assert y.state.min() >= 1 and y.state.max() <= 9
    assert y.pavement_temperature.shape == (2, 16, 11, 8)
    assert np.isfinite(y.pavement_temperature).all()
    for first, q, native, ix in fc.forcing_blocks(r.model, r.cycle, block_points=1):
        part = Balanced(r.cycle, first_row=first, draws=("HHHH3",))
        z = part.forecast(native, q, ix)
        np.testing.assert_array_equal(
            z.snow, d.forecast(x, p, cells).snow.values[first : first + 1, -1:]
        )
    with pytest.raises(ValueError, match="checkpoint"):
        d.forecast(x, p, cells, state)
    with pytest.raises(ValueError, match="checkpoint"):
        d.forecast(next_weather, p.iloc[::-1], cells, state)
    state.values[0, 0, 0] += 1
    with pytest.raises(ValueError, match="checkpoint"):
        d.forecast(next_weather, p, cells, state)
    with pytest.raises(ValueError, match="distinct"):
        Balanced(r.cycle, draws=("LLLL0", "LLLL0"))
    with pytest.raises(ValueError, match="contiguous"):
        d.advance(ctrl.assign_coords(hour=[0, 1, 3]), p, cells)
    with pytest.raises(ValueError, match="supported"):
        d.forecast(x, p.assign(supported=False), cells)


def test_paired_scores():
    x = np.array([[-1, 1], [0, 0], [2, 2], [-3, -3]])
    y = np.array([0, 0, 0, -1])
    s = evaluation.losses(x, y, batch=1)
    np.testing.assert_allclose(s.crps, [0.5, 0, 2, 2])
    np.testing.assert_allclose(s.brier, [0.25, 0, 0, 0])
    assert evaluation.aggregate(s)["mae"] == 1
    np.testing.assert_allclose(evaluation.ranks(s, 2), [4 / 3, 4 / 3, 4 / 3])
    delta = s[list(evaluation.PRIMARY)].values
    sites = ["a", "b"] * 2
    times = [1, 1, 2, 2]
    c = evaluation.contrast(delta, sites, times)
    assert c["draws"] == 2000 and c["interval"].shape == (3, 2)
    assert evaluation.contrast(delta, sites, [1] * 4)["interval"] is None
    effects = evaluation.axis_effects(x, y, dict(physical=2, member=1))
    assert effects["main_variance"]["physical"] == effects["total_variance"]
    with pytest.raises(ValueError):
        evaluation.axis_effects(x, y, dict(member=3))
    with pytest.raises(ValueError):
        evaluation.losses(x * np.nan, y)
    with pytest.raises(ValueError):
        evaluation.contrast(delta, sites, [1, None, 2, 2])


def test_reference_winter_transition():
    """Synthetic five-hour trace from the pre-port solver, low physical draw."""
    f, points = setup(
        2.0, hours=5, solid=1.2, rain=0.2, diffuse=80.0, specific_humidity=0.0005
    )
    f.air_temperature.values[:, :, 2:4] = -6
    f.longwave.values[:, :, 2:4] = 190
    f.diffuse.values[:, :, 4:] = 420
    f["wind_speed"] = f.wind_speed * 0.6
    ds, _ = _column(-1, -1).simulate(f, points, "representative", None, 60, 1)
    expected = {
        "pavement_temperature": [0, 0, -0.7188304137, 0, 0],
        "water": [0.3585420663, 0.0664795004, 0, 0.3549339018, 0.3567378573],
        "ice": [0.0000006175, 0.4432096818, 0.7194240104, 0.6627468598, 0.5230728332],
        "snow": [0.0266344561, 1.1904821266, 2.3557465866, 3.1391571934, 3.4549299943],
        "contact_melt": [0.9605584065, 0, 0, 0, 0],
        "snow_sublimation": [
            0.00397021,
            0.0287366345,
            0.0163064223,
            0.0696121444,
            0.0355751727,
        ],
        "solid_export": [
            0.0000319304,
            0.0032925689,
            0.0081825282,
            0.0128350015,
            0.0149361926,
        ],
    }
    for name, values in expected.items():
        np.testing.assert_allclose(ds[name].values[0, 0], values, rtol=0, atol=1e-8)


def test_distribution_and_paired_uncertainty():
    x = np.array([[-1.0, 1.0], [-2.0, -1.0], [0.0, 1.0], [1.0, 2.0]])
    y = np.array([0.0, -1, 0, 2])
    dist = evaluation.distribution(x, y)
    assert dist["events"] == 1
    assert sum(v["cases"] for v in dist["reliability"]) == 4
    assert dist["reliability"][-1]["observed"] == 1
    assert dist["reliability"][5]["observed"] == 0
    assert dist["pinball"]["0.5"] == np.abs(y - np.median(x, axis=1)).mean() / 2
    paired = evaluation.paired(
        x.reshape(4, 2, 1),
        y[:, None],
        y,
        np.array([0, 1, 0, 1]),
        np.array([1, 1, 2, 2]),
    )
    assert paired["members"] == 2 and paired["reference_members"] == 1
    np.testing.assert_allclose(
        paired["mean"], [dist["scores"][k] for k in evaluation.PRIMARY]
    )
    assert paired["draws"] == 2000
    with pytest.raises(ValueError):
        evaluation.paired(x[:, 0], x, y, np.arange(4), np.arange(4))
