"""Paired tests of snow clocks on synthetic weather. No external inputs."""

import argparse
import json
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import xarray as xr

from stradacast import _core
from stradacast.config import Physics
from stradacast.physics import DIMS, STATE, parameters
from stradacast.products import classify
from tools.compare_solver import load
from tools.snow_references import LIMITS, OUT

REGIMES = (
    "cold",
    "accumulate",
    "thaw",
    "freeze",
    "contact",
    "trace",
    "dry",
    "treated",
    "sunbreak",
)
FIELDS = {"pavement": 0, "skin": 10, "snow": 7, "ice": 5}


@dataclass
class Case:
    initial: np.ndarray
    met: np.ndarray
    sun: np.ndarray
    material: np.ndarray
    actions: np.ndarray

    def segment(self, start, end, state):
        return Case(
            state,
            self.met[:, start : end + 1].copy(),
            self.sun[:, start * 12 : end * 12].copy(),
            self.material,
            self.actions[start * 60 : end * 60],
        )


def synthetic(regime, seed, n=64, hours=10):
    rng = np.random.default_rng([seed, REGIMES.index(regime)])
    x = np.zeros((n, 11))
    met = np.zeros((n, hours + 1, 11))
    mat = np.tile(parameters(Physics().asphalt, False, 60), (n, 1))
    mat[::4] = parameters(Physics().deck, True, 60)
    mat[:, 12] = rng.choice([0.15, 0.375, 1.05, 2.625], n)
    actions = np.zeros((hours * 60, 2))
    sun = rng.uniform(0, 1, (n, hours * 12))
    h = np.arange(hours + 1)
    air = rng.uniform(-2, 2, (n, 1)) + 0.5 * np.sin(h)
    t = rng.uniform(-1, 1, n)
    if regime in ("cold", "accumulate"):
        air -= 8
        t -= 7
        if regime == "cold":
            x[:, 7] = rng.uniform(0.5, 12, n)
        else:
            met[:, 1:, 5] = rng.uniform(0.05, 2, (n, hours))
    if regime in ("thaw", "treated"):
        t -= 2
        x[:, 7] = 10 ** rng.uniform(-2, 0.8, n)
        x[:, 5] = rng.uniform(0, 0.1, n)
        air += h - 2
        met[:, :, 6] = np.clip(140 * h - 180, 0, 760)
        met[:, :, 7] = met[:, :, 6] / 5
        met[:, 1:3, 5] = 0.5
        if regime == "treated":
            actions[30] = [0.01, 0.6]
            actions[120] = [0.004, 0.9]
    if regime == "freeze":
        air += 2 - 0.8 * h
        x[:, 4] = rng.uniform(0, 0.3, n)
        met[:, 1:4, 4] = 0.12
        met[:, 3:6, 5] = 0.25
    if regime in ("contact", "trace"):
        t = rng.uniform(0.1, 8, n)
        air += 1
        met[:, 1:7, 5] = 10 ** rng.uniform(
            -6 if regime == "trace" else -1, -2 if regime == "trace" else 0.3, (n, 6)
        )
        met[:, 4:, 6] = 300
    if regime == "sunbreak":
        # Deep insulating snow under light wind. Abrupt partial illumination
        # stresses the atmospheric exchange and surface melt calculation.
        t = rng.uniform(-6, -1, n)
        air -= 3
        sun[:] = np.tile(np.repeat([0.0, 1.0, 0.0, 1.0], 3), hours)
        x[:, 7] = rng.uniform(5.0, 20.0, n)
        x[:, 5] = rng.uniform(0.0, 10.0, n)
        met[:, :, 6] = rng.uniform(175, 500, (n, 1))
        met[:, :, 7] = 80.0
    if regime not in REGIMES:
        raise ValueError(regime)
    x[:, :4] = t[:, None] + np.linspace(0, 1, 4)
    x[:, 10] = t
    x[:, 9] = np.where(x[:, 7] > 0, 36000, 0)
    met[:, :, 0] = air
    met[:, :, 1] = 0.0039 * np.exp(0.07 * air) * rng.uniform(0.65, 1, (n, 1))
    met[:, :, 2] = rng.uniform(80000, 101000, (n, 1))
    met[:, :, 3] = rng.uniform(0.2, 8, (n, hours + 1))
    met[:, :, 8] = rng.uniform(235, 315, (n, 1))
    met[:, :, 9] = air - 1.0
    met[:, :, 10] = np.where(h < 3, 0.15, 1.0)
    if regime == "sunbreak":
        met[:, :, 3] = rng.uniform(0.5, 2, (n, 1))
        met[:, :, 8] = 225.0
        x[:, 10] = t - 6
    return Case(x, met, sun, mat, actions)


def solve(case, core, *, adaptive=False, dt=60, minutes=10, threads=4):
    state = case.initial.copy()
    h = case.met.shape[1] - 1
    actions = case.actions
    if dt != 60:
        actions = np.zeros((h * 3600 // dt, 2))
        active = np.flatnonzero(case.actions.any(axis=1))
        if np.any(active * 60 % dt):
            raise ValueError("Cannot preserve action times")
        actions[active * 60 // dt] = case.actions[active]
    out = np.empty((len(state), 49, h * 60 // minutes))
    kwargs = {"adaptive": True} if adaptive else {}
    start = perf_counter()
    ok = core.advance_fields(
        state,
        case.met,
        case.sun,
        case.material,
        actions,
        out,
        dt,
        minutes * 60 // dt,
        threads,
        **kwargs,
    )
    seconds = perf_counter() - start
    if not ok or not np.isfinite(out).all() or np.min(out[:, 4:10]) < 0:
        raise ValueError("Nonphysical result")
    return out, state, seconds


def flags(y):
    # Reuse the shipped classification precedence and thresholds.
    ds = xr.Dataset({name: (DIMS, y[:, i, None, :]) for i, name in enumerate(STATE)})
    road = classify(ds, np.ones(len(y), dtype=bool), frozenset({"state"}))
    return road.state.values[:, 0]


def assess(row):
    """Apply numerical limits per regime. Keep timing out of CI pass/fail."""
    changes = row["vs_control"]
    reference = row["vs_reference"]
    original = row["fixed"][5]
    failures = []
    for name in FIELDS:
        mean, tail, margin = (
            (0.02, 0.1, 0.01) if name in ("pavement", "skin") else (0.005, 0.05, 0.003)
        )
        if (
            changes[name][0] > mean
            or changes[name][1] > tail
            or reference[name][0] > original[name][0] + margin
        ):
            failures.append(name)
    if changes["state"] >= 0.005:
        failures.append("state")
    if (
        changes["last_snow"][1]
        or max(changes[k][2] for k in ("pavement", "skin")) > 0.5
    ):
        failures.append("review excursions")
    return failures


def difference(a, b):
    result = {}
    for name, k in FIELDS.items():
        err = np.abs(a[:, k] - b[:, k])
        result[name] = [
            float(v) for v in (err.mean(), np.quantile(err, 0.99), err.max())
        ]
    result["state"] = float(np.mean(flags(a) != flags(b)))
    result["subzero"] = float(np.mean((a[:, 0] < 0) != (b[:, 0] < 0)))
    result["process"] = float(np.mean(a[:, 29] != b[:, 29]))

    def last(y):
        return ((y[:, 7] >= 0.1) * np.arange(1, y.shape[2] + 1)).max(axis=1)

    shifts = np.abs(last(a) - last(b))
    result["last_snow"] = [int(shifts.max()), int((shifts > 1).sum())]
    return result


def check_split(case, core, adaptive, expected, terminal):
    end = case.met.shape[1] - 1
    mid = end // 2
    first, s, _ = solve(case.segment(0, mid, case.initial), core, adaptive=adaptive)
    second, final, _ = solve(case.segment(mid, end, s), core, adaptive=adaptive)
    for a, b in (
        (expected, np.concatenate([first, second], axis=2)),
        (terminal, final),
    ):
        np.testing.assert_array_equal(a.view("u8"), b.view("u8"))


def controls():
    return {limit: load(OUT / str(limit) / "_core.abi3.so") for limit in LIMITS}


def study(seed, candidate, repeats, columns):
    cores = controls()
    rows = {}
    for name in REGIMES:
        case = synthetic(name, seed, n=columns)
        ref = solve(case, cores[1])[0]
        uniform = solve(case, cores[1], dt=1)[0]
        base = solve(case, cores[5])[0]
        np.testing.assert_array_equal(solve(case, _core)[0].view("u8"), base.view("u8"))
        row = {
            "seed": seed,
            "columns": columns,
            "fixed": {},
            "uniform": difference(base, uniform),
            "reference_vs_uniform": difference(ref, uniform),
        }
        for k, core in cores.items():
            v = solve(case, core)[0]
            row["fixed"][k] = difference(v, ref)
        if candidate:
            v, state, _ = solve(case, _core, adaptive=True)
            check_split(case, _core, True, v, state)
            row["vs_control"] = difference(v, base)
            row["vs_reference"] = difference(v, ref)
            row["vs_uniform"] = difference(v, uniform)
            row["residuals"] = v[:, 26:29].max(axis=(0, 2)).tolist()
            if name in ("treated", "dry"):
                np.testing.assert_array_equal(v.view("u8"), base.view("u8"))
            row["timing"] = timing(case, repeats)
            row["review"] = assess(row)
        rows[name] = row
        print(json.dumps([name, row]), flush=True)
    return rows


def timing(case, repeats):
    times = [[], []]
    for j in range(repeats):
        for index in (j % 2, 1 - j % 2):
            times[index].append(solve(case, _core, adaptive=bool(index))[2])
    return times


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, default=57424)
    p.add_argument("--candidate", action="store_true")
    p.add_argument("--columns", type=int, default=64)
    p.add_argument("--repeats", type=int, default=7)
    args = p.parse_args()
    if min(args.columns, args.repeats) < 1 or args.seed < 0:
        p.error("Use positive columns, repeats and a nonnegative seed")
    results = study(args.seed, args.candidate, args.repeats, args.columns)
    if any(row.get("review") for row in results.values()):
        raise SystemExit("Inspect the reported snow clock exceptions")
