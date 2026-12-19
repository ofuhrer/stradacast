"""Seasonal support counts keys independently of the number of observation rows."""

import json

import pandas as pd
import pytest

from verification.cohort import split
from verification.coverage import coverage
from verification.report import report
from verification.scores import match_with_coverage


def forecasts():
    time = pd.to_datetime(
        [
            "2023-11-30 23:00",
            "2023-12-01 00:00",
            "2023-12-01 00:15",
            "2024-02-29 23:00",
            "2024-06-01 00:00",
            "2024-06-01 01:00",
            "2024-06-01 02:00",
            "2024-06-01 03:00",
            "2024-06-01 04:00",
        ],
        utc=True,
    )
    return pd.DataFrame(
        dict(
            site=["A"] * 8 + ["B"],
            time=time,
            m0=1.0,
            baseline=0.0,
            complete=True,
            forecast_minutes=0,
            p_ice=0.25,
        )
    )


def observations(frame):
    return frame[["site", "time"]].assign(
        observed=1.0,
        observation_minutes=0,
        quality_ok=True,
        mapping_ok=True,
        treatment="untreated",
        distance_m=0.0,
        elevation_difference_m=0.0,
        depth_difference_m=0.0,
        lat=47.0,
        lon=8.0,
        observed_ice=0,
        observed_ice_ok=True,
    )


def test_forecast_and_observation_denominators(tmp_path):
    f = forecasts()
    o = observations(f.iloc[[0, 1, 2, 3, 4, 5, 5, 6, 7]]).reset_index(drop=True)
    o.loc[3, "quality_ok"] = False
    o.loc[1, "observed_ice_ok"] = False
    o.loc[8, "observed_ice_ok"] = False
    o.loc[4, "treatment"] = "unknown"
    o.loc[7, "treatment"] = "treated"
    o.loc[8, "distance_m"] = 51
    o["time"] = o.time.dt.tz_convert("Europe/Zurich")
    result = report(f, o, tmp_path, "synthetic", 1)
    counts = result["inclusion"]
    assert counts == dict(included=5, duplicate=2, quality=1, footprint=1)
    support = result["coverage"]
    assert support["forecast_keys"] == 9
    assert (support["included"], support["no_observation"], support["rejected"]) == (
        5,
        1,
        3,
    )
    assert support["reasons"] == dict(
        included=5, duplicate=1, quality=1, footprint=1, no_observation=1
    )
    rows = support["site_seasons"]
    assert len(rows) == 6
    autumn, winter, summer = rows[:3]
    assert (autumn["season"], autumn["year"], autumn["included"]) == ("SON", 2023, 1)
    assert (winter["season"], winter["year"], winter["calendar_hours"]) == (
        "DJF",
        2024,
        91 * 24,
    )
    assert (
        winter["forecast_keys"],
        winter["forecast_hours"],
        winter["included"],
        winter["included_hours"],
    ) == (3, 2, 2, 1)
    assert summer["treatment"] == dict(unknown=1, treated=1)
    assert summer["calendar_hours"] == 92 * 24
    assert [r["forecast_keys"] for r in rows[3:]] == [0, 0, 1]
    assert rows[-1]["no_observation"] == 1
    assert all(
        r["included"] + r["no_observation"] + r["rejected"] == r["forecast_keys"]
        for r in rows
    )
    ice = result["conditions"]["ice"]["coverage"]
    assert ice["reasons"]["quality"] == 2
    assert ice["site_seasons"][1]["included_hours"] == 1
    assert json.loads((tmp_path / "scores.json").read_text())["coverage"] == support


def test_blind_coverage_includes_absent_reserved_season():
    f = forecasts().iloc[1:4].assign(lineage="A")
    fold = split(f, 2024, 2024)
    assert fold.fold.eq("period").all()
    blind = coverage(
        fold[["site", "time", "fold", "reserved_winter", "reserved_summer"]]
    )
    assert "included" not in blind
    a, b = blind["site_seasons"]
    assert "included" not in a
    assert (b["season"], b["year"], b["forecast_keys"]) == ("JJA", 2024, 0)
    assert a["forecast_keys"] == 3
    with pytest.raises(ValueError, match="Ambiguous"):
        coverage(pd.concat([fold, fold]))
    with pytest.raises(ValueError, match="timezone"):
        coverage(f.assign(time=f.time.dt.tz_localize(None)))


def test_no_observations_and_unmapped_rows(tmp_path):
    f = forecasts()
    o = observations(f).iloc[:0]
    data = report(f, o, tmp_path, "empty", 1)
    assert data["inclusion"] == {} and data["scores"] == {}
    for counts in (data["coverage"], data["conditions"]["ice"]["coverage"]):
        assert counts["no_observation"] == 9
        assert counts["rejected"] == counts["included"] == 0
    _, rows, keys = match_with_coverage(
        f, observations(f.iloc[:1]).assign(site="outside")
    )
    assert rows == dict(unmapped=1)
    assert keys["reasons"] == dict(no_observation=9)


@pytest.mark.parametrize("year,hours", [(2024, 2184), (2025, 2160)])
def test_complete_winter_covers_calendar_once(year, hours):
    dates = pd.date_range(
        f"{year - 1}-12-01", f"{year}-03-01", tz="UTC", freq="h", inclusive="left"
    )
    f = pd.DataFrame(dict(site="A", time=dates, complete=True, forecast_minutes=0))
    _, _, keys = match_with_coverage(f, observations(f))
    (row,) = keys["site_seasons"]
    assert (
        row["included_hours"] == row["forecast_hours"] == row["calendar_hours"] == hours
    )
