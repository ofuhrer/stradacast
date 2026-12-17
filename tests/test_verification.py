import numpy as np
import pandas as pd
import pytest

from verification.scores import bootstrap, continuous, events, match, timing


def test_scores():
    s = continuous([[0.0, 2.0], [2.0, 4.0]], [1.0, 2.0])
    assert s["bias"] == 0.5 and s["crps"] == 0.5
    assert s["rank_histogram"] == [0.5, 1.5, 0.0]
    assert s["coverage80"] == 0.5
    e = events([0.0, 0.25, 0.75, 1.0], [0, 0, 1, 1], 0.5)
    assert e["auc"] == 1 and e["brier"] == 0.03125
    assert e["brier_skill"] == 0.875 and e["ets"] == 1
    assert events([0.5, 0.5], [0, 1])["auc"] == 0.5
    assert events([1.0], [1])["auc"] is None
    with pytest.raises(ValueError):
        events([np.nan], [1])


def test_timing_and_uncertainty():
    e = timing([0, 0, 1, 1, 0, 0, 0, 1], [0, 1, 1, 0, 0, 1, 0, 0])
    assert e["pairs"] == [dict(onset=60, clearance=60, duration=0)]
    assert e["missed"] == e["false_events"] == 1
    b = bootstrap(
        [1] * 4,
        ["a", "b"] * 2,
        pd.date_range("2026-01-01", periods=4, freq="7D", tz="UTC"),
        100,
    )
    assert b["interval"] == [1, 1]


def test_matching():
    frame = pd.DataFrame(
        dict(site=list("abc"), time=pd.date_range("2026-01-01", periods=3, tz="UTC"))
    )
    f = frame.assign(complete=True, forecast_minutes=0)
    o = frame.assign(
        observed=-1.0,
        quality_ok=[True, False, True],
        mapping_ok=True,
        treatment="unknown",
        distance_m=[10, 10, 51],
        elevation_difference_m=0.0,
        depth_difference_m=0.0,
        observation_minutes=0,
    )
    kept, counts = match(f, o)
    assert len(kept) == 1 and counts == dict(quality=1, included=1, footprint=1)
