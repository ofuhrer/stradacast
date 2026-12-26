"""Installed package acceptance with no provider or private observation access."""

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
import xarray as xr
from test_balanced_workflow import default_plan

from stradacast import (
    BalancedV2,
    Forecast,
    StorageError,
    example,
    example_weather,
    labelled_weather,
)
from stradacast.cli import main

T = datetime(2026, 1, 1, tzinfo=UTC)
MEM = "representative/members"
SUM = "representative/summaries"


def test_preview(tmp_path, capsys):
    path = tmp_path / "job.toml"
    path.write_text('[output]\nprofile="compact"\nproducts="both"')
    assert (
        main(
            [
                "plan",
                "--config",
                str(path),
                "--model",
                "ch2",
                "--init-time",
                T.isoformat(),
            ]
        )
        == 0
    )
    p = json.loads(capsys.readouterr().out)
    assert p["engine"] == BalancedV2.design and p["road_trajectories"] == 336
    assert not p["output"]["viewer_compatible"]
    assert p["output"]["groups"] == ["quality", MEM, SUM, "representative/events"]
    assert not p["output"]["checkpoint"]
    assert list(tmp_path.iterdir()) == [path]


def test_installed_example(tmp_path):
    fc = example(tmp_path)
    network = fc.prepare()
    w = example_weather()
    plan = fc.validate("ch1", T, weather=w)
    run = fc.run("ch1", T, weather=w.transpose())
    meta = run.verify()
    assert meta["provenance"]["build_id"] == plan["plan"]["build_id"]
    assert meta["provenance"]["input_kind"] == "labelled"
    assert plan["plan"]["output"]["viewer_compatible"]
    assert set(meta["groups"]) == set(plan["plan"]["output"]["groups"])
    data = run.series(
        network.parent,
        ["valley"],
        ["pavement_temperature_mean"],
        group=SUM,
        start=T + timedelta(minutes=30),
        end=T + timedelta(hours=1),
    )
    assert data.sizes == dict(sample_id=1, time=3)
    assert data.supported.item() and (data.pavement_temperature_count == 176).all()
    np.testing.assert_allclose(
        data.pavement_temperature_mean[0],
        [-0.26653087, -0.17686769, -0.11204567],
        atol=1e-5,
    )
    with pytest.raises(ValueError, match="time zone"):
        run.series(network, ["valley"], ["state"], start=T.replace(tzinfo=None))
    with pytest.raises(KeyError):
        run.series(network, ["unknown"], ["state"])
    with pytest.raises(StorageError):
        run.series(network.parent / "other", ["valley"], ["state"])


def test_restart(tmp_path):
    continuous = example(tmp_path, hours=4)
    continuous.prepare()
    w = example_weather(hours=4)
    whole = continuous.run("ch1", T, weather=w)
    first = example(tmp_path).run("ch1", T, weather=w.isel(time=slice(2)))
    second = example(tmp_path, restart=first.path).run(
        "ch1", T + timedelta(hours=2), weather=w.isel(time=slice(2, None))
    )
    assert second.verify()["initialization"]["restart_id"] == first.path.name
    with whole.open(MEM) as a, second.open(MEM) as b:
        xr.testing.assert_equal(a.isel(time=slice(8, None)), b)
    np.testing.assert_array_equal(
        np.load(whole.path / "state.npy"), np.load(second.path / "state.npy")
    )


@pytest.mark.parametrize(
    "error", ["units", "support", "nan", "time", "id", "member", "closure", "hour"]
)
def test_invalid(tmp_path, error):
    fc = example(tmp_path)
    fc.prepare()
    w = example_weather()
    if error == "units":
        w.T_2M.attrs["units"] = "degC"
    if error == "support":
        w.TOT_PREC.attrs["support"] = "cumulative"
    if error == "nan":
        w.PS.values[0, 0, 1] = np.nan
    if error == "time":
        w = w.isel(time=[1, 0])
    if error == "id":
        w = w.assign_coords(sample=["another"])
    if error == "member":
        w = w.isel(member=[0] * 11)
    if error == "closure":
        w.TOT_PREC.values[:] = 0
    if error == "hour":
        w = w.isel(time=[0, 0])
    with pytest.raises(ValueError):
        fc.run("ch1", T, weather=w)
    assert not fc.config.output.path.exists()


def test_roundtrip(tmp_path, request_ch1):
    file, _ = default_plan(tmp_path, request_ch1)
    fc = Forecast.from_config(file, output=dict(variables=None, products="both"))
    network = fc.prepare()
    args = ("ch1", request_ch1.cycle)
    ((_, points, native, cells),) = fc.forcing_blocks(*args)
    weather = labelled_weather(native, points, cells)
    original = fc.run(*args)
    replay = fc.run(*args, weather=weather)
    for group in original.verify()["groups"]:
        with original.open(group) as a, replay.open(group) as b:
            xr.testing.assert_equal(a, b)
    series = replay.series(network, ["test2", "test1"], ["state"])
    assert list(series.sample_id.values) == ["test2", "test1"]
    assert not series.supported[0] and (series.state[0] == 0).all()
    with pytest.raises(ValueError, match="sample order"):
        fc.run(*args, weather=weather.isel(sample=[1, 0]))


def test_changing_boundary(tmp_path):
    from stradacast.grib import INTERVAL

    fc = example(tmp_path)
    fc.prepare()
    w = example_weather()
    whole = fc.run("ch1", T, weather=w)
    first = example(tmp_path, hours=1).run("ch1", T, weather=w.isel(time=[0]))
    resumed = example(tmp_path, hours=1, restart=first.path)
    with pytest.raises(ValueError, match="preceding interval"):
        resumed.run("ch1", T + timedelta(hours=1), weather=w)
    for k in INTERVAL:
        w[k].values[..., 0] = np.nan
    second = resumed.run("ch1", T + timedelta(hours=1), weather=w)
    with whole.open(MEM) as a, second.open(MEM) as b:
        xr.testing.assert_equal(a.isel(time=slice(4, None)), b)
    np.testing.assert_allclose(
        np.load(whole.path / "state.npy"),
        np.load(second.path / "state.npy"),
        rtol=0,
        atol=1e-12,
    )


def test_provenance(tmp_path):
    fc = example(tmp_path, control=True)
    fc.prepare()
    result = fc.run("ch2", T, weather=example_weather("ch2", control=True))
    m = result.verify()
    assert m["provenance"]["weather_count"] == 1 and m["road_trajectories"] == 16
    path = result.path / "manifest.json"
    m["provenance"]["physical_count"] = 1
    path.write_text(json.dumps(m))
    with pytest.raises(StorageError, match="provenance"):
        result.verify()
    del m["provenance"]
    path.write_text(json.dumps(m))
    result.verify()
