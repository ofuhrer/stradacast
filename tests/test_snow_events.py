"""Numerical default gates use both ensemble dimensions at each road hour."""

import numpy as np
import pytest

from tools.snow_events import compare, event_masks, failures


@pytest.mark.parametrize("members", [11, 21])
def test_inherited_ice_crossing(members):
    # One shared physical draw crosses the ice threshold at hour five.
    # The frost flag survives. The other 15 draws are unchanged.
    shape = (1, 16, members, 7)
    temp = np.full(shape, -10.0)
    bits = np.zeros(shape, dtype="u1")
    bits[:, 1] = 8
    bits[:, 1, :, :5] |= 16
    base = event_masks(temp, bits)
    bits[:, 1, :, 4] = 8
    trial = event_masks(temp, bits)
    for key in ("ice_or_frost", "subzero", "snow"):
        assert compare(base[key], trial[key], base[key])["max_pp"] == 0
    result = compare(base["ice"], trial["ice"], base["ice"])
    assert result["max_pp"] == 6.25
    assert result["peak"] == {"row": 0, "lead_hour": 5, "counts": [members, 0, members]}
    assert result["longest_over_1pp"] == 1
    assert failures([result]) == ["peak", "reference"]


def test_gates_are_strict_and_runs_stop_at_issue_and_sample_boundaries():
    a = np.zeros((2, 10, 10, 4), dtype=bool)
    b = a.copy()
    b[:, 0, 0] = True
    b[0, 0, :5, 2:] = True
    b[1, 0, :5, :2] = True
    result = compare(a, b, b)
    assert result["max_pp"] == 5
    assert result["longest_over_1pp"] == 2
    assert failures([result, result]) == []
    b[1, 0, 1, 2] = True
    assert failures([compare(a, b, b)]) == ["persistence"]
    with pytest.raises(ValueError):
        compare(a, b[..., :1], a)
    with pytest.raises(ValueError):
        failures([])
