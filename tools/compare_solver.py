"""Paired release-library comparisons on identical arrays, no disk I/O in timers."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from time import perf_counter

import numpy as np

from stradacast import _core
from stradacast.physics import Physics, parameters


def load(path: Path):
    """Load a trusted release build for the same Python ABI and platform."""
    if path.samefile(_core.__file__):
        raise ValueError("Use a distinct 2.0.0 extension")

    spec = spec_from_file_location("reference._core", path)
    if spec is None or spec.loader is None:
        raise ValueError("Expected a compiled extension")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cases():
    rng = np.random.default_rng(57424)
    n, h = 320, 18
    # Vary deck exchange and traffic independently of meteorology.
    mats = np.tile(parameters(Physics().asphalt, False, 60), (n, 1))
    mats[:, 12] = rng.choice([0.15, 0.375, 1.05, 2.625], n)
    mats[::7, 11] = 1.0
    sun = rng.uniform(0.0, 1.0, (n, h * 12))
    for kind, temp in [
        ("dry", 16),
        ("rain", 7),
        ("ice", -6),
        ("snow", -10),
        ("mixed", 1),
        ("maintenance", -2),
    ]:
        x = np.zeros((n, 11))
        x[:, :4] = temp + rng.uniform(-2.0, 2.0, (n, 4))
        x[:, -1] = x[:, 0]
        weather = np.broadcast_to(
            [temp, 0.001, 90000, 3, 0.0, 0.0, 100, 75, 300, temp, 1.0], (n, h + 1, 11)
        ).copy()
        weather *= rng.uniform(0.7, 1.3, weather.shape)
        weather[:, :, 0] += rng.uniform(-4, 4, (n, h + 1))
        acts = np.zeros((h * 60, 2))
        if kind == "rain":
            weather[:, :, 4] = 0.4
        if kind == "ice":
            x[:, 5] = 0.25
        if kind == "snow":
            weather[:, :, 5] = 0.2
            x[:, 7] = 0.3
        if kind in ("mixed", "maintenance"):
            x[:, -1] = np.minimum(0.0, x[:, 0])
            x[:, 4:8] = rng.uniform(0.0, 0.02, (n, 4))
            weather[:, ::3, 5] = 0.15
            weather[:, 1::3, 4] = 0.1
        if kind == "maintenance":
            acts[::60] = [0.005, 0.6]
        yield kind, (x, weather, sun, mats, acts, 60, 60)


def compare(label, case, ref, threads, repeats):
    x, met, sun, mat, actions, dt, stride = case
    timings = [[], []]

    def one(k):
        state = x.copy()
        out = np.empty((len(x), 49, len(actions) // stride))
        t = perf_counter()
        ok = (ref, _core)[k].advance_fields(
            state, met, sun, mat, actions, out, dt, stride, threads
        )
        timings[k].append(perf_counter() - t)
        if not ok:
            raise ValueError(label, k)
        return state, out

    reference = one(0)
    candidate = one(1)
    for a, b in zip(reference, candidate, strict=True):
        np.testing.assert_array_equal(a.view("u8"), b.view("u8"), err_msg=label)
    for i in range(repeats - 1):
        one(1 - i % 2)
        one(i % 2)
    t0, t1 = np.median(timings, axis=1)
    print(label, len(x), round(t0, 4), round(t1, 4), f"{t0 / t1:.3f}x", flush=True)


def check_restart(label, case, ref, threads, dt):
    """Check sub-hourly output across an hourly restart on both clock paths."""
    state, met, sun, mats, actions, _, _ = case
    n, hours = 32, met.shape[1] - 1
    mid = hours // 2
    count = 3600 // dt
    schedule = np.zeros((hours * count, 2))
    schedule[::count] = actions[::60]

    def advance(module, x, first, stop):
        out = np.empty((n, 49, (stop - first) * 4))
        ok = module.advance_fields(
            x,
            met[:n, first : stop + 1].copy(),
            sun[:n, first * 12 : stop * 12].copy(),
            mats[:n],
            schedule[first * count : stop * count],
            out,
            dt,
            count // 4,
            threads,
        )
        if not ok:
            raise ValueError(label, dt, first)
        return out.view("u8")

    uninterrupted = state[:n].copy()
    expected = advance(ref, uninterrupted, 0, hours)
    for before, after in ((ref, _core), (_core, ref)):
        x = state[:n].copy()
        left = advance(before, x, 0, mid)
        right = advance(after, x, mid, hours)
        np.testing.assert_array_equal(
            np.concatenate((left, right), axis=2), expected, err_msg=label
        )
        np.testing.assert_array_equal(
            x.view("u8"), uninterrupted.view("u8"), err_msg=label
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "reference",
        type=Path,
        help="Trusted v2.0.0 _core extension built on this platform",
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.threads < 1 or args.repeats < 1:
        parser.error("Require positive threads and repeats")
    ref = load(args.reference)
    print("case columns baseline_s candidate_s speedup")
    for label, case in cases():
        compare(label, case, ref, args.threads, args.repeats)
        for dt in (60, 25):
            check_restart(label, case, ref, args.threads, dt)
    print("All full-field and cross-version restart checks passed")
