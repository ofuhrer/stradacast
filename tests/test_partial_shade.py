"""The experimental footprint requires no private data or external raster service."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
import xarray as xr
from test_workflow import case

from stradacast import AnalysisState, Balanced, Forecast
from stradacast._shade import _illumination, _interpolate, _minutes
from stradacast.experimental import PartialShade


def profiles(n=360):
    return xr.DataArray(
        np.broadcast_to(
            np.array([0.0, 0.0, 0.0, 80.0, 90.0])[None, :, None], (1, 5, n)
        ).copy(),
        dims=("sample", "position", "azimuth"),
        coords=dict(
            sample=["a"],
            position=np.linspace(0, 1, 5),
            azimuth=np.arange(n) * (360 // n),
        ),
        attrs=dict(units="degree"),
    )


def test_partial_beam_and_hourly_energy():
    az = np.zeros((1, 180))
    sine = np.zeros_like(az)
    sine[0, 60:120] = 0.5
    sine[0, 120:125] = 0.5
    x = profiles().values
    terms = _illumination(az, sine, x, x)
    for s, mean in [(-1, 1.0), (1, 0.2)]:
        flag, beam, sky = terms[s]
        np.testing.assert_array_equal(flag[0, :12], 0)
        np.testing.assert_array_equal(flag[0, 12:25], 2)
        np.testing.assert_allclose(beam.reshape(3, 12).mean(1), [0.0, mean, mean])
        assert sky.item() == pytest.approx(1 if s < 0 else np.cos(np.radians(80)) ** 2)
    x[:] = 90
    flag, beam, _ = _illumination(az, sine, x, x)[1]
    assert not beam.any()
    assert flag[0, 12] == 1 and flag[0, 25] == 0
    x = np.zeros((1, 360))
    x[:, 359] = 10
    np.testing.assert_allclose(_interpolate(x, np.array([[359.9, 0.0]])), [[1.0, 0.0]])


@pytest.mark.parametrize("n", [24, 360])
def test_shapes_and_order(n):
    epoch = datetime(2024, 12, 31, 23, tzinfo=UTC)
    h = profiles(n)
    d = PartialShade(epoch, horizons=h, sky_horizons=h.copy())
    assert d._beam.shape == (1, 5, 360)
    np.testing.assert_allclose(d._beam, profiles().values)
    # An operator can reuse the source array for a different experiment.
    h.values[:] = 0
    assert d._beam.max() == 90
    with pytest.raises(ValueError, match="order"):
        PartialShade(epoch, horizons=h, sky_horizons=h.assign_coords(sample=["z"]))
    for broken in [
        h.isel(position=slice(1, 5)),
        h.assign_attrs(units="radian"),
        h.isel(azimuth=slice(None, None, -1)),
        h + np.nan,
        h.copy(data=h.values + 91),
    ]:
        with pytest.raises(ValueError, match="horizon|Horizon"):
            PartialShade(epoch, horizons=broken)


@pytest.mark.parametrize("model", ["ch1", "ch2"])
def test_hourly_restart_and_checkpoint_isolation(tmp_path, request_ch1, model):
    epoch = datetime(2024, 12, 31, 23, tzinfo=UTC)
    req = replace(request_ch1, model=model)
    path, _ = case(tmp_path, req)
    fc = Forecast.from_config(path)
    fc.prepare()
    ((_, p, met, cells),) = fc.forcing_blocks(model, req.cycle)
    p = p.iloc[:1]
    cells = cells[:1]
    met = met.assign_attrs(cycle=epoch.isoformat())
    h = profiles(24).assign_coords(sample=p.sample_id.to_numpy())
    trial = PartialShade(epoch, horizons=h)
    original = met.copy(deep=True)
    full = trial.advance(met, p, cells)
    first = met.isel(hour=slice(0, 2))
    later = (
        met.isel(hour=slice(1, 3))
        .assign_coords(hour=[0, 1])
        .assign_attrs(cycle=(epoch + timedelta(hours=1)).isoformat())
    )
    state = trial.advance(first, p, cells)
    xr.testing.assert_identical(trial.advance(later, p, cells, state), full)
    result = trial.forecast(later, p, cells, state, minutes=15)
    assert result.sizes["physical"] == 16 and result.sizes["time"] == 4
    assert result.attrs["model_version"].endswith("partial-shade-1")
    assert result.attrs["horizon_sha256"] == trial._geometry
    xr.testing.assert_identical(original, met)
    a, b = _minutes(p, epoch, 2)
    c, d = _minutes(p, epoch + timedelta(hours=1), 1)
    np.testing.assert_array_equal(a[:, 60:], c)
    np.testing.assert_array_equal(b[:, 60:], d)
    for other in (
        Balanced(epoch),
        replace(trial, horizons=h.copy(data=h.values * 0.5)),
        replace(trial, sky_horizons=h.copy(data=h.values * 0.5)),
    ):
        with pytest.raises(ValueError, match="checkpoint"):
            other.forecast(later, p, cells, state)
    with pytest.raises(ValueError, match="geometry"):
        AnalysisState.write(
            tmp_path / "bad", trial, p, epoch + timedelta(hours=1), [(0, state)]
        )
    with pytest.raises(ValueError, match="order"):
        trial.forecast(met, p.assign(sample_id="other"), cells)
    with pytest.raises(ValueError, match="atmosphere"):
        trial.forecast(met, p, cells - 999999)


def test_partial_sun_changes_daylight_forcing(tmp_path, request_ch1):
    req = replace(request_ch1, cycle=request_ch1.cycle.replace(hour=11), control=False)
    path, _ = case(tmp_path, req)
    fc = Forecast.from_config(path)
    fc.prepare()
    ((_, p, met, cells),) = fc.forcing_blocks("ch1", req.cycle)
    p = p.iloc[:1]
    cells = cells[:1]
    h = profiles().assign_coords(sample=p.sample_id.to_numpy())
    d = PartialShade(req.cycle, horizons=h)
    zero = h.copy(data=np.zeros_like(h.values))
    open_sky = PartialShade(req.cycle, horizons=zero)
    a = d.forecast(met, p, cells)
    b = open_sky.forecast(met, p, cells)
    assert a.sizes["member"] == 11
    assert np.max(np.abs(a.pavement_temperature - b.pavement_temperature)) > 0.01
    for _, _, weather in d._inputs(met, p, cells, req.cycle, False):
        slots = weather.beam_factor.values.reshape(-1, 12)
        assert slots.min() >= 0 and slots.mean(1).max() <= 1 + 1e-12
        assert (weather.diffuse.values[:, :, 1:] >= 0).all()
