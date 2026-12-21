"""The fast untreated clock and output projection must preserve every bit."""

import numpy as np
import pytest
from test_physics import setup

from stradacast import _core
from stradacast.config import Physics
from stradacast.physics import OUTPUT, ColumnModel, _ColumnBatch, cold_start


@pytest.mark.parametrize("minutes", [10, 15, 30, 60])
def test_untreated_and_general_clock(minutes):
    forcing, roads = setup(-2.0, hours=4)
    forcing.solid.values[..., 1] = 0.3
    forcing.rain.values[..., 2] = 1.25
    forcing.air_temperature.values[..., 2:] = 9.0
    forcing.direct.values[..., 2:] = 700.0
    batch = _ColumnBatch(ColumnModel(Physics()), forcing, roads, minutes, 2)
    actions = np.zeros((240, 2))
    pool = _core.Workers(2)

    def advance(fields=None, workers=pool, reuse=None):
        state = cold_start(forcing).reshape(4, -1)
        # Include a thin patch that disappears before the end of a minute.
        state[0, 7] = 0.00001
        out = np.empty(
            (4, len(OUTPUT) if fields is None else len(fields), 240 // minutes)
        )
        valid = _core.advance_fields(
            state,
            batch.met,
            batch.beam,
            batch.materials,
            actions,
            out,
            60,
            minutes,
            2,
            reuse,
            fields,
            workers,
        )
        assert valid
        return out.view("u8"), state.view("u8")

    batch.materials[:, -1] = [0.15, 2.625]
    full, final = advance()
    assert full.shape[1] == 49
    # A signed zero in the plough column selects the general schedule. No
    # ploughing or phase changes are requested by the schedule itself.
    actions[-1, 1] = -0.0
    control, end = advance(workers=None)
    np.testing.assert_array_equal(full, control)
    np.testing.assert_array_equal(final, end)
    actions[-1, 1] = 0.0
    fields = [30, 7, 0, 4, 6, 48, 5, 10, 29]
    selected, end = advance(fields)
    np.testing.assert_array_equal(full[:, fields], selected)
    np.testing.assert_array_equal(final, end)
    for bad in ([], [49], [0] * 50):
        with pytest.raises(ValueError):
            advance(bad)
    with pytest.raises(ValueError):
        advance(fields, reuse=np.ones(4, dtype=bool))
    with pytest.raises(ValueError):
        advance(fields, workers=_core.Workers(1))
    with pytest.raises(ValueError):
        _core.Workers(0)


def test_draw_overlap_matches_serial_and_preserves_signal(
    tmp_path, request_ch1, monkeypatch
):
    from dataclasses import replace

    import xarray as xr
    from test_balanced_workflow import default_plan

    from stradacast import Balanced, Forecast, ensemble

    req = replace(request_ch1, control=False, cycle=request_ch1.cycle.replace(hour=12))
    file, _ = default_plan(tmp_path, req)
    fc = Forecast.from_config(file)
    fc.prepare()
    ((_, points, native, cells),) = fc.forcing_blocks(req.model, req.cycle)
    # Include a non-uniform skyline to exercise both shelter signs.
    points = points.copy()
    points.loc[points.index[0], ensemble.RAYS[0]] = 60.0
    points["sky_view"] = np.mean(
        np.cos(np.radians(points[ensemble.RAYS].to_numpy(float))) ** 2, axis=1
    )
    untouched = native.copy(deep=True)
    driver = Balanced(epoch=req.cycle, first_row=143)
    fields = frozenset(
        {"water", "pavement_temperature", "state", "process", "freezing_temperature"}
    )
    serial, end = driver._batch(native, points, cells, None, 15, fields)
    monkeypatch.setattr(ensemble, "_PREFETCH_VALUES", 1)
    parallel = replace(driver, threads=8)
    test, actual = parallel._batch(native, points, cells, None, 15, fields)
    xr.testing.assert_identical(native, untouched)
    xr.testing.assert_identical(test, serial)
    np.testing.assert_array_equal(end.view("u8"), actual.view("u8"))

    # Every draw must also match a separate evaluation with no shared
    # radiation, wind or longwave arrays, including the restart bytes.
    width = native.sizes["member"]
    for j, label in enumerate(driver.draws):
        single = replace(driver, draws=(label,))
        separate, final = single._batch(native, points, cells, None, 15, fields)
        sl = slice(j * width, (j + 1) * width)
        np.testing.assert_array_equal(actual[:, sl].view("u8"), final.view("u8"))
        for name in fields - {"state"}:
            np.testing.assert_array_equal(
                test[name].values[:, sl], separate[name].values
            )

    def fail():
        yield 1
        raise ValueError("broken forcing")

    ready = ensemble._prefetch(fail())
    assert next(ready) == 1
    with pytest.raises(ValueError, match="broken forcing"):
        next(ready)


def test_balanced_benchmark_keeps_network_offsets(tmp_path, request_ch1):
    import hashlib
    from dataclasses import replace

    from test_balanced_workflow import default_plan

    from stradacast import Forecast
    from tools.block_trial import trial

    req = replace(request_ch1, hours=2)
    path, _ = default_plan(tmp_path, req)
    api = Forecast.from_config(path, output={"block_points": 2})
    api.prepare()
    result = api.run(req.model, req.cycle)
    expected = np.load(result.path / "state.npy", allow_pickle=False)
    windows = trial(api, req.model, req.cycle, 1, 1, offsets=[1, 0])
    for w in windows:
        assert w["draws"] == 16
        assert w["state"] == hashlib.sha256(expected[w["offset"]]).hexdigest()
    whole = trial(api, req.model, req.cycle, 1, 2, offsets=[0])[0]
    published = trial(api, req.model, req.cycle, 1, 2, publish=True)
    for key in ("state", "digest", "fields", "bytes"):
        assert whole[key] == published[key]
    with pytest.raises(ValueError, match="in-range"):
        trial(api, req.model, req.cycle, 1, 1, offsets=[2])
