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
