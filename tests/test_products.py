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
