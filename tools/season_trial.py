"""Compare seasonal support and block resampling with the direct pair calculation."""

import json
import platform
import time

import numpy as np
import pandas as pd

from verification.coverage import coverage
from verification.scores import bootstrap


def direct(delta, site, times, repeats=2000):
    """Paired loss contrast with independent site and week resampling."""
    rng = np.random.default_rng(20261217)
    values = np.asarray(delta, float)
    weeks = pd.DatetimeIndex(times).tz_convert("UTC").floor("7D")
    _, a = np.unique(site, return_inverse=True)
    _, b = np.unique(weeks, return_inverse=True)
    na, nb = len(set(a)), len(set(b))
    if min(na, nb) < 2:
        return None
    estimates = []
    for _ in range(repeats):
        w = (
            np.bincount(rng.integers(na, size=na), minlength=na)[a]
            * np.bincount(rng.integers(nb, size=nb), minlength=nb)[b]
        )
        if w.sum():
            estimates.append(np.average(values, weights=w))
    return dict(
        mean=values.mean(),
        interval=np.quantile(estimates, [0.025, 0.975]).tolist(),
        resamples=len(estimates),
        sites=na,
        weeks=nb,
    )


def trial() -> dict:
    periods = [
        ("2024-12-01", "2025-03-01"),
        ("2025-06-01", "2025-09-01"),
        ("2025-12-01", "2026-03-01"),
    ]
    t = pd.DatetimeIndex([], tz="UTC")
    for start, end in periods:
        t = t.append(pd.date_range(start, end, freq="h", inclusive="left", tz="UTC"))
    n = 64
    rows = len(t) * n
    i = np.arange(rows)
    f = pd.DataFrame(dict(time=t.repeat(n), site=np.tile(np.arange(n), len(t))))
    # Deterministic gaps, a whole silent site and one inactive summer.
    eligible = (
        (i % 13 != 0)
        & (f.site != 0)
        & ~((f.site == 1) & f.time.dt.month.isin([6, 7, 8]))
    )
    o = f.loc[eligible].copy()
    o["reason"] = np.where(o.index % 17 == 0, "quality", "included")
    o["treatment"] = "untreated"
    start = time.perf_counter()
    report = coverage(f, o)
    elapsed = time.perf_counter() - start
    assert report["no_observation"] == rows - len(o)
    obs = o.loc[o.reason == "included"]
    assert report["included"] == len(obs)
    assert len(report["site_seasons"]) == n * len(periods)
    assert sum(r["calendar_hours"] for r in report["site_seasons"]) == rows
    assert sum(r["included_hours"] for r in report["site_seasons"]) == len(obs)
    loss = np.sin(obs.index.values / 1291.0) + obs.site.values / 128.0 - 0.2
    bench: dict = dict(
        reference="2442f828b7512c148174312cd1644708f0e4fe43",
        os=platform.system(),
        cpu=platform.machine(),
        source="Synthetic hourly pairs",
        periods=periods,
        sites=n,
        forecast_keys=rows,
        included=len(obs),
        no_observation=rows - len(o),
        rejected=len(o) - len(obs),
        coverage_seconds=elapsed,
        runs=[],
    )

    for version in ["before", "after", "after", "before"]:
        method = bootstrap if version == "after" else direct
        start = time.perf_counter()
        result = method(loss, obs.site, obs.time)
        elapsed = time.perf_counter() - start
        assert result is not None
        bench["runs"].append(dict(version=version, elapsed_s=elapsed, **result))
        ref = bench["runs"][0]
        assert all(result[k] == ref[k] for k in ["sites", "weeks", "resamples", "mean"])
        np.testing.assert_allclose(
            result["interval"], ref["interval"], rtol=0, atol=1e-12
        )
    return bench


if __name__ == "__main__":
    print(json.dumps(trial(), allow_nan=False, indent=2))
