"""Offline postprocessing checks against direct member calculations."""

from datetime import UTC, datetime, timedelta
from statistics import NormalDist

import numpy as np
import pytest
from pydantic import ValidationError

import stradacast as sc

CYCLE = datetime(2026, 1, 1, tzinfo=UTC)


def parameters():
    return dict(
        schema_version=1,
        system="ch1",
        initialization="cold",
        input_kind="labelled",
        build_id="1" * 64,
        fit_sha256="a" * 64,
        cutoff=CYCLE - timedelta(days=1),
        intercept=0.2,
        slope=0.9,
        bridge_offset=-1.0,
        floor=0.7,
        scale=1.1,
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"floor": 0},
        {"scale": -1},
        {"intercept": np.inf},
        {"cutoff": datetime(2025, 1, 1)},
        {"fit_sha256": "invalid"},
        {"schema_version": 2},
        {"other": True},
        {"system": "unknown"},
    ],
)
def test_invalid_calibration(bad):
    with pytest.raises(ValidationError):
        sc.TemperatureCalibration.model_validate(parameters() | bad)


@pytest.mark.parametrize("system", ["ch1", "ch2"])
def test_calibrated_series(tmp_path, system):
    config = sc.example(tmp_path).config.model_dump()
    point = config["geography"]["points"][0]
    config["geography"]["points"] = [
        point,
        dict(point, id="deck", structure="bridge"),
        dict(point, id="under", structure="tunnel"),
    ]
    job = sc.Forecast(sc.Config.model_validate(config))
    net = job.prepare()
    ids = ["deck", "under", "valley"]
    weather = (
        sc.example_weather(system)
        .drop_dims("sample")
        .assign_coords(sample=ids, source_cell=("sample", [0, 0, 0]))
    )
    result = job.run(system, CYCLE, weather=weather)
    meta = result.verify()
    params = parameters() | {
        "system": system,
        "build_id": meta["provenance"]["build_id"],
    }
    model = sc.TemperatureCalibration.model_validate(params)
    loaded = sc.TemperatureCalibration.model_validate_json(model.model_dump_json())
    selected = ["valley", "deck", "under"]
    ds = loaded.apply(result, net.parent, selected)
    assert ds.sizes["time"] == 2
    assert ds.attrs["source_interval_minutes"] == 15
    assert ds.attrs["interval_minutes"] == 60
    assert list(ds.sample_id.values) == selected
    assert ds.attrs["fit_sha256"] == params["fit_sha256"]
    raw = result.series(net, selected, ["pavement_temperature"]).pavement_temperature
    np.testing.assert_array_equal(ds.time.values, raw.time.values[[3, 7]])
    for i in range(2):
        for j in range(2):
            x = raw.isel(sample_id=i, time=4 * j + 3).values.astype(float)
            mu = 0.2 + 0.9 * x.mean() - i
            sd = np.hypot(0.7, 1.1 * x.std())
            for key, value in dict(
                raw_mean=x.mean(),
                raw_spread=x.std(),
                raw_subzero=(x < 0).mean(),
                calibrated_mean=mu,
                calibrated_spread=sd,
                calibrated_subzero=NormalDist(mu, sd).cdf(0),
            ).items():
                assert ds[key].values[i, j] == pytest.approx(value)
                assert np.isnan(ds[key].values[2, j])
    for change in (
        {"cutoff": CYCLE},
        {"initialization": "restart"},
        {"build_id": "0" * 64},
        {"input_kind": "grib"},
    ):
        with pytest.raises(ValueError):
            sc.TemperatureCalibration.model_validate(params | change).apply(
                result, net, selected
            )
    assert result.verify() == meta
