"""Compare raw Balanced event probabilities for a single hourly issue.

Inputs are complete, aligned arrays in sample, physical, member, lead order.
Do not concatenate different issues in time. Counts are exact even at a gate.
"""

import numpy as np

from stradacast.products import FLAGS


def event_masks(temperature, conditions):
    """Use the published flags, including ice on mixed snow and ice roads."""
    if not np.isfinite(temperature).all() or conditions.dtype.kind != "u":
        raise ValueError("Require finite temperature and unsigned condition flags")
    if temperature.shape != conditions.shape:
        raise ValueError("Mismatched road axes")

    def flag(name):
        return (conditions & (1 << FLAGS.index(name))) != 0

    ice = flag("has_ice")
    return {
        "subzero": temperature < 0,
        "snow": flag("has_snow"),
        "ice": ice,
        "ice_or_frost": ice | flag("has_frost"),
    }


def compare(control, trial, reference):
    """Report absolute changes and errors in percentage points, not fractions."""
    for arr in (control, trial, reference):
        if (
            arr.dtype != bool
            or arr.ndim != 4
            or arr.shape != control.shape
            or not arr.size
        ):
            raise ValueError("Require matching nonempty four-dimensional event masks")
    paths = control.shape[1] * control.shape[2]
    base, candidate, fine = (x.sum(axis=(1, 2)) for x in (control, trial, reference))
    change = np.abs(candidate - base)
    run = np.zeros(len(change), dtype=int)
    longest = 0
    for above in (change * 100 > paths).T:
        run = (run + 1) * above
        longest = max(longest, int(run.max()))
    peak = int(change.max())
    row, lead = np.unravel_index(change.argmax(), change.shape)
    return {
        "cases": change.size,
        "paths": paths,
        "changed": int(np.count_nonzero(change)),
        "mean_pp": float(change.mean() * 100 / paths),
        "max_pp": peak * 100 / paths,
        "over_5pp": int(np.count_nonzero(change * 100 > 5 * paths)),
        "longest_over_1pp": longest,
        "base_error_pp": float(np.abs(base - fine).mean() * 100 / paths),
        "trial_error_pp": float(np.abs(candidate - fine).mean() * 100 / paths),
        "peak": {
            "row": int(row),
            "lead_hour": int(lead + 1),
            "counts": [int(x[row, lead]) for x in (base, candidate, fine)],
        }
        if peak
        else None,
    }


def failures(issues):
    """Evaluate one event over a nonempty group of issues of one system."""
    if not issues or len({x["paths"] for x in issues}) != 1:
        raise ValueError("Require issues with a common path count")
    reasons = []
    if any(x["over_5pp"] for x in issues):
        reasons.append("peak")
    if max(x["longest_over_1pp"] for x in issues) >= 3:
        reasons.append("persistence")
    extra = sum((x["trial_error_pp"] - x["base_error_pp"]) * x["cases"] for x in issues)
    if extra > 0.05 * sum(x["cases"] for x in issues):
        reasons.append("reference")
    return reasons
