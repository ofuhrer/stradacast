"""Independent offline scores. No imports into the forecast package."""

import hashlib

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from .coverage import coverage
from .installations import deployment_keys


def holdout(lineage: str) -> bool:
    return (
        int(hashlib.sha256(("protocol1/" + lineage).encode()).hexdigest(), 16) % 5 == 0
    )


def _screen(forecast: pd.DataFrame, observations: pd.DataFrame) -> pd.DataFrame:
    """One run, scenario and target. Inputs use previously reviewed mapping identifiers."""
    keys = ["site", "time"]
    frames = []
    for source in (forecast, observations):
        frame = source.copy()
        if not isinstance(frame.time.dtype, pd.DatetimeTZDtype):
            raise ValueError("Require aware valid times")
        frame["time"] = frame.time.dt.tz_convert("UTC")
        frames.append(frame)
    f, o = frames
    if any(frame[keys].isna().any().any() for frame in frames):
        raise ValueError("Missing site or valid time")
    if f.duplicated(keys).any():
        raise ValueError("Ambiguous forecast mapping")
    o["duplicate"] = o.duplicated(keys, keep=False)
    identities = deployment_keys(f, o)
    if "lineage" in o and "lineage" in f:
        identities.append("lineage")
    o = o.rename(columns={k: "observed_" + k for k in identities})
    data = o.merge(f, on=keys, how="left", validate="many_to_one", indicator=True)
    for name in identities:
        data["mapping_ok"] = data.mapping_ok.eq(True) & data["observed_" + name].eq(
            data[name]
        ).fillna(False)
    reasons = {
        "duplicate": data.duplicate,
        "unmapped": data["_merge"] != "both",
        "quality": ~data.quality_ok.eq(True),
        "physical_site": ~data.mapping_ok.eq(True),
        "treatment": ~data.treatment.isin(["treated", "untreated", "unknown"]),
        "footprint": ~data.distance_m.between(0, 50)
        | data.elevation_difference_m.abs().gt(10)
        | data.depth_difference_m.abs().gt(0.01),
        "interval": data.observation_minutes.ne(data.forecast_minutes)
        | data.observation_minutes.lt(0),
        "missing": data[
            [
                "distance_m",
                "elevation_difference_m",
                "depth_difference_m",
                "observed",
                "treatment",
            ]
        ]
        .isna()
        .any(axis=1)
        | ~np.isfinite(data.observed)
        | ~data.complete.eq(True),
    }
    data["reason"] = np.select(
        [s.fillna(True).to_numpy(dtype=bool) for s in reasons.values()],
        list(reasons),
        default="included",
    )
    return data


def match(
    forecast: pd.DataFrame, observations: pd.DataFrame
) -> tuple[pd.DataFrame, dict]:
    """Return eligible rows and the screening decision for each observation row."""
    return _included(_screen(forecast, observations))


def _included(data: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    kept = data.loc[data.reason.eq("included")].copy()
    return kept, data.reason.value_counts().to_dict()


def match_with_coverage(
    forecast: pd.DataFrame, observations: pd.DataFrame
) -> tuple[pd.DataFrame, dict, dict]:
    """Also count forecast keys which never received an observation."""
    data = _screen(forecast, observations)
    return (*_included(data), coverage(forecast, data))


def crps_losses(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Empirical CRPS per case, including the ensemble control."""
    m = x.shape[1]
    weights = 2 * np.arange(m) + 1 - m
    return np.abs(x - y[:, None]).mean(1) - np.sort(x, axis=1) @ weights / m**2


def continuous(values, truth):
    x = np.asarray(values, dtype=float)
    y = np.asarray(truth, dtype=float)
    if (
        x.ndim != 2
        or not x.size
        or y.shape != (len(x),)
        or not np.isfinite(x).all()
        or not np.isfinite(y).all()
    ):
        raise ValueError("Require complete sample by member values")
    m = x.shape[1]
    pred = x.mean(1)
    error = pred - y
    crps = crps_losses(x, y)
    lo, hi = np.quantile(x, [0.1, 0.9], axis=1)
    lower = (x < y[:, None]).sum(1)
    upper = (x <= y[:, None]).sum(1)
    rank = np.arange(m + 1)[None, :]
    counts = (
        ((rank >= lower[:, None]) & (rank <= upper[:, None]))
        / (1 + upper - lower)[:, None]
    ).sum(0)
    return dict(
        n=len(y),
        bias=error.mean(),
        mae=abs(error).mean(),
        rmse=np.sqrt(np.mean(error**2)),
        correlation=np.corrcoef(pred, y)[0, 1]
        if np.ptp(pred) > 0 and np.ptp(y) > 0
        else None,
        error_quantiles=np.quantile(error, [0.1, 0.5, 0.9]).tolist(),
        crps=crps.mean(),
        rms_spread=np.sqrt(np.mean(x.var(1))),
        coverage80=((lo <= y) & (y <= hi)).mean(),
        width80=(hi - lo).mean(),
        rank_histogram=counts.tolist(),
    )


def ratio(a, b):
    return float(a / b) if b else None


def events(p, truth, reference=None):
    p = np.asarray(p, float)
    y = np.asarray(truth)
    if (
        not p.size
        or p.shape != y.shape
        or p.ndim != 1
        or not ((p >= 0) & (p <= 1)).all()
        or not np.isin(y, [0, 1]).all()
    ):
        raise ValueError("Invalid probability or truth")
    y = y.astype(bool)
    n = len(p)
    pos = int(y.sum())
    flag = p >= 0.5
    h, m, f, c = [int(v.sum()) for v in (flag & y, ~flag & y, flag & ~y, ~flag & ~y)]
    random = (h + m) * (h + f) / n
    brier = np.mean((p - y) ** 2)
    bss = None
    if reference is not None:
        ref = np.broadcast_to(np.asarray(reference, float), p.shape)
        if not ((ref >= 0) & (ref <= 1)).all():
            raise ValueError("Invalid reference")
        score = np.mean((ref - y) ** 2)
        if score > 0:
            bss = 1 - brier / score
    bins = np.minimum((p * 10).astype(int), 9)
    reliability: list[dict] = []
    for i in range(10):
        ix = bins == i
        reliability.append(
            dict(
                n=int(ix.sum()),
                forecast=p[ix].mean() if ix.any() else None,
                observed=y[ix].mean() if ix.any() else None,
            )
        )
    auc = ratio(rankdata(p)[y].sum() - pos * (pos + 1) / 2, pos * (n - pos))
    order = np.argsort(-p)
    ends = np.flatnonzero(np.r_[np.diff(p[order]) != 0, True])
    hits = np.cumsum(y[order])[ends]
    curve = [
        dict(
            threshold=float(p[order[j]]),
            recall=ratio(a, pos),
            false_positive_rate=ratio(j + 1 - a, n - pos),
            precision=ratio(a, j + 1),
        )
        for j, a in zip(ends, hits, strict=True)
    ]
    return dict(
        n=n,
        positive=pos,
        confusion=[[c, f], [m, h]],
        pod=ratio(h, h + m),
        precision=ratio(h, h + f),
        recall=ratio(h, h + m),
        far=ratio(f, h + f),
        csi=ratio(h, h + m + f),
        ets=ratio(h - random, h + m + f - random),
        brier=brier,
        brier_skill=bss,
        auc=auc,
        reliability=reliability,
        sharpness=[b["n"] / n for b in reliability],
        roc_pr=curve,
    )


def timing(forecast, truth, step_minutes=60):
    """Single gap-free site trajectory. Indices are half-open."""

    def episodes(x):
        changes = np.diff(np.r_[0, np.asarray(x, int), 0])
        return list(
            zip(
                np.flatnonzero(changes == 1), np.flatnonzero(changes == -1), strict=True
            )
        )

    if len(forecast) != len(truth) or not np.isin([forecast, truth], [0, 1]).all():
        raise ValueError("Incomplete trajectory")
    pred = episodes(forecast)
    obs = episodes(truth)
    pairs = []
    i = j = 0
    while i < len(pred) and j < len(obs):
        a, b = pred[i]
        x, y = obs[j]
        if b <= x:
            i += 1
        elif y <= a:
            j += 1
        else:
            left = min(a, x) > 0
            right = max(b, y) < len(truth)
            pairs.append(
                dict(
                    onset=int(a - x) * step_minutes if left else None,
                    clearance=int(b - y) * step_minutes if right else None,
                    duration=int(b - a - y + x) * step_minutes
                    if left and right
                    else None,
                )
            )
            i += 1
            j += 1
    return dict(
        pairs=pairs, missed=len(obs) - len(pairs), false_events=len(pred) - len(pairs)
    )


def bootstrap(delta, site, times, repeats=2000):
    """Paired loss contrast with independent site and week resampling."""
    rng = np.random.default_rng(20261217)
    values = np.asarray(delta, float)
    weeks = pd.DatetimeIndex(times).tz_convert("UTC").floor("7D")
    lineages, a = np.unique(site, return_inverse=True)
    periods, b = np.unique(weeks.asi8, return_inverse=True)
    if values.ndim != 1 or values.shape != a.shape or values.shape != b.shape:
        raise ValueError("Require one site and time per loss")
    if not np.isfinite(values).all() or weeks.hasnans:
        raise ValueError("Require finite losses and valid times")
    na, nb = len(lineages), len(periods)
    if min(na, nb) < 2:
        return None
    # All pairs in the same lineage and week receive identical weights in
    # every draw. Store only occupied cells, preserving unequal case counts.
    cells, inverse, counts = np.unique(
        a * nb + b, return_inverse=True, return_counts=True
    )
    sums = np.bincount(inverse, weights=values)
    rows, cols = np.divmod(cells, nb)
    estimates = []
    for _ in range(repeats):
        w = (
            np.bincount(rng.integers(na, size=na), minlength=na)[rows]
            * np.bincount(rng.integers(nb, size=nb), minlength=nb)[cols]
        )
        total = (counts * w).sum()
        if total:
            estimates.append((sums * w).sum() / total)
    if not estimates:
        return None
    return dict(
        mean=values.mean(),
        interval=np.quantile(estimates, [0.025, 0.975]).tolist(),
        resamples=len(estimates),
        sites=na,
        weeks=nb,
    )
