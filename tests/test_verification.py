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


def test_holdout_years_and_relabelling():
    from verification.cohort import FOLDS, split, validate_fold

    frame = pd.DataFrame(
        dict(
            site=["a", "h"] * 5,
            lineage=["A", "H"] * 5,
            time=pd.to_datetime(
                ["2024-12-01", "2025-06-01", "2025-12-01", "2026-03-01", "2026-12-01"],
                utc=True,
            ).repeat(2),
        )
    )
    data = split(frame, 2026, 2025)
    assert (
        data.fold.to_list()
        == ["development", "site", "period", "intersection", "period", "intersection"]
        + ["outside"] * 4
    )
    for fold in FOLDS:
        validate_fold(data.loc[data.fold == fold], fold)
    with pytest.raises(ValueError, match="reserved"):
        validate_fold(data.assign(fold="development"), "development")
    with pytest.raises(ValueError, match="lineage"):
        split(
            pd.concat(
                [
                    frame,
                    frame.iloc[:1].assign(
                        lineage="H", time=pd.Timestamp("2021-01-01", tz="UTC")
                    ),
                ]
            ),
            2026,
            2025,
        )
    with pytest.raises(ValueError, match="reserved"):
        split(frame.assign(reserved_site=False), 2026, 2025)


def test_issue_time_persistence():
    from verification.cohort import persistence

    t = pd.Timestamp("2025-01-01", tz="UTC")
    f = pd.DataFrame(
        dict(
            site=["a", "a", "b"],
            lineage=["A", "A", "B"],
            init_time=t,
            issue_time=t + pd.to_timedelta([35, 20, 30], unit="m"),
            time=t + pd.to_timedelta([2, 1, 1], unit="h"),
            complete=True,
        )
    )
    h = pd.DataFrame(
        dict(
            site="a",
            lineage=["A"] * 6 + ["Z"],
            observed=[1, 2, 3, 4, 5, 6, 7],
            time=t + pd.to_timedelta([5, 10, 15, 25, 26, 26, 19], unit="m"),
            available_time=t + pd.to_timedelta([18, 11, 35, 26, 26, 27, 20], unit="m"),
            quality_ok=[True, True, True, False, True, True, True],
            mapping_ok=True,
            observation_minutes=0,
            distance_m=0,
            elevation_difference_m=0,
            depth_difference_m=0,
        )
    )
    # Late older arrival, delayed valid observation, QC failure, duplicate and moved station.
    result = persistence(f, h)
    np.testing.assert_allclose(result.baseline, [3, 2, np.nan])
    assert result.complete.tolist() == [True, True, False]
    assert not persistence(f, h.assign(quality_ok=False)).complete.any()
    with pytest.raises(ValueError, match="aware"):
        persistence(f.assign(issue_time=None), h)
    with pytest.raises(ValueError, match="Issue"):
        persistence(f.assign(issue_time=f.time), h)
    with pytest.raises(ValueError, match="before measurement"):
        persistence(f, h.assign(available_time=t))


def test_independent_condition_targets_and_censored_gaps(tmp_path):
    from verification.report import report

    n = 9
    t = pd.date_range("2025-01-01", periods=n, tz="UTC", freq="h")
    f = pd.DataFrame(
        dict(
            site="a",
            time=t,
            complete=True,
            forecast_minutes=0,
            run_id=["first"] * 7 + ["second"] * 2,
            baseline=1.0,
            m0=-1.0,
            p_ice=[0, 0, 1, 1, 0, 0, 1, 1, 0],
            p_wet_subzero=0.5,
            p_snow=0,
        )
    )
    o = f[["site", "time"]].assign(
        observed=-1.0,
        quality_ok=True,
        mapping_ok=True,
        distance_m=0,
        elevation_difference_m=0,
        depth_difference_m=0,
        observation_minutes=0,
        treatment="untreated",
        lat=47,
        lon=8,
        observed_ice=[0, 1, 1, 0, 0, -99, 1, 1, 0],
        observed_ice_ok=True,
    )
    scores = report(f, o, tmp_path, "synthetic", 1)
    assert set(scores["conditions"]) == {"ice"}
    ice = scores["conditions"]["ice"]
    assert ice["inclusion"] == {"included": 8, "quality": 1}
    g = ice["groups"]["untreated"]
    assert g["positive"] == 4 and g["timing"]["segments"] == 3
    assert g["timing"]["matched"] == 3 and g["timing"]["duration"]["n"] == 1
    assert g["timing"]["onset"] == dict(n=1, bias_minutes=60, mae_minutes=60)
    assert g["threshold"]["brier"] == 0.25 and g["paired_threshold"]["brier_skill"] == 0
    assert scores["scores"]["untreated / all"]["subzero"]["positive"] == 9
    with pytest.raises(ValueError, match="explicit"):
        report(f, o.drop(columns=["observed_ice_ok"]), tmp_path, "synthetic", 1)


def test_lineage_and_missing_footprint():
    frame = pd.DataFrame(
        dict(site=list("abc"), time=pd.date_range("2026-01-01", periods=3, tz="UTC"))
    )
    f = frame.assign(complete=True, forecast_minutes=0, lineage="A")
    o = frame.assign(
        observed=0.0,
        lineage=["B", "A", "A"],
        quality_ok=True,
        mapping_ok=True,
        treatment=["treated", "unknown", "missing"],
        distance_m=[1, -1, 10],
        elevation_difference_m=0,
        depth_difference_m=0,
        observation_minutes=0,
    )
    valid, counts = match(f, o)
    assert valid.empty and counts == dict(physical_site=1, footprint=1, treatment=1)


def test_paired_model_revisions(tmp_path):
    from verification.cohort import split
    from verification.report import report

    times = pd.date_range("2024-12-01", periods=3, tz="UTC", freq="h")
    f = split(
        pd.DataFrame(
            dict(
                site="s1",
                lineage="A",
                time=times,
                model="ch1",
                lead_hours=[1, 2, 3],
                init_time=times[0] - pd.Timedelta(hours=1),
                forecast_minutes=0,
                complete=True,
                run_id="b",
                baseline=5.0,
                m0=-1.0,
                m1=1.0,
                structure="bridge",
                elevation_m=1600,
                sky_view=0.5,
            )
        ),
        2026,
        2025,
    )
    o = f[["site", "time"]].assign(
        observed=0.0,
        quality_ok=True,
        mapping_ok=True,
        distance_m=0,
        elevation_difference_m=0,
        depth_difference_m=0,
        observation_minutes=0,
        treatment="untreated",
        lat=47,
        lon=8,
    )
    ref = f.iloc[:2].assign(run_id="a", m0=-2.0, m1=2.0)
    r = report(f, o, tmp_path, "paired", 2, reference=ref)
    assert r["inclusion"] == dict(missing=1, included=2)
    g = r["scores"]["untreated / all"]
    assert r["comparison_runs"] == ["a"]
    assert g["baseline"]["crps"] == 1.0 and g["temperature"]["crps"] == 0.5
    assert g["subzero"]["brier_skill"] == 0.0
    assert g["strata"]["structure"]["bridge"]["n"] == 2
    assert len(g["cases"]) == 2
    assert not report(
        f,
        o,
        tmp_path / "other",
        "different cycle",
        2,
        reference=ref.assign(init_time=times[0]),
    )["scores"]
    with pytest.raises(ValueError, match="cohort"):
        report(f, o.assign(site="held"), tmp_path, "mixed", 2)


def test_private_workflow_cli(monkeypatch, tmp_path):
    import json
    import sys

    from verification import cohort, report

    t = pd.Timestamp("2025-01-01", tz="UTC")
    f = pd.DataFrame(
        dict(
            site=["a", "h"],
            lineage=["A", "H"],
            forecast_minutes=0,
            time=t + pd.Timedelta(hours=1),
            issue_time=None,
            complete=True,
            init_time=t,
            run_id="run1",
            m0=-2.0,
            baseline=1.0,
        )
    )
    f.to_parquet(tmp_path / "f")
    pd.DataFrame(
        dict(run_id=["run1"], issue_time=[t + pd.Timedelta(minutes=40)])
    ).to_parquet(tmp_path / "i")
    o = pd.DataFrame(
        dict(
            site=["a"],
            lineage=["A"],
            time=t,
            observed=3.0,
            quality_ok=True,
            mapping_ok=True,
            treatment="untreated",
            observation_minutes=0,
            distance_m=0,
            elevation_difference_m=0,
            depth_difference_m=0,
            lat=47.0,
            lon=8.0,
            available_time=t + pd.Timedelta(minutes=15),
        )
    )
    o.to_parquet(tmp_path / "h")
    target = o.drop(columns=["available_time"]).assign(
        time=t + pd.Timedelta(hours=1), observed=0.0
    )
    target.to_parquet(tmp_path / "o")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cohort",
            "f",
            "selected",
            "--winter",
            "2026",
            "--summer",
            "2025",
            "--history",
            "h",
            "--issues",
            "i",
        ],
    )
    cohort.main()
    assert pd.read_parquet("selected/keys.parquet").site.tolist() == ["a"]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "report",
            "result",
            "--observations",
            "o",
            "--forecasts",
            "selected/forecast.parquet",
            "--members",
            "1",
            "--label",
            "test",
        ],
    )
    report.main()
    data = json.loads((tmp_path / "result/scores.json").read_text())
    assert data["scores"]["untreated / all"]["baseline"]["mae"] == 3.0
    assert (
        set(data["sources"]) == {"forecast", "observations"}
        and data["fold"] == "development"
    )
