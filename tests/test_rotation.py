"""Compare the reduced solver with actual paths of the complete forecast."""

import json
from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest
from test_balanced_workflow import default_plan

from stradacast import AnalysisState, BalancedV2, Forecast, StorageError
from stradacast.config import Config


def test_rotating_fork(tmp_path, request_ch1):
    req = replace(request_ch1, model="ch2", control=False, hours=2)
    file, _ = default_plan(tmp_path, req)
    fc = Forecast.from_config(file)
    fc.prepare()
    ((_, points, native, cells),) = fc.forcing_blocks("ch2", req.cycle)
    epoch = req.cycle - timedelta(hours=2)
    driver = BalancedV2(epoch)
    analysis = native.isel(member=[0]).assign_attrs(
        cycle=epoch.isoformat(), model="external"
    )
    state = driver.advance(analysis, points.iloc[:1], cells[:1])
    AnalysisState.write(tmp_path / "analysis", driver, points, req.cycle, [(0, state)])
    fields = [
        "pavement_temperature",
        "surface_temperature",
        "conditions",
        "state",
        "rain",
    ]
    args = native, points.iloc[:1], cells[:1]
    full, final = driver._batch(*args, np.repeat(state.values, 21, axis=1), 60, fields)
    sparse, end = driver._batch(*args, state.values, 60, fields, rotate=True)
    pairs = [(0, 3), (5, 6), (3, 1), (6, 4), (1, 2), (4, 7), (2, 0), (7, 5)]
    selected = sorted(
        (draw, m) for m in range(21) for i in pairs[m % 8] for draw in (i, 15 - i)
    )
    indices = [21 * i + m for i, m in selected]
    np.testing.assert_array_equal(end, final[:, indices])
    for name in full.data_vars:
        np.testing.assert_array_equal(sparse[name], full[name].isel(member=indices))
    api = Forecast.from_config(
        file,
        execution=dict(
            initialization="analysis", analysis="analysis", ch2_sampling="rotating-4-v1"
        ),
        output=dict(
            products="summaries",
            checkpoint=False,
            interval_minutes=60,
            variables=fields,
            statistics=["mean"],
            quantiles=[],
            reductions=[
                dict(
                    name="wet_freeze",
                    all_of=[
                        dict(
                            variable="pavement_temperature", operator="lt", threshold=0
                        ),
                        dict(variable="rain", operator="ge", threshold=0),
                    ],
                )
            ],
        ),
    )
    assert api.plan("ch1", req.cycle)["road_trajectories"] == 176
    assert api.plan("ch2", req.cycle)["road_trajectories"] == 84
    res = api.run("ch2", req.cycle)
    meta = res.verify()
    assert meta["road_trajectories"] == 84 and not (res.path / "state.npy").exists()
    layout = meta["provenance"]["weather_by_draw"]
    assert [(i, m) for i, group in enumerate(layout) for m in group] == selected
    with (
        res.open("representative/summaries") as summary,
        res.open("representative/events") as events,
        res.open("weather/summaries") as weather,
    ):
        for count in [summary.state_count, events.wet_freeze_count]:
            assert (count.values[0] == 84).all() and (count.values[1] == 0).all()
        assert (weather.rain_count.values[0] == 21).all()
        np.testing.assert_allclose(
            summary.pavement_temperature_mean.values[:1],
            sparse.pavement_temperature.mean("member"),
            atol=1e-6,
        )
        np.testing.assert_allclose(
            events.wet_freeze.values[:1],
            (sparse.pavement_temperature < 0).mean("member"),
        )
    layout[0].pop()
    (res.path / "manifest.json").write_text(json.dumps(meta))
    with pytest.raises(StorageError):
        _ = res.metadata


@pytest.mark.parametrize(
    "override",
    [
        {"execution": {"control": True}},
        {"output": {"checkpoint": True}},
        {"output": {"products": "both"}},
    ],
)
def test_rotation_constraints(override, request_ch1):
    with pytest.raises(ValueError, match="rotating|Rotating"):
        Config.model_validate(
            dict(
                execution=dict(
                    ch2_sampling="rotating-4-v1", **override.get("execution", {})
                ),
                output={
                    "checkpoint": False,
                    "products": "summaries",
                    **override.get("output", {}),
                },
            )
        ).plan("ch2", request_ch1.cycle)
