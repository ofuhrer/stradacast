"""Tests with synthetic centrelines, profiles and weather, no network."""

from dataclasses import replace
from datetime import timedelta

import geopandas as gp
import numpy as np
import pytest
from shapely.geometry import LineString

from examples.synthetic import fixture_messages
from stradacast import experimental
from stradacast.config import Physics
from stradacast.exposure import AZIMUTHS
from stradacast.forcing import normalized
from stradacast.geography import sample
from stradacast.grib import index


@pytest.fixture
def segment():
    line = LineString([(10, 20, 500), (10, 60, 504), (70, 60, 510)])
    roads = gp.GeoDataFrame(
        dict(road_id=["x"], structure=["open"], category=["road"]),
        geometry=[line],
        crs=2056,
    )
    points = sample(roads).assign(lon=9.45, lat=47.1, supported=True)
    return points, roads


@pytest.fixture
def ridge(monkeypatch):
    def calculate(sites, cache, mode):
        assert mode == "surface"
        np.testing.assert_allclose(sites.geometry.x, [10, 20, 70])
        np.testing.assert_allclose(sites.geometry.y, [20, 60, 60])
        np.testing.assert_allclose(sites.elevation, [500, 505, 510])
        angles = {f"horizon_{d:03}": [0.0, 20.0, 75.0] for d in AZIMUTHS}
        return sites.assign(
            **angles, terrain_incomplete=False, local_incomplete=False
        ), {"tile": "digest"}

    monkeypatch.setattr(experimental, "exposure", calculate)


@pytest.mark.parametrize("model,width", [("ch1", 11), ("ch2", 21)])
def test_weather_and_position_axes(segment, ridge, tmp_path, request_ch1, model, width):
    points, roads = segment
    # Several clipped pieces refer to one original 3D source line.
    clipped = roads.iloc[[0, 0]].copy()
    clipped["source_geometry"] = clipped.geometry
    clipped.geometry = clipped.geometry.force_2d()
    horizons = experimental.interval_horizons(points, clipped, tmp_path, positions=3)
    assert horizons.shape == (1, 3, 24)
    req = replace(request_ch1, model=model, control=False)
    path = tmp_path / "synthetic.grib"
    path.write_bytes(b"".join(v for _, v in fixture_messages(req)))
    cells = np.array([0])
    native = normalized(req, index(req, [path]), cells)

    def run(h=horizons, p=points, cell=cells):
        return experimental.interval_forecast(
            native, p, cell, h, physics=Physics(cold_profile="damped"), minutes=30
        )

    result = run()
    t = result.pavement_temperature
    assert t.shape == (1, width, 4, 3)
    np.testing.assert_array_equal(result.member, np.arange(width))
    assert float(result.exposure_variance.max()) > 0
    np.testing.assert_allclose(result.temperature_mean, t.mean(("member", "position")))
    np.testing.assert_allclose(
        result.weather_variance + result.exposure_variance,
        t.var(("member", "position")),
    )
    np.testing.assert_allclose(
        result.subzero_fraction, (t < 0).mean(("member", "position"))
    )
    # Neither thermal assumption creates additional weather members.
    original = native.copy(deep=True)
    trial = experimental.interval_forecast(
        native,
        points,
        cells,
        horizons,
        physics=Physics(cold_profile="damped"),
        minutes=30,
        thermal_sensitivity=True,
    )
    assert native.identical(original)
    full = trial.pavement_temperature
    assert full.dims == (
        "sample",
        "member",
        "time",
        "profile",
        "mixing_speed",
        "position",
    )
    assert full.shape == (1, width, 4, 2, 2, 3)
    assert list(trial.profile.values) == ["damped", "air"]
    assert list(trial.mixing_speed.values) == [0.0, 3.0]
    assert trial.mixing_speed.attrs["units"] == "m s-1"
    assert trial.attrs["horizon_sha256"] == result.attrs["horizon_sha256"]
    assert "thermal_weighting" not in result.attrs
    assert trial.attrs["scenario"] == "natural"
    np.testing.assert_array_equal(full.sel(profile="damped", mixing_speed=0), t)
    axes = ("member", "position", "profile", "mixing_speed")
    np.testing.assert_allclose(full.mean(axes), trial.temperature_mean)
    np.testing.assert_allclose((full < 0).mean(axes), trial.subzero_fraction)
    np.testing.assert_allclose(
        full.var(axes),
        trial.weather_variance
        + trial.profile_variance
        + trial.mixing_variance
        + trial.exposure_variance,
    )
    assert float(trial.mixing_variance.max()) > 0
    assert float(trial.profile_variance.max()) > 0
    with pytest.raises(ValueError, match="boolean"):
        experimental.interval_forecast(
            native, points, cells, horizons, physics=Physics(), thermal_sensitivity="no"
        )  # ty: ignore[invalid-argument-type]
    same = horizons.copy()
    same.values[:] = 0
    np.testing.assert_allclose(run(same).exposure_variance, 0, atol=1e-20)
    assert "horizon_000" not in points
    for bad in [
        horizons.assign_coords(sample=["other"]),
        horizons.assign_coords(position=[0, 0.3, 1]),
        horizons.assign_attrs(units="radian"),
        horizons.isel(azimuth=slice(None, None, -1)),
        horizons.copy(data=np.full(horizons.shape, np.nan)),
    ]:
        with pytest.raises(ValueError, match="horizons"):
            run(bad)
    with pytest.raises(ValueError, match="cell"):
        run(cell=np.array([0, 0]))
    with pytest.raises(ValueError, match="supported"):
        run(p=points.assign(structure="tunnel"))


def test_missing_or_inconsistent_lines(segment, tmp_path, monkeypatch):
    p, r = segment

    def fit(points=p, roads=r, n=3):
        return experimental.interval_horizons(points, roads, tmp_path, positions=n)

    for n in [1, 4, 3.0]:
        with pytest.raises(ValueError, match="odd"):
            fit(n=n)
    with pytest.raises(ValueError, match="LV95"):
        fit(roads=r.to_crs(4326))
    with pytest.raises(ValueError, match="one source"):
        fit(roads=r.iloc[[0, 0]])
    with pytest.raises(ValueError, match="3D"):
        fit(roads=r.set_geometry(r.geometry.force_2d()))
    with pytest.raises(ValueError, match="covering"):
        fit(points=p.assign(length_m=120.0))
    with pytest.raises(ValueError, match="midpoint"):
        fit(points=p.assign(elevation=510.0))
    monkeypatch.setattr(
        experimental,
        "exposure",
        lambda sites, *args: (
            sites.assign(terrain_incomplete=True, local_incomplete=False),
            {},
        ),
    )
    with pytest.raises(ValueError, match="Incomplete"):
        fit()


@pytest.mark.parametrize(
    "model,control", [("ch1", False), ("ch2", False), ("ch1", True)]
)
def test_prior_day_background(segment, ridge, tmp_path, request_ch1, model, control):
    points, roads = segment
    horizons = experimental.interval_horizons(points, roads, tmp_path, positions=3)
    req = replace(request_ch1, model=model, control=control)
    path = tmp_path / "prior.grib"
    path.write_bytes(b"".join(v for _, v in fixture_messages(req)))
    cells = np.array([0])
    native = normalized(req, index(req, [path]), cells)
    prior = native.isel(hour=np.minimum(np.arange(26), 2)).assign_coords(
        hour=np.arange(26)
    )
    prior.attrs["cycle"] = (req.cycle - timedelta(days=1)).isoformat()
    # Distinguish members, the repeated lead at zero and the unused future.
    prior["T_2M"] = 273.15 + prior.hour.broadcast_like(prior.T_2M) + 0.1 * prior.member
    prior.T_2M.values[:, :, [0, 25]] = 300.0
    cfg = Physics(cold_profile="damped")

    def run(source=prior, mode="both", thermal=True, physics=cfg):
        return experimental.interval_forecast(
            native,
            points,
            cells,
            horizons,
            physics=physics,
            thermal_sensitivity=thermal,
            prior_day=source,
            background=mode,
        )

    original = prior.copy(deep=True)
    paired = run()
    assert original.identical(prior)
    assert paired.attrs["prior_cycle"] == prior.attrs["cycle"]
    assert paired.prior_air_mean.dims == ("sample",)
    # Mean lead 12.5 h, altitude correction from 480 m to 505 m.
    np.testing.assert_allclose(
        paired.prior_air_mean, 12.5 + 0.1 * prior.member.values.mean() - 25 * 0.0065
    )
    daily = run(mode="daily")
    base = run(None, "instant")
    assert "prior_air_mean" not in base
    for key, result in [("instant", base), ("daily", daily)]:
        np.testing.assert_array_equal(
            paired.pavement_temperature.sel(background=key), result.pavement_temperature
        )
    assert float(paired.background_variance.max()) > 0
    np.testing.assert_allclose(
        paired.temperature_mean, (daily.temperature_mean + base.temperature_mean) / 2
    )
    np.testing.assert_allclose(
        paired.subzero_fraction, (daily.subzero_fraction + base.subzero_fraction) / 2
    )
    np.testing.assert_allclose(
        paired.pavement_temperature.var(
            ("member", "background", "profile", "mixing_speed", "position")
        ),
        paired.weather_variance
        + paired.background_variance
        + paired.profile_variance
        + paired.mixing_variance
        + paired.exposure_variance,
    )
    fixed = run(mode="daily", thermal=False)
    np.testing.assert_array_equal(
        fixed.pavement_temperature,
        daily.pavement_temperature.sel(profile="damped", mixing_speed=0),
    )
    for bad in (
        prior.isel(hour=slice(0, 24)),
        prior.assign_attrs(cycle=req.cycle.isoformat()),
        prior.assign_attrs(grid="wrong"),
        prior.assign_attrs(model="other"),
        prior.assign_coords(member=prior.member.values + 1),
        prior.assign_coords(hour=np.arange(26) + 1),
    ):
        with pytest.raises(ValueError, match="matching ICON"):
            run(bad)
    with pytest.raises(ValueError, match="metadata"):
        run(prior.drop_attrs())
    with pytest.raises(ValueError, match="damped"):
        run(physics=Physics(cold_profile="ground"))
    with pytest.raises(ValueError, match="prior_day"):
        run(None)
    with pytest.raises(ValueError, match="prior_day"):
        run(mode="instant")
    with pytest.raises(ValueError, match="Nonfinite"):
        run(prior.assign(T_2M=prior.T_2M.where(prior.hour != 12)))
