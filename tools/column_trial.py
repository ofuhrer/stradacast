"""Compare a trusted earlier native build with the installed solver on synthetic roads."""

import argparse
import hashlib
import importlib.util
import json
import platform
import time
from pathlib import Path

import numpy as np

from stradacast import _core
from stradacast.config import Physics
from stradacast.physics import OUTPUT, STATE, parameters

REFERENCE = "70f86e997225dba977151a5834a69d22cab61408"


def reference(path: Path):
    spec = importlib.util.spec_from_file_location("baseline._core", path)
    if spec is None or spec.loader is None:
        raise ValueError("Expected a compiled Python extension")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if (
        module.MODEL_VERSION != _core.MODEL_VERSION
        or module.STATE_VERSION != _core.STATE_VERSION
    ):
        raise ValueError("Incompatible physical model or restart state")
    if Path(_core.__file__).read_bytes() == path.read_bytes():
        raise ValueError("Both binaries are identical")
    return module


def inputs(case, dt, hours, samples, members):
    rng = np.random.default_rng(1973)
    cfg = Physics(step_seconds=dt)
    material = np.stack(
        [
            parameters(getattr(cfg, name), name == "deck", dt)
            for name in ("asphalt", "heavy_asphalt", "concrete", "deck")
        ]
    )[np.arange(samples) % 4]
    material[:, -1] = np.arange(samples) % 3 * 0.6
    n = samples * members
    state = np.zeros((n, len(STATE)))
    weather = np.zeros((n, hours + 1, 11))
    sun = rng.uniform(0.0, 1.0, (samples, hours * 12))
    actions = np.zeros((hours * 3600 // dt, 2))
    air = {"dry": 14.0, "rain": 7.0, "snow": -4.0, "brine": -2.0, "mixed": -1.0}[case]
    state[:, :4] = air
    state[:, 10] = air
    shape = weather.shape[:2]
    weather[..., 0] = air + rng.uniform(-2.0, 2.0, shape)
    weather[..., 1] = 0.001 if case == "dry" else rng.uniform(0.002, 0.004, shape)
    weather[..., 2] = rng.uniform(85000.0, 99000.0, shape)
    weather[..., 3] = rng.uniform(0.0, 7.0, shape)
    weather[..., 6:9] = [60.0, 20.0, 270.0]
    weather[..., 9] = weather[..., 0] - 1.0
    weather[..., 10] = 1.0
    if case in ("rain", "mixed", "brine"):
        weather[:, 1:, 4] = rng.uniform(0.0, 0.5, (n, hours))
    if case in ("snow", "mixed"):
        weather[:, 1:, 5] = rng.uniform(0.0, 0.2, (n, hours))
    if case == "brine":
        state[:, [4, 5, 8]] = [0.7, 0.1, 0.007]
    if case == "mixed":
        state[:, :4] = rng.uniform(-8.0, 8.0, (n, 4))
        state[:, 10] = state[:, 0]
        state[:, 4:9] = rng.uniform(size=(n, 5)) * (rng.random((n, 5)) > 0.55)
        state[:, 8] *= 0.02
        state[:, 9] = rng.uniform(0.0, 86400.0, n)
        actions[:: max(1, 1800 // dt)] = [0.004, 0.25]
    return state, weather, sun, material, actions


def compare(
    old, case, *, samples=256, members=11, hours=8, dt=60, minutes=60, repeats=4
):
    initial, weather, sun, mat, actions = inputs(case, dt, hours, samples, members)
    stride = 60 * minutes // dt
    expected = None
    times = {"before": [], "after": []}
    order = [("before", old), ("after", _core)]
    output = np.empty((len(initial), len(OUTPUT), len(actions) // stride))
    for i in range(repeats):
        for key, module in order:
            state = initial.copy()
            output.fill(np.nan)
            start = time.perf_counter_ns()
            valid = module.advance_fields(
                state, weather, sun, mat, actions, output, dt, stride, 1
            )
            elapsed = time.perf_counter_ns() - start
            if not valid or not np.isfinite(output).all():
                raise ValueError(f"Invalid trajectory in {case} ({key})")
            times[key].append(elapsed / (len(state) * len(actions)))
            digest = hashlib.sha256(output)
            digest.update(state)
            if expected is None:
                expected = digest.hexdigest()
            if digest.hexdigest() != expected:
                raise ValueError(
                    f"Output or restart mismatch in {case} at {dt}s/{minutes}min, repetition {i}"
                )
        order.reverse()
    return dict(case=case, sha256=expected, ns_per_step=times)


def run(old):
    trials = [compare(old, case) for case in ("dry", "rain", "snow", "brine", "mixed")]
    checks = hashlib.sha256()
    count = 0
    for dt in range(1, 61):
        if 300 % dt:
            continue
        for cadence in (10, 15, 30, 60):
            row = compare(
                old,
                "mixed",
                samples=8,
                members=3,
                hours=2,
                dt=dt,
                minutes=cadence,
                repeats=1,
            )
            checks.update(bytes.fromhex(row["sha256"]))
            count += 1
    return dict(
        requested_reference=REFERENCE,
        reference_binary_sha256=hashlib.sha256(
            Path(old.__file__).read_bytes()
        ).hexdigest(),
        candidate_binary_sha256=hashlib.sha256(
            Path(_core.__file__).read_bytes()
        ).hexdigest(),
        system=platform.system(),
        cpu=platform.machine(),
        source="Synthetic single-thread column trial",
        hours=8,
        samples=256,
        members=11,
        step_seconds=60,
        interval_minutes=60,
        trials=trials,
        mixed_step_cadence_checks=count,
        mixed_checks_sha256=checks.hexdigest(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "baseline", type=Path, help=f"Path to _core extension built at {REFERENCE}"
    )
    print(
        json.dumps(
            run(reference(parser.parse_args().baseline)), indent=2, allow_nan=False
        )
    )
