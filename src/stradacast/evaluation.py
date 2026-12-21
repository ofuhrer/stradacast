"""Paired contrasts. One row per forecast case, never one per member."""

import numpy as np
import pandas as pd


def _crps(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Empirical CRPS per case, including the ensemble control."""
    m = x.shape[1]
    weights = 2 * np.arange(m) + 1 - m
    return np.abs(x - y[:, None]).mean(1) - np.sort(x, axis=1) @ weights / m**2


def _ratio(a, b):
    return float(a / b) if b else None


PRIMARY = ("mae", "crps", "brier")


def losses(members: np.ndarray, truth: np.ndarray, batch: int = 256) -> pd.DataFrame:
    """Keep only per-case summaries and tie bounds. Support deterministic references."""
    if batch < 1 or np.ndim(members) != 2:
        raise ValueError("Expected cases by members and positive batch size")
    y = np.asarray(truth, float)
    if y.ndim != 1 or not len(y) or len(members) != len(y) or not np.isfinite(y).all():
        raise ValueError("Invalid temperature pairs")
    m = len(members[0])
    parts = []
    for i in range(0, len(y), batch):
        obs = y[i : i + batch]
        x = np.asarray(members[i : i + batch], float)
        if not m or x.shape != (len(obs), m) or not np.isfinite(x).all():
            raise ValueError("Incomplete ensemble")
        e = x.mean(1) - obs
        p = (x < 0).mean(1)
        lo, hi = np.quantile(x, [0.1, 0.9], axis=1)
        parts.append(
            pd.DataFrame(
                dict(
                    bias=e,
                    mae=abs(e),
                    mse=e**2,
                    crps=_crps(x, obs),
                    brier=(p - (obs < 0)) ** 2,
                    pneg=p,
                    pzero=(x == 0).mean(1),
                    variance=x.var(1),
                    width80=hi - lo,
                    coverage80=(lo <= obs) & (obs <= hi),
                    interval80=hi
                    - lo
                    + 10 * (np.maximum(lo - obs, 0) + np.maximum(obs - hi, 0)),
                    below10=obs < lo,
                    above90=obs > hi,
                    left=(x < obs[:, None]).sum(1),
                    right=(x <= obs[:, None]).sum(1),
                )
            )
        )
    return pd.concat(parts, ignore_index=True)


def aggregate(d: pd.DataFrame) -> dict:
    """Case-weighted mean losses and ratio of RMS spread to RMSE."""
    out = d.drop(columns=["left", "right"]).mean().to_dict()
    out["rmse"] = np.sqrt(out.pop("mse"))
    out["rms_spread"] = np.sqrt(out.pop("variance"))
    out["spread_error"] = _ratio(out["rms_spread"], out["rmse"])
    return out


def ranks(d: pd.DataFrame, m: int) -> list[float]:
    """Fractional ties via a difference array in O(n + m) space."""
    if m < 1 or (d.left < 0).any() or (d.right > m).any() or (d.left > d.right).any():
        raise ValueError("Inconsistent rank bounds")
    a, b = d.left.to_numpy(), d.right.to_numpy() + 1
    weight = 1.0 / (b - a)
    edges = np.bincount(a, weight, minlength=m + 2) - np.bincount(
        b, weight, minlength=m + 2
    )
    return np.maximum(0, edges.cumsum()[:-1]).tolist()


def contrast(
    delta: np.ndarray,
    lineages: np.ndarray,
    blocks: np.ndarray,
    repeats: int = 2000,
    seed: int = 20261217,
) -> dict:
    """Crossed site x time resampling. Use common weights for every contrast."""
    values = np.asarray(delta, dtype=float)
    if (
        repeats < 1
        or values.ndim != 2
        or not values.size
        or not np.isfinite(values).all()
        or not len(values)
    ):
        raise ValueError("Require a finite loss matrix")

    def encode(v):
        ix, unique = pd.factorize(pd.Series(v), sort=True)
        if len(ix) != len(values) or (ix < 0).any():
            raise ValueError("Invalid cluster identifiers")
        return ix, len(unique)

    a, n = encode(lineages)
    b, m = encode(blocks)
    out = dict(sites=n, blocks=m, mean=values.mean(0), interval=None, draws=0)
    cells, inv, count = np.unique(a * m + b, return_inverse=True, return_counts=True)
    sums = np.zeros((len(cells), values.shape[1]))
    np.add.at(sums, inv, values)
    row, col = np.divmod(cells, m)
    for name, indices, size in [("site", row, n), ("block", col, m)]:
        weights = np.bincount(indices, count, minlength=size)
        totals = np.zeros((size, values.shape[1]))
        np.add.at(totals, indices, sums)
        out[name + "_equal"] = (totals / weights[:, None]).mean(0)
        if size > 1:
            omit = (totals.sum(0) - totals) / (len(values) - weights[:, None])
            out[name + "_omit"] = np.stack([omit.min(0), omit.max(0)], axis=1)
    if min(n, m) < 2:
        return out
    rng = np.random.default_rng(seed)
    draws = []
    for start in range(0, repeats, 64):
        k = min(repeats - start, 64)
        wa = rng.multinomial(n, np.full(n, 1 / n), k)
        wb = rng.multinomial(m, np.full(m, 1 / m), k)
        w = (wa[:, row] * wb[:, col]).astype(float)
        total = w @ count
        valid = total > 0
        draws.append((w[valid] @ sums) / total[valid, None])
    estimates = np.vstack(draws)
    out["draws"] = len(estimates)
    if len(estimates):
        out["interval"] = np.quantile(estimates, [0.025, 0.975], axis=0).T
    return out


def axis_effects(members: np.ndarray, truth: np.ndarray, axes: dict[str, int]) -> dict:
    """Main effects of a complete equally weighted factorial, not causal shares."""
    sizes = list(axes.values())
    y = np.asarray(truth, float)
    if (
        not sizes
        or any(type(n) is not int or n < 1 for n in sizes)
        or y.ndim != 1
        or not y.size
        or not np.isfinite(y).all()
        or np.shape(members) != (len(y), int(np.prod(sizes)))
    ):
        raise ValueError("Require a complete case by factorial ensemble matrix")
    marginal = {key: 0.0 for key in axes}
    omissions = {key: np.zeros(n) for key, n in axes.items() if n > 1}
    total = 0.0
    for i in range(0, len(y), 128):
        x = np.asarray(members[i : i + 128], float).reshape(-1, *sizes)
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite members")
        total += x.reshape(len(x), -1).var(1).sum()
        for j, key in enumerate(axes, 1):
            v = np.moveaxis(x, j, 1).reshape(len(x), x.shape[j], -1)
            marginal[key] += v.mean(2).var(1).sum()
            if key in omissions:
                f = (v < 0).mean(2)
                p = (f.sum(1, keepdims=True) - f) / (f.shape[1] - 1)
                omissions[key] += ((p - (y[i : i + len(x), None] < 0)) ** 2).sum(0)
    return dict(
        total_variance=total / len(y),
        main_variance={k: v / len(y) for k, v in marginal.items()},
        interaction_variance=max(0.0, total - sum(marginal.values())) / len(y),
        omission_brier_ranges={
            k: [v.min() / len(y), v.max() / len(y)] for k, v in omissions.items()
        },
    )


def distribution(members: np.ndarray, truth: np.ndarray) -> dict:
    """Quantile scores, fractional ranks and subzero calibration on complete cases."""
    y = np.asarray(truth, float)
    d = losses(members, y)
    p = d.pneg.to_numpy()
    bins = np.minimum((10 * p).astype(int), 9)
    reliability = []
    for i in range(10):
        mask = bins == i
        n = int(mask.sum())
        reliability.append(
            dict(
                lower=i / 10,
                upper=(i + 1) / 10,
                cases=n,
                predicted=float(p[mask].mean()) if n else None,
                observed=float((y[mask] < 0).mean()) if n else None,
            )
        )
    levels = np.array([0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95])
    total = np.zeros(len(levels))
    for i in range(0, len(y), 256):
        error = y[i : i + 256] - np.quantile(members[i : i + 256], levels, axis=1)
        total += np.sum(error * (levels[:, None] - (error < 0)), axis=1)
    return dict(
        cases=len(y),
        events=int((y < 0).sum()),
        scores=aggregate(d),
        pinball={str(k): float(v) for k, v in zip(levels, total / len(y), strict=True)},
        reliability=reliability,
        rank_histogram=ranks(d, members.shape[1]),
    )


def paired(
    members: np.ndarray,
    reference: np.ndarray,
    truth: np.ndarray,
    lineages: np.ndarray,
    blocks: np.ndarray,
    *,
    repeats: int = 2000,
    seed: int = 20261217,
) -> dict:
    """Compare aligned cases with a possibly different number of reference members."""

    def matrix(values):
        x = np.asarray(values)
        if x.ndim not in (2, 3) or not x.size:
            raise ValueError(
                "Require case by path or case by physical draw by weather member"
            )
        return x.reshape(len(x), -1)

    trial, baseline = map(matrix, (members, reference))
    metrics = list(PRIMARY)
    diff = losses(trial, truth)[metrics] - losses(baseline, truth)[metrics]
    result = contrast(diff.to_numpy(), lineages, blocks, repeats, seed)
    return dict(
        cases=len(diff),
        members=trial.shape[1],
        reference_members=baseline.shape[1],
        metrics=metrics,
        seed=seed,
        **{
            name: v.tolist() if isinstance(v, np.ndarray) else v
            for name, v in result.items()
        },
    )
