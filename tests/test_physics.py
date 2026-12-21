from datetime import UTC, datetime

import geopandas as gp
import numpy as np
import pytest
import xarray as xr

from stradacast.config import Action, Material, Physics
from stradacast.downscaling import SIGMA, partition, sunshine, vapour_pressure
from stradacast.exposure import AZIMUTHS
from stradacast.physics import MET, ColumnModel, cold_start, parameters


def setup(t=0.0, hours=3, begin=0, **values):
    n = 2
    p = gp.GeoDataFrame(
        dict(
            sample_id=["a", "b"],
            category="road",
            structure=["open", "bridge"],
            lon=8.0,
            lat=47.0,
        )
    )
    e = vapour_pressure(np.array(t))
    start = datetime(2026, 1, 1, begin, tzinfo=UTC)
    f = xr.Dataset(
        coords={
            "sample": p.sample_id.to_numpy(),
            "member": [0, 1],
            "hour": np.arange(hours + 1),
        },
        attrs={"cycle": start.isoformat()},
    )
    default = dict(
        air_temperature=t,
        ground_temperature=t,
        specific_humidity=0.622 * e / (100000 - 0.378 * e),
        pressure=100000,
        wind_speed=2.0,
        wet_bulb=t,
        longwave=SIGMA * (t + 273.15) ** 4,
    )
    for k in (*MET, "ground_temperature", "reflected"):
        f[k] = (
            ("sample", "member", "hour"),
            np.full((n, 2, hours + 1), values.get(k, default.get(k, 0.0)), dtype=float),
        )
    f["beam_factor"] = (("sample", "slot"), np.ones((n, hours * 12)))
    return f, p


def solve(f, p, cfg=None, state=None, scenario="natural", cadence=60, threads=1):
    return ColumnModel(cfg or Physics()).simulate(
        f, p, scenario, state, cadence, threads
    )


@pytest.mark.parametrize("temp", [-5.0, 0.0, 20.0])
def test_uniform_equilibrium(temp):
    f, p = setup(temp)
    ds, state = solve(f, p)
    np.testing.assert_allclose(state, cold_start(f), atol=1e-10)
    assert ds.energy_error.max() < 1e-5


@pytest.mark.parametrize("ground,air", [(-9.0, 3.0), (28.0, 15.0), (0.0, 0.0)])
def test_damped_column(ground, air):
    f, p = setup(air, ground_temperature=ground)
    f.ground_temperature.values[:, 1, :] += 2
    cfg = Physics(cold_profile="damped", material="heavy_asphalt")
    model = ColumnModel(cfg)
    state = model.initial_state(f, p)
    reference = cold_start(f)
    np.testing.assert_array_equal(state[..., 0], reference[..., 0])
    np.testing.assert_array_equal(state[..., 4:], reference[..., 4:])
    for row, mat in enumerate([cfg.heavy_asphalt, cfg.deck]):
        for layer in range(1, 4):
            distance = 0.0
            for j in range(layer + 1):
                depth = np.sqrt(
                    mat.conductivity[j] * 86400 / (mat.heat_capacity[j] * np.pi)
                )
                distance += mat.thickness_m[j] / depth * (0.5 if j in (0, layer) else 1)
            expected = air + (reference[row, :, 0] - air) * np.exp(-distance)
            np.testing.assert_allclose(state[row, :, layer], expected)
    with pytest.raises(ValueError, match="order"):
        model.initial_state(f, p.iloc[::-1])
    ds, end = solve(f, p, cfg)
    assert float(abs(ds.energy_error).max()) < 1e-5
    original = cfg.model_copy(update={"cold_profile": "ground"})
    np.testing.assert_array_equal(end, solve(f, p, original, state=state)[1])
    np.testing.assert_array_equal(
        solve(f, p, original, state=reference)[1], solve(f, p, cfg, state=reference)[1]
    )


def test_freeze_melt():
    f, p = setup(-8.0, rain=0.1)
    s = cold_start(f)
    s[..., 4] = 0.2
    ds, s = solve(f, p, state=s)
    assert np.all(ds.ice.values > 0)
    assert (ds.process.values[..., 0] & 5 == 5).all()
    f, p = setup(10.0, hours=6, direct=650.0)
    ds, s = solve(f, p, state=s)
    assert np.max(s[..., 5]) == 0
    assert ds.melt_net.max() > 0


def test_dew_frost():
    for temp, kind in [(-6.0, "frost"), (8.0, "water")]:
        f, p = setup(temp, hours=1, specific_humidity=0.009)
        ds, _ = solve(f, p, cadence=10)
        assert ds[kind].max() > 0


def test_evaporation_on_dry_salted_road_and_first_wetting():
    f, p = setup(15.0, hours=2, specific_humidity=0.001)
    initial = cold_start(f)
    initial[..., 8] = 0.01
    f.rain.values[..., 2] = 0.8
    ds, _ = solve(f, p, state=initial, cadence=10)
    dry = ds.isel(time=slice(6))
    for name in ("latent_heat", "vapour_transfer", "water", "ice", "snow", "frost"):
        assert (dry[name] == 0).all()
    assert (dry.snow_density == 100).all()
    assert (dry.salt == 0.01).all()
    assert (ds.vapour_transfer.isel(time=6) < 0).all()
    # Even a trace left by an earlier cycle must participate in evaporation.
    initial[..., 4] = 1e-14
    trace, _ = solve(f, p, state=initial, cadence=10)
    # Partial liquid coverage limits the evaporating area as the trace dries.
    first = trace.isel(time=0)
    assert (first.vapour_transfer < 0).all() and (first.water > 0).all()
    np.testing.assert_allclose(first.water - first.vapour_transfer, 1e-14, atol=1e-26)


def test_snow_and_maintenance_restart():
    action = Action(
        time=datetime(2026, 1, 1, 1, tzinfo=UTC), salt_g_m2=15, plough_fraction=0.7
    )
    cfg = Physics(actions=(action,))
    f, p = setup(-4.0, hours=2, solid=2.0)
    full, x = solve(f, p, cfg, scenario="winter_maintenance", cadence=10, threads=2)
    assert full.salt_added.sum("time").mean() == pytest.approx(0.015)
    assert full.ploughed.max() > 1
    assert (full.snow > 0).all()
    assert full.salt_error.max() < 1.0e-12
    assert full.water_error.max() < 1.0e-10
    assert full.energy_error.max() < 1.0e-5
    _, y = solve(*setup(-4.0, hours=1, solid=2.0), cfg, scenario="winter_maintenance")
    _, z = solve(
        *setup(-4.0, hours=1, begin=1, solid=2.0),
        cfg,
        state=y,
        scenario="winter_maintenance",
    )
    np.testing.assert_array_equal(x, z)
    assert not np.shares_memory(y, z)
    assert solve(f, p, cfg, scenario="preventive_salting")[0].ploughed.max() == 0


def test_time_refinement_and_deck():
    f, p = setup(2.0, hours=6, longwave=215.0, specific_humidity=0.001)
    states = [solve(f, p, Physics(step_seconds=dt))[1] for dt in (60, 30, 15)]
    assert np.max(abs(states[0][..., 0] - states[-1][..., 0])) < 0.1
    assert np.max(abs(states[1] - states[-1])) < np.max(abs(states[0] - states[-1]))
    assert states[0][0, 0, 0] != states[0][1, 0, 0]
    with pytest.raises(ValueError, match="unstable"):
        parameters(Material(thickness_m=(0.0001, 0.01, 0.02, 0.03)), False, 60)


def test_phase_conservation():
    total = np.array([0.0, 1.0, 2.0, 3.0])
    rain, solid = partition(
        total, total * 0.4, total * 0.4, total * 0.2, np.array([-2.0, -2.0, 2.0, 2.0])
    )
    np.testing.assert_allclose(rain + solid, total)
    np.testing.assert_allclose(rain, [0, 0.4, 1.2, 1.8])


def test_solar():
    _, p = setup()
    for a in AZIMUTHS:
        p[f"horizon_{a:03}"] = [0.0, 90.0]
    flag, beam = sunshine(p, datetime(2026, 6, 21, tzinfo=UTC), 24)
    assert (flag[:, 0] == 0).all()
    assert flag[0, 144] == 2 and flag[1, 144] == 1
    assert (beam[1] == 0).all()
    assert beam[0, 144:156].mean() == pytest.approx(1.0)


@pytest.mark.parametrize("name", ["asphalt", "heavy_asphalt", "concrete", "deck"])
def test_sparse_material_override(tmp_path, name):
    from stradacast.config import Config

    (tmp_path / "base.toml").write_text(f"[physics.{name}]\nretention_mm = 0.6\n")
    cfg = tmp_path / "case.toml"
    cfg.write_text(f'include=["base.toml"]\n[physics.{name}]\nroughness_m=0.004\n')
    profile = Config.load(
        cfg,
        execution={"ensemble": "single"},
        physics={"material": name, name: {"emissivity": 0.94}},
    ).physics
    expected = getattr(Physics(), name).model_copy(
        update=dict(retention_mm=0.6, roughness_m=0.004, emissivity=0.94)
    )
    assert getattr(profile, name) == expected
    assert Physics.model_validate(profile.model_dump()) == profile
    with pytest.raises(ValueError):
        Physics.model_validate({name: dict(unknown=1)})
    f, p = setup(4.0, hours=4, direct=300.0)
    explicit = Physics.model_validate({"material": name, name: expected})
    for config in [profile, explicit]:
        ds, _ = solve(f, p, config)
        assert ds.retention_capacity[0].item() == 0.6
        assert ds.retention_capacity[1].item() == (0.6 if name == "deck" else 0.3)
    np.testing.assert_array_equal(solve(f, p, profile)[1], solve(f, p, explicit)[1])


def test_material_sensitivity_and_shading():
    f, p = setup(5.0, hours=6, direct=650.0)
    datasets = {
        name: solve(f, p, Physics.model_validate(dict(material=name)))[0]
        for name in ("asphalt", "heavy_asphalt", "concrete", "deck")
    }
    for ds in datasets.values():
        np.testing.assert_array_equal(
            ds.surface_temperature[1], datasets["deck"].surface_temperature[0]
        )
        assert float(ds.energy_error.max()) < 1.0e-5
    assert (
        datasets["asphalt"].surface_temperature[0, 0, -1]
        > datasets["concrete"].surface_temperature[0, 0, -1]
    )
    assert (
        datasets["asphalt"].surface_temperature[0, 0, 0]
        > datasets["heavy_asphalt"].surface_temperature[0, 0, 0]
    )
    f["beam_factor"][:] = 0
    shaded = solve(f, p)[0]
    np.testing.assert_allclose(shaded.surface_temperature, 5.0, atol=1.0e-10)
    assert (datasets["asphalt"].surface_temperature > shaded.surface_temperature).all()


def test_full_cold_and_warm_cycle():
    from examples.thermal_cycle import experiment

    rows = experiment()
    assert len(rows) == 10
    for row in rows:
        for key in ("first_ice_min", "snow_clearance_min"):
            assert abs(row["coarse"][key] - row["fine"][key]) <= 10
        for case in (row["coarse"], row["fine"]):
            salted = case["scenario"] in ("preventive_salting", "winter_maintenance")
            assert case["salt_added_g_m2"] == pytest.approx(12 if salted else 0)
            assert (case["ploughed_mm"] > 0) == (
                case["scenario"] == "winter_maintenance"
            )


def test_sharing_static_inputs_preserves_every_member_and_site():
    f, p = setup(t=2, direct=350)
    f["beam_factor"].values[0] = 0.0
    f["air_temperature"].values[:, 1] = -1.0
    together, final = solve(f, p, threads=2)
    for i in range(2):
        for j in range(2):
            one = dict(sample=[i], member=[j])
            solo, state = solve(f.isel(one), p.iloc[[i]])
            xr.testing.assert_identical(together.isel(one), solo)
            np.testing.assert_array_equal(final[i, j], state[0, 0])


def test_shared_weather_preserves_independent_scenarios():
    from stradacast.config import SCENARIOS
    from stradacast.physics import bind_scenarios

    f, p = setup(-2.0, hours=3, solid=0.4, rain=0.1)
    cfg = Physics(
        actions=(
            Action(
                time=datetime(2026, 1, 1, 1, tzinfo=UTC),
                salt_g_m2=12,
                plough_fraction=0.7,
            ),
        )
    )
    before = f.copy(deep=True)
    initial = cold_start(f)
    initial[..., 4] = 0.08
    old = initial.copy()
    run = bind_scenarios(ColumnModel(cfg), f, p, 10, 2)
    for scenario in (*reversed(SCENARIOS), "natural", "winter_maintenance"):
        ds, state = run(scenario, initial)
        direct, separate = solve(f, p, cfg, initial, scenario, cadence=10)
        xr.testing.assert_identical(ds, direct)
        np.testing.assert_array_equal(state, separate)
        assert not np.shares_memory(initial, state)
    xr.testing.assert_identical(f, before)
    np.testing.assert_array_equal(initial, old)


def test_model_subclass_keeps_its_simulation_hook():
    from stradacast.physics import bind_scenarios

    class Custom(ColumnModel):
        def simulate(self, forcing, points, scenario, initial, minutes, threads):
            result, state = super().simulate(
                forcing, points, scenario, initial, minutes, threads
            )
            result.attrs["custom"] = (scenario, minutes, threads)
            return result, state

    f, p = setup()
    run = bind_scenarios(Custom(Physics()), f, p, 30, 2)
    assert run("natural", None)[0].attrs["custom"] == ("natural", 30, 2)


def test_equal_field_and_time_dimensions_match_hourly_restarts():
    # 32 fields and 32 slots can hide an axis swap in a shape check.
    f, p = setup(-3.0, hours=8, solid=0.5)
    ds, final = solve(f, p, cadence=15, threads=2)
    state = None
    for hour in range(8):
        one, state = solve(
            *setup(-3.0, hours=1, begin=hour, solid=0.5), state=state, cadence=15
        )
        xr.testing.assert_identical(ds.isel(time=slice(4 * hour, 4 * hour + 4)), one)
    np.testing.assert_array_equal(final, state)


@pytest.mark.parametrize("minutes", [10, 15, 30, 60])
def test_owned_products_match_public_classification_without_masking_restart(minutes):
    from stradacast.products import ROAD_FIELDS, classify

    forcing, points = setup(t=-1.5, hours=2, solid=0.6)
    for mask in ([False, True], [False, False], [True, True]):
        supported = np.array(mask)
        for fields in (ROAD_FIELDS, frozenset({"state", "conditions"})):
            road, state = solve(forcing, points, cadence=minutes)
            original = state.copy()
            expected = classify(road.copy(deep=True), supported, fields)
            actual = classify(road, supported, fields, _owned_native=True)
            xr.testing.assert_identical(actual, expected)
            for name in fields:
                assert actual[name].dtype == expected[name].dtype
            np.testing.assert_array_equal(state, original)
            if "water" in fields:
                assert np.shares_memory(actual.water.values, road.water.values)
                assert np.isfinite(state).all()


def test_scenario_groups_require_matching_traffic_schedule_and_exact_state():
    from datetime import timedelta

    from stradacast.config import SCENARIOS, Action
    from stradacast.physics import scenario_groups

    start = datetime(2026, 1, 1, tzinfo=UTC)
    cfg = Physics(
        actions=(
            Action(time=start + timedelta(hours=1), salt_g_m2=10),
            Action(time=start + timedelta(hours=2), plough_fraction=0.8),
        )
    )
    model = ColumnModel(cfg)
    cold = [None] * 4
    assert scenario_groups(model, SCENARIOS, cold, start, 1) == [[0], [1, 2, 3]]
    assert scenario_groups(model, SCENARIOS, cold, start, 2) == [[0], [1], [2, 3]]
    assert scenario_groups(model, SCENARIOS, cold, start, 3) == [[0], [1], [2], [3]]
    state = [np.zeros((3, 2, 11)) for _ in SCENARIOS]
    state[1][-1, -1, 0] = -0.0
    assert scenario_groups(model, SCENARIOS, state, start, 1) == [[0], [1], [2, 3]]
    state[2][-1, -1, 4] = np.nextafter(0.0, 1.0)
    assert scenario_groups(model, SCENARIOS, state, start, 1) == [[0], [1], [2], [3]]
    assert scenario_groups(model, SCENARIOS, [None, None, *state[2:]], start, 1) == [
        [0],
        [1],
        [2],
        [3],
    ]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("minutes", [10, 15, 30, 60])
def test_plough_reuse_requires_exactly_zero_snow_at_every_pass(
    monkeypatch, reverse, minutes
):
    from stradacast import _core
    from stradacast.physics import bind_scenarios
    from stradacast.products import classify

    f, p = setup(-6.0, hours=3)
    p["supported"] = [True, False]
    # Member 1 starts dry but accumulates snow before the second pass.
    f["solid"].values[0, 1, 1] = 1.0
    cfg = Physics(
        actions=tuple(
            Action(time=datetime(2026, 1, 1, h, tzinfo=UTC), plough_fraction=0.8)
            for h in (0, 1)
        )
    )
    cases = ["preventive_salting", "winter_maintenance"]
    if reverse:
        cases.reverse()
    initial = cold_start(f)
    run = bind_scenarios(ColumnModel(cfg), f, p, minutes, 2, recycle_output=True)
    masks = []
    advance = _core.advance_fields

    def record(*args):
        masks.append(args[9])
        return advance(*args)

    monkeypatch.setattr(_core, "advance_fields", record)
    for case in cases:
        raw, state = run(case, initial.copy())
        expected, final = solve(f, p, cfg, initial, case, cadence=minutes)
        xr.testing.assert_identical(raw, expected)
        np.testing.assert_array_equal(state.view("u8"), final.view("u8"))
        # The executor can mask the underlying buffer before the next run.
        classify(raw, p.supported.to_numpy(), _owned_native=True)
    assert masks[0] is None
    np.testing.assert_array_equal(masks[2], [True, False, False, False])


def test_plough_reuse_rejects_unknown_or_nonzero_stores():
    from stradacast.physics import OUTPUT, STATE, _plough_reuse

    raw = np.zeros((2, len(OUTPUT), 2))
    initial = np.zeros((1, 2, len(STATE)))
    actions = np.zeros((120, 2))
    old = actions.copy()
    supported = np.array([True])

    def check():
        return _plough_reuse(raw, initial, actions, old, 60, supported)

    actions[0, 1] = 0.5
    initial[0, 0, STATE.index("snow")] = 1e-100
    np.testing.assert_array_equal(check(), [False, True])
    actions[60, 1] = 0.3
    raw[1, STATE.index("snow"), 0] = 1e-100
    np.testing.assert_array_equal(check(), [False, False])
    actions[7, 1] = 0.9
    assert check() is None
    actions[7, 1] = 0.0
    actions[60, 0] = 0.001
    assert check() is None


def test_plough_reuse_does_not_override_distinct_restart_or_unobserved_step(
    monkeypatch,
):
    from stradacast import _core
    from stradacast.physics import bind_scenarios

    f, p = setup(-4.0)
    p["supported"] = True
    first = cold_start(f)
    advance = _core.advance_fields
    masks = []

    def record(*args):
        masks.append(args[9])
        return advance(*args)

    monkeypatch.setattr(_core, "advance_fields", record)
    for minute in (0, 15):
        cfg = Physics(
            actions=(
                Action(
                    time=datetime(2026, 1, 1, 1, minute, tzinfo=UTC),
                    plough_fraction=0.8,
                ),
            )
        )
        other = first.copy()
        if minute == 0:
            other[1, 1, 8] = 0.02
        run = bind_scenarios(ColumnModel(cfg), f, p, 60, 2, recycle_output=True)
        run("preventive_salting", first)
        road, state = run("winter_maintenance", other)
        expected, final = solve(f, p, cfg, other, "winter_maintenance")
        xr.testing.assert_identical(road, expected)
        np.testing.assert_array_equal(state.view("u8"), final.view("u8"))
    assert masks == [None] * 6


def test_comparator_forcing():
    from verification.roadsurf.forcing import minute_inputs, slab

    f, p = setup(t=2.0, hours=4)
    initial = minute_inputs(f, p)
    np.testing.assert_allclose(slab(initial), 2.0, atol=1e-11)
    np.testing.assert_allclose(initial["met"][:, :, 1], 2.0, atol=1e-11)
    np.testing.assert_allclose(initial["met"][:, :, 3], 100.0, atol=1e-10)
    f.air_temperature.values[:] = np.arange(5)
    f.rain.values[:] = [0, 0, 1, 0.6, 0]
    f.solid.values[:] = [0, 0, 0, 0.4, 1]
    f.direct.values[:] = 100
    f.diffuse.values[:] = 10
    f.reflected.values[:] = 3
    f.beam_factor.values[:, 0] = 0
    records = minute_inputs(f, p)
    x = records["met"][0, 0]
    np.testing.assert_allclose(x[0], (np.arange(240) + 0.5) / 60)
    np.testing.assert_allclose(x[4].reshape(4, 60).sum(axis=1) / 60, [0, 1, 1, 1])
    np.testing.assert_array_equal(records["phase"][0, 0], np.repeat([0, 1, 2, 3], 60))
    np.testing.assert_array_equal(x[5, :6], [13, 13, 13, 13, 13, 113])
    np.testing.assert_array_equal(x[7, :6], [0, 0, 0, 0, 0, 100])
    with pytest.raises(ValueError, match="sample order"):
        minute_inputs(f, p.iloc[::-1])
    f.rain.values[0, 0, 1] = -1
    with pytest.raises(ValueError, match="Invalid comparator"):
        minute_inputs(f, p)


def test_comparator_batch_layout(tmp_path, monkeypatch):
    from pathlib import Path

    from verification.roadsurf import forcing

    f, p = setup(t=5.0, hours=2)
    x = forcing.minute_inputs(f, p)
    start = datetime(2025, 12, 31, 23, tzinfo=UTC)

    def driver(args, *, cwd, **kwargs):
        assert args[-1] == "--batch"
        with (Path(cwd) / "weather.bin").open("rb") as stream:
            steps, columns = np.fromfile(stream, "=i4", 2)
            assert (steps, columns) == (120, 4)
            times = np.fromfile(stream, "=i4", steps * 6).reshape(6, steps).T
            np.testing.assert_array_equal(
                times[[0, 60]], [[2025, 12, 31, 23, 0, 30], [2026, 1, 1, 0, 0, 30]]
            )
            np.testing.assert_array_equal(np.fromfile(stream, x.dtype), x.flatten())
        np.arange(48, dtype="=f8").tofile(Path(cwd) / "hourly.bin")

    monkeypatch.setattr(forcing.subprocess, "run", driver)
    np.testing.assert_array_equal(
        forcing.roadsurf(tmp_path / "driver", x, start)[:, :, 0, :],
        [[[0, 1], [12, 13]], [[24, 25], [36, 37]]],
    )
