from dataclasses import replace

import numpy as np
import pytest

from examples.synthetic import fixture_messages
from stradacast import Forecast
from stradacast.config import Geography, Point
from stradacast.downscaling import downscale
from stradacast.exposure import exposure
from stradacast.forcing import normalized
from stradacast.geography import prepare_samples
from stradacast.grib import InputError, index
from stradacast.metadata import time_support
from stradacast.products import weather_products


def test_valley_inversion_and_cadence(tmp_path, request_ch1, gribs):
    points, _ = exposure(
        prepare_samples(
            Geography(
                points=(
                    Point(id="inversion", lon=9.45, lat=47.1, elevation=580, bearing=0),
                )
            ),
            tmp_path,
        )[1],
        tmp_path,
        "open",
    )
    mapping = np.array([0])
    ds = normalized(request_ch1, index(request_ch1, [gribs]), mapping)
    # Opposite crosswind at hour one and two. At the midpoint the wind
    # vector cancels even though both endpoint speeds are positive.
    ds.U_10M.values[..., 2] = -2
    ds.V_10M.values[..., 2] = -1
    ordinary = downscale(ds, points, mapping)
    interfaces = 480 + np.arange(80, -1, -1) * 100.0
    levels = (interfaces[:-1] + interfaces[1:]) / 2
    ds["HHL"] = (("cell", "interface"), interfaces[None, :])
    for field, v in (
        ("T", 273.0 + 0.005 * (levels - 480)),
        ("P", 95000 * np.exp((480 - levels) / 8000)),
        ("QV", np.full(80, 0.003)),
    ):
        ds[field] = (
            ("cell", "member", "hour", "level"),
            np.broadcast_to(v, (1, 1, 3, 80)),
        )
    advanced = downscale(ds, points, mapping)
    np.testing.assert_allclose(ordinary.temperature_correction, -0.65)
    np.testing.assert_allclose(advanced.temperature_correction, 0.5)
    np.testing.assert_allclose(
        advanced.air_temperature - ordinary.air_temperature, 1.15
    )
    assert (advanced.pressure < ds.PS.values).all()
    # Synthetic constant irradiance over the hour, potentially screened
    # by local topography in only some of its substeps.
    ordinary.beam_factor.values[:] = np.linspace(0, 1, 24)
    sums = []
    for step in (10, 15, 30, 60):
        n = 60 // step
        out = weather_products(ordinary, np.arange(2 * n), step, np.array([True]))
        sums.append(
            [
                out.precipitation.sum().item(),
                sum(
                    out[key].sum().item()
                    for key in ("direct", "diffuse", "reflected", "longwave")
                )
                * step
                * 60,
            ]
        )
        if n % 2 == 0:
            assert out.crosswind.values[0, 0, n + n // 2 - 1] == 0
            assert np.isnan(out.wind_direction.values[0, 0, n + n // 2 - 1])
    np.testing.assert_allclose(sums, np.tile(sums[0], (4, 1)))
    ds.HHL.values[0, 1] = ds.HHL.values[0, 0] + 1
    with pytest.raises(ValueError, match="interface"):
        downscale(ds, points, mapping)
    with pytest.raises(InputError, match="HHL"):
        index(replace(request_ch1, advanced=True), [gribs])


def test_contract(tmp_path, request_ch1):
    r = replace(request_ch1, control=False, hours=1)
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "data").write_bytes(b"".join(v for _, v in fixture_messages(r)))
    file = tmp_path / "config.toml"
    file.write_text("""
[geography]
exposure="open"
points=[
 {id="a",lon=9.45,lat=47.10,elevation=480},
 {id="b",lon=9.46,lat=47.11,elevation=560,structure="bridge",bearing=20},
 {id="c",lon=9.47,lat=47.12,elevation=530,structure="tunnel"},
]
[weather]
loader="directory"
path="raw"
[execution]
hours=1
ensemble="single"
scenarios=["natural"]
[output]
interval_minutes=15
products="both"
diagnostics=true
variables=["native_air_temperature","native_ground_temperature","gust","air_temperature","temperature_l2","water","state"]
block_points=2
[[output.reductions]]
name="wind"
all_of=[{variable="crosswind",operator="gt",threshold=1.0},{variable="gust",operator="ge",threshold=5}]
""")
    fc = Forecast.from_config(file)
    network = fc.prepare()
    result = fc.run(r.model, r.cycle)
    file.unlink()
    doc = result.metadata
    assert doc["network_version"] == network.name and doc["forcing_version"] == 2
    assert doc["time_axis"]["interval_minutes"] == 15
    assert doc["initialization"]["method"] == "cold"
    assert doc["grid_resolution_m"] == 1000
    assert doc["issue_time"] is None and doc["issue_time_status"] == "unknown"
    with result.open("quality") as q:
        np.testing.assert_array_equal(q.coverage_reason, [0, 0, 1])
        np.testing.assert_array_equal(q.missing_bearing, [1, 0, 1])
        np.testing.assert_allclose(
            q.layer_depth[:2], [[0.01, 0.05, 0.15, 0.40], [0.01, 0.04, 0.09, 0.16]]
        )
        assert q.layer_depth.attrs["fields"][1] == "temperature_l2"
    with result.open("weather/members") as met:
        assert met.gust.attrs["interval_minutes"] == 60
        assert met.air_temperature.attrs["standard_name"] == "air_temperature"
        assert met.native_air_temperature.attrs["origin"] == "ICON native cell"
        np.testing.assert_allclose(
            met.air_temperature[1] - met.native_air_temperature[1], -0.52, atol=1e-6
        )
    with result.open("natural/summaries") as summary:
        assert summary.state_probability.attrs["denominator"] == "state_count"
        assert summary.water_mean.attrs["coverage"] == "water_coverage"
        assert summary.state_probability[2].isnull().all()
        assert (summary.most_likely_state[2] == 0).all()
    with result.open("natural/events") as e:
        np.testing.assert_array_equal(e.wind_count[:, 0], [0, 11, 0])
        np.testing.assert_array_equal(e.wind_coverage[:, 0], [0, 2, 0])
        assert np.isnan(e.wind[0, 0]) and np.isnan(e.wind[2, 0])
        assert e.wind[1, 0] == 1
        assert e.wind.attrs["predicate"][1]["statistic"] == "maximum"
        assert e.wind.attrs["predicate"][1]["units"] == "m s-1"
    assert time_support("sun", 10)["offset_seconds"] == -150


@pytest.mark.parametrize(
    "extra",
    [
        {"variables": ["absent"]},
        {"variables": ["net_flux"]},
        {
            "variables": ["water"],
            "by_variable": [dict(variable="ice", statistics=["min"])],
        },
        {"by_variable": [dict(variable="wind_direction", statistics=["mean"])]},
        {
            "reductions": [
                dict(
                    name="time",
                    all_of=[dict(variable="water", operator="gt", threshold=0)],
                )
            ]
        },
        {
            "reductions": [
                dict(
                    name="bad",
                    all_of=[dict(variable="state", operator="gt", threshold=0)],
                )
            ]
        },
    ],
)
def test_bad_products_preflight(extra):
    from stradacast.config import Config

    with pytest.raises(ValueError):
        Forecast(Config.model_validate(dict(output=extra)))


def test_summer_hazard_fractions(tmp_path, request_ch1):
    """Two atmospheric regimes. No decision levels are embedded in the forecast."""
    r = replace(
        request_ch1, control=False, hours=1, cycle=request_ch1.cycle.replace(hour=12)
    )

    def regimes(m):
        wet = m < 6
        return dict(
            VIS=100 if wet else 10000,
            U_10M=20 if wet else 1,
            VMAX_10M=25,
            TOT_PREC=30 if wet else 0,
            RAIN_GSP=30 if wet else 0,
            SNOW_GSP=0,
            T_G=292 if wet else 335,
            T_2M=293 if wet else 313,
            TD_2M=288,
            ASOD_S=0 if wet else 950,
            ASWDIR_S=0 if wet else 750,
            ASWDIFD_S=0 if wet else 200,
            ATHD_S=390,
        )

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "data").write_bytes(b"".join(v for _, v in fixture_messages(r, regimes)))
    file = tmp_path / "config.toml"
    cases = [
        ("precipitation_intensity", "ge", 25, "mm h-1", 6),
        ("visibility", "lt", 200, "m", 6),
        ("crosswind", "gt", 15, "m s-1", 6),
        ("free_water", "gt", 0.01, "mm", 6),
        ("surface_temperature", "gt", 45, "degC", 5),
    ]
    file.write_text(
        """
[geography]
exposure="open"
points=[{id="a",lon=9.45,lat=47.10,elevation=480,bearing=0}]
[weather]
loader="directory"
path="raw"
[execution]
hours=1
ensemble="single"
scenarios=["natural"]
[output]
interval_minutes=60
products="both"
"""
        + "".join(
            f"""
[[output.reductions]]
name="event_{name}"
all_of=[{{variable="{name}",operator="{op}",threshold={level}}}]
"""
            for name, op, level, _, _ in cases
        )
    )
    fc = Forecast.from_config(file)
    fc.prepare()
    result = fc.run(r.model, r.cycle)
    with result.open("natural/events") as events:
        for var, _, _, unit, count in cases:
            key = f"event_{var}"
            assert events[key].attrs["predicate"][0]["units"] == unit
            assert events[key + "_count"].values.item() == 11
            assert events[key].values.item() == pytest.approx(count / 11), var
