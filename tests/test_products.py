import numpy as np
import pytest
import xarray as xr

from stradacast.config import Output, Predicate, Reduction
from stradacast.physics import DIMS, OUTPUT
from stradacast.products import classify, joint, select


def raw():
    x = xr.Dataset(
        {k: (DIMS, np.zeros((2, 11, 1))) for k in OUTPUT},
        coords={"sample": ["a", "b"], "member": np.arange(11), "time": [0]},
    )
    x["process"] = x.process.astype("u1")
    x["retention_capacity"] = ("sample", [0.3, 0.3])
    x["snow_density"][:] = 100.0
    return x


def test_state_and_mask():
    x = raw()
    x.snow.values[:, :4] = 1.0
    x.ice.values[:, :7] = 1.0
    ok = np.array([True, False])
    result = select(
        classify(x, ok),
        Output(
            members=(0,),
            products="both",
            variables=("state", "conditions", "surface_temperature"),
        ),
        ok,
    )
    s = result["summaries"]
    assert result["members"].sizes["member"] == 1
    assert s.probability_has_ice.values[0, 0] == pytest.approx(7 / 11)
    assert s.probability_has_snow.values[0, 0] == pytest.approx(4 / 11)
    assert s.state_probability.sel(class_id=9).values[0, 0] == pytest.approx(4 / 11)
    assert s.state_probability.values[0].sum() == pytest.approx(1)
    assert s.most_likely_state.values[:, 0].tolist() == [9, 0]
    assert np.isnan(s.state_probability.values[1]).all()


def test_compound():
    x = raw()
    x.surface_temperature.values[:, 5:] = 2.0
    x.water.values[0, 5:] = 1.0
    x.water.values[1, :6] = 1.0
    r = Reduction(
        name="cold_wet",
        all_of=(
            Predicate(variable="surface_temperature", operator="le", threshold=0),
            Predicate(variable="free_water", operator="gt", threshold=0),
        ),
    )
    p, n = joint(classify(x, np.ones(2, bool)), r)
    np.testing.assert_allclose(p[:, 0], [0, 5 / 11])
    np.testing.assert_equal(n, 11)


def test_storage_rounding_at_phase_boundaries():
    x = raw()
    # Adjacent physical values can collapse onto the same stored float.
    x.snow.values[0, 0, 0] = np.nextafter(0.1, 0.0)
    x.snow.values[0, 1, 0] = 0.1
    x.surface_temperature.values[0, :2, 0] = [-1e-8, 1e-8]
    y = classify(x, np.array([True, True]))
    assert y.state.values[0, :2, 0].tolist() == [1, 5]
    packed = y.astype(
        {
            "snow": "float32",
            **{k: v.dtype for k, v in y.data_vars.items() if k != "snow"},
        }
    )
    assert packed.snow.values[0, 0, 0] == packed.snow.values[0, 1, 0]
    assert (y.surface_temperature.values[0, :2, 0].astype("f4") > 0).tolist() == [
        False,
        True,
    ]


def test_shared_member_policy_and_population():
    from stradacast.products import event_products

    class ControlExperiment:
        def description(self):
            return dict(probability="test control")

        def fraction(self, event, valid):
            return np.where(valid[:, 0], event[:, 0].astype(float), np.nan)

        def statistics(self, values, valid, spec):
            return {"mean": np.where(valid[:, 0], values[:, 0], np.nan)}

    x = raw()
    x.surface_temperature.values[:, 1:] = 2
    x.ice.values[:, 0] = 1
    supported = np.array([True, False])
    d = classify(x, supported)
    reduction = Reduction(
        name="cold",
        all_of=(Predicate(variable="surface_temperature", operator="le", threshold=0),),
    )
    opts = Output(
        products="both",
        variables=("surface_temperature", "state", "conditions"),
        members=(2,),
        reductions=(reduction,),
    )
    summary = select(d, opts, supported)["summaries"]
    assert summary.surface_temperature_mean[0, 0] == pytest.approx(20 / 11)
    assert summary.probability_has_ice[0, 0] == pytest.approx(1 / 11)
    assert event_products(d, opts).cold[0, 0] == pytest.approx(1 / 11)
    policy = ControlExperiment()
    control = select(d, opts, supported, policy=policy)["summaries"]
    assert control.surface_temperature_mean[0, 0] == 0
    assert np.isnan(control.surface_temperature_mean[1, 0])
    assert control.probability_has_ice[0, 0] == 1
    assert control.state_probability.sel(class_id=8)[0, 0] == 1
    events = event_products(d, opts, policy=policy)
    assert events.cold[0, 0] == 1
    assert events.attrs["probability"] == control.attrs["probability"] == "test control"
    for invalid in (
        d.isel(member=slice(1, None)),
        d.isel(member=[0, 0, 1]),
        d.isel(member=[1, 0]),
    ):
        with pytest.raises(ValueError, match="member IDs"):
            select(invalid, opts, supported)
        with pytest.raises(ValueError, match="member IDs"):
            event_products(invalid, opts)


def test_requested_road_fields_and_hidden_predicates():
    from stradacast.products import ROAD_FIELDS, road_fields

    x = raw()
    x.water.values[0, :, 0] = [0, 0.009, 0.01, 0.1, 0.2, 0.3, 0.4, 1, 2, 3, 4]
    x.ice.values[0, 4:7] = 0.02
    x.snow.values[0, 6:9] = 1
    x.salt.values[:] = 0.005
    x.surface_temperature.values[0, -1] = np.nan
    ok = np.array([True, False])
    full = classify(x, ok)
    for name in sorted(ROAD_FIELDS):
        subset = classify(x, ok, frozenset([name]))
        xr.testing.assert_identical(subset, full[[name]])
    event = Reduction(
        name="draining",
        all_of=(
            Predicate(variable="free_water", operator="gt", threshold=0),
            Predicate(variable="rain", operator="gt", threshold=0),
        ),
    )
    options = Output(variables=("state",), reductions=(event,))
    fields = road_fields(options)
    assert fields == {"state", "free_water"}
    selected = classify(x, ok, fields)
    assert set(select(selected, options, ok)["members"]) == {"state"}
    weather = Output(variables=("air_temperature",))
    assert select(classify(x, ok, road_fields(weather)), weather, ok) == {}


def test_product_masks_do_not_change_input_data_or_storage_types():
    road = raw()
    road.water[:] = 0.75
    road.process[:] = 3
    before = road.copy(deep=True)
    unmasked = classify(road, np.array([True, True]))
    masked = classify(road, np.array([False, True]))
    xr.testing.assert_identical(before, road)
    for field in masked.data_vars:
        assert masked[field].dtype == unmasked[field].dtype
        xr.testing.assert_identical(masked[field][1], unmasked[field][1])
    assert masked.process[0].max() == 0
    assert np.isnan(masked.water[0]).all()


@pytest.mark.filterwarnings("error::RuntimeWarning")
def test_empty_reductions_do_not_touch_warning_filters(monkeypatch):
    import warnings

    from stradacast.products import RAW_MEMBERS

    def forbidden(*args, **kwargs):
        pytest.fail("A section must not change process-wide warning filters")

    monkeypatch.setattr(warnings, "simplefilter", forbidden)
    x = np.array([[[4.0, np.nan], [np.nan, np.nan], [2.0, np.nan]]])
    valid = np.isfinite(x)
    spec = Output(
        products="both",
        statistics=("mean", "min", "max", "std", "median"),
        quantiles=(0.25,),
    )
    result = RAW_MEMBERS.statistics(x, valid, spec)
    for name, expected in dict(
        mean=3.0, min=2.0, max=4.0, std=1.0, median=3.0, q0_25=2.5
    ).items():
        np.testing.assert_array_equal(result[name], [[expected, np.nan]])
    assert np.isnan(x[0, 0, 1])
