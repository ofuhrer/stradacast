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
    blind = json.loads((tmp_path / "selected/cohort.json").read_text())["coverage"]
    assert blind["forecast_keys"] == 1
    assert [row["site"] for row in blind["site_seasons"]] == ["a"]
    assert "included" not in blind["site_seasons"][0]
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


def test_temperature_scores_with_unequal_spread_and_ties():
    # Member means 0, 4, 1 give errors -1, 2, 0. CRPS per case is 0.5, 1, 0.
    scores = continuous([[-1, 1], [6, 2], [1, 1]], [1, 2, 1])
    assert scores["n"] == 3
    assert scores["bias"] == pytest.approx(1 / 3)
    assert scores["mae"] == 1
    assert scores["rmse"] == pytest.approx(np.sqrt(5 / 3))
    assert scores["correlation"] == pytest.approx(7 / np.sqrt(52))
    assert scores["error_quantiles"] == pytest.approx([-0.8, 0, 1.6])
    assert scores["crps"] == 0.5
    assert scores["rms_spread"] == pytest.approx(np.sqrt(5 / 3))
    assert scores["coverage80"] == pytest.approx(1 / 3)
    assert scores["width80"] == pytest.approx(1.6)
    assert scores["rank_histogram"] == pytest.approx([5 / 6, 4 / 3, 5 / 6])
    fixed = continuous([[1], [1]], [1, 3])
    assert fixed["correlation"] is None
    assert fixed["rms_spread"] == fixed["width80"] == 0
    assert fixed["crps"] == fixed["mae"] == 1


def test_scores_for_misses_false_alarms_and_tied_thresholds():
    e = events([0.1, 0.4, 0.5, 0.5, 0.8, 1], [0, 1, 0, 1, 0, 1], 0.5)
    assert e["confusion"] == [[1, 2], [1, 2]]
    assert e["pod"] == e["recall"] == 2 / 3
    assert e["precision"] == e["far"] == 0.5
    assert e["csi"] == 2 / 5
    assert e["ets"] == 0
    assert e["brier"] == pytest.approx(1.51 / 6)
    assert e["brier_skill"] == pytest.approx(-1 / 150)
    # Of nine positive-negative pairs, five win and one ties.
    assert e["auc"] == pytest.approx(5.5 / 9)
    assert e["reliability"][5] == dict(n=2, forecast=0.5, observed=0.5)
    assert e["reliability"][0] == dict(n=0, forecast=None, observed=None)
    assert e["reliability"][9] == dict(n=1, forecast=1, observed=1)
    assert e["sharpness"] == pytest.approx(np.array([0, 1, 0, 0, 1, 2, 0, 0, 1, 1]) / 6)
    points = e["roc_pr"]
    assert [r["threshold"] for r in points] == [1, 0.8, 0.5, 0.4, 0.1]
    assert [r["recall"] for r in points] == [1 / 3, 1 / 3, 2 / 3, 1, 1]
    assert [r["precision"] for r in points] == [1, 0.5, 0.5, 0.6, 0.5]
    assert [r["false_positive_rate"] for r in points] == [0, 1 / 3, 2 / 3, 2 / 3, 1]
    dry = events([0, 0], [0, 0], 0)
    assert dry["brier"] == 0
    for key in (
        "pod",
        "precision",
        "recall",
        "far",
        "csi",
        "ets",
        "auc",
        "brier_skill",
    ):
        assert dry[key] is None


def test_event_edges_and_non_hourly_duration():
    # Forecast starts one step early and ends one step late.
    e = timing([0, 1, 1, 1, 0], [0, 0, 1, 0, 0], step_minutes=15)
    assert e["pairs"] == [dict(onset=-15, clearance=15, duration=30)]
    for predicted, observed in [([0, 1], [1, 0]), ([1, 0], [0, 1])]:
        assert timing(predicted, observed) == dict(pairs=[], missed=1, false_events=1)
    assert timing([1, 1, 0], [0, 1, 0])["pairs"] == [
        dict(onset=None, clearance=0, duration=None)
    ]
    assert timing([0, 1, 1], [0, 1, 0])["pairs"] == [
        dict(onset=0, clearance=None, duration=None)
    ]


def test_block_bootstrap_preserves_pair_weights_and_empty_draws():
    # Three occupied diagonal cells, with unequal numbers of pairs. A draw
    # can have no intersection between sampled sites and sampled weeks.
    a = np.array([0, 0, 0, 1, 2, 2])
    site = np.array(["first", "middle", "third"])[a]
    time = pd.to_datetime(
        [
            "2024-12-04 19:00",
            "2024-12-04 20:00",
            "2024-12-04 21:00",
            "2024-12-12 08:00",
            "2024-12-18 19:00",
            "2024-12-19 11:00",
        ]
    ).tz_localize("America/New_York")
    losses = np.array([-1.0, 4.0, 5.0, -7.0, 3.0, 6.0])
    rng = np.random.default_rng(20261217)
    expected = []
    for _ in range(2000):
        sites = rng.integers(3, size=3)
        weeks = rng.integers(3, size=3)
        weight = np.array([(sites == i).sum() * (weeks == i).sum() for i in a])
        if weight.sum():
            expected.append(np.repeat(losses, weight).mean())
    result = bootstrap(losses, site, time)
    assert result["resamples"] == len(expected) < 2000
    assert result["sites"] == result["weeks"] == 3
    assert result["mean"] == pytest.approx(losses.mean())
    np.testing.assert_allclose(
        result["interval"], np.quantile(expected, [0.025, 0.975]), atol=1e-14, rtol=0
    )
    assert bootstrap(losses, site, time, repeats=0) is None
    assert bootstrap(losses, site, time[:1].repeat(len(time))) is None
    with pytest.raises(ValueError, match="one site"):
        bootstrap(losses, site[:-1], time)
    with pytest.raises(ValueError, match="finite"):
        bootstrap([np.nan, *losses[1:]], site, time)


def test_distributional_baseline(tmp_path):
    """A 0 °C ensemble mean hides a 50% subzero probability."""
    from verification.cohort import persistence
    from verification.report import report

    f = pd.DataFrame(
        dict(
            time=pd.to_datetime(["2025-01-01", "2025-01-10", "2025-01-11"], utc=True),
            site=["A", "B", "B"],
            forecast_minutes=0,
            complete=True,
            m0=[-1.0, 1.0, 1.0],
            m1=[-1.0, 1.0, 1.0],
            baseline=0.0,
            baseline_m0=-2.0,
            baseline_m1=[2.0, 2.0, np.nan],
            baseline_members=2,
            baseline_name="synthetic ensemble",
        )
    )
    o = f[["site", "time"]].assign(
        observed=[-1.0, 1.0, 1.0],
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
    result = report(f, o, tmp_path / "full", "paired", 2)
    assert result["inclusion"] == {"included": 2, "missing": 1}
    assert result["comparator_members"] == 2
    g = result["scores"]["untreated / all"]
    assert g["baseline"]["crps"] == 1.0
    assert g["baseline_subzero"]["brier"] == 0.25
    assert g["subzero"]["brier_skill"] == 1.0
    for metric, delta in (("mae", -1.0), ("brier", -0.25), ("crps", -1.0)):
        assert g[f"paired_{metric}_delta"]["interval"] == [delta, delta]
    assert (
        report(
            f.iloc[:2].drop(columns=["baseline_m0", "baseline_m1", "baseline_members"]),
            o.iloc[:2],
            tmp_path / "mean",
            "scalar",
            2,
        )["scores"]["untreated / all"]["baseline_subzero"]["brier"]
        == 0.5
    )
    for data in (
        f.drop(columns="baseline_m0"),
        f.drop(columns="baseline_members"),
        f.assign(baseline_members=1),
        f.drop(columns=["baseline_m0", "baseline_m1"]),
    ):
        with pytest.raises(ValueError, match="complete declared"):
            report(data, o, tmp_path / "unsupported", "incomplete", 2)
    with pytest.raises(ValueError, match="Baseline mean"):
        report(f.assign(baseline=1), o, tmp_path / "mismatch", "mismatch", 2)
    with pytest.raises(ValueError, match="separately"):
        report(f, o, tmp_path / "duplicate", "two", 2, reference=f)
    with pytest.raises(ValueError, match="separately"):
        persistence(f, pd.DataFrame())


def test_control_sensitivity():
    from verification.sensitivity import _accumulate, _finish

    base = np.array([[[-1.0, 0.0], [1.0, 0.0]], [[2.0, 2.0], [2.0, 2.0]]])
    sums = {}
    for block in np.split(base, 2):
        _accumulate(sums, block, block[:, :1])
    result = _finish(sums)
    assert result["sample_times"] == 4
    assert result["mean_delta_K"] == -0.25
    assert result["mean_absolute_delta_K"] == 0.25
    assert result["max_absolute_delta_K"] == 1.0
    assert result["changed_subzero_probabilities"] == 1
    assert result["mean_absolute_subzero_probability_delta"] == 0.125
    with pytest.raises(ValueError, match="complete"):
        _accumulate({}, base, base[:, :, :1])
    with pytest.raises(ValueError, match="complete"):
        _accumulate({}, base, base * np.nan)


def test_availability_before_observations(tmp_path, monkeypatch):
    import json
    import sys

    from verification import cohort
    from verification.report import report

    start = pd.Timestamp("2025-01-01T00Z")
    frame = pd.DataFrame(
        dict(
            site=["a", "b", "c", "d"],
            lineage="A",
            run_id=["a", "b", "c", "d"],
            model="ch1",
            forecast_minutes=0,
            init_time=start,
            issue_time=None,
            time=start + pd.to_timedelta([60, 60, 60, 30], unit="min"),
            lead_hours=[1, 1, 1, 0.5],
            m0=2.0,
            baseline=1.0,
            complete=True,
        )
    )
    ledger = pd.DataFrame(
        dict(
            run_id=["a", "b", "d"],
            issue_time=start + pd.to_timedelta([30, 31, 10], unit="min"),
        )
    )
    monkeypatch.chdir(tmp_path)
    frame.to_parquet("forecasts")
    ledger.to_parquet("issues")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cohort",
            "forecasts",
            "selected",
            "--winter",
            "2026",
            "--summer",
            "2025",
            "--issues",
            "issues",
            "--cutoff-minutes",
            "30",
        ],
    )
    cohort.main()
    audit = json.loads((tmp_path / "selected/cohort.json").read_text())
    assert audit["availability"] == {
        "eligible": 1,
        "already_valid": 1,
        "missing_issue": 1,
        "late_issue": 1,
    }
    assert audit["cutoff_minutes"] == 30 and "issues" in audit["sources"]
    assert pd.read_parquet("selected/keys.parquet").site.tolist() == ["a"]
    f = pd.read_parquet("selected/forecast.parquet")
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
    other = f.assign(run_id="other", issue_time=start + pd.Timedelta(minutes=15))
    scores = report(f, o, tmp_path / "scores", "availability", 1, reference=other)
    assert scores["cutoff_minutes"] == 30
    assert scores["inclusion"] == {"included": 1}
    for invalid in [
        other.drop(columns="cutoff_minutes"),
        other.assign(cutoff_minutes=31),
    ]:
        with pytest.raises(ValueError, match="common issue cutoff"):
            report(f, o, tmp_path / "late", "invalid", 1, reference=invalid)
    with pytest.raises(ValueError, match="violate"):
        report(
            f,
            o,
            tmp_path / "late",
            "invalid",
            1,
            reference=other.assign(issue_time=start + pd.Timedelta(minutes=31)),
        )
    with pytest.raises(ValueError, match="before initialization"):
        cohort.select_available(
            f.assign(issue_time=start - pd.Timedelta(seconds=1)), 30
        )
    with pytest.raises(ValueError, match="Conflicting times"):
        cohort.select_available(pd.concat([f, other.assign(run_id="a")]), 30)
    with pytest.raises(ValueError, match="timezone-aware"):
        cohort.select_available(f.assign(issue_time=start.tz_localize(None)), 30)
    with pytest.raises(ValueError, match="nonnegative"):
        cohort.select_available(f, -1)
