"""Regression across targets for synthetic open and suspended roads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from test_physics import setup, solve

from stradacast.config import Action, Physics
from stradacast.products import classify


def evaluate():
    results = {}
    for name, air, rain, snow, beam in (
        ("clear", 6.0, 0.0, 0.0, 150.0),
        ("glaze", -4.0, 0.3, 0.0, 0.0),
        ("snow", -2.0, 0.0, 1.0, 20.0),
        ("mixed", -0.1, 0.2, 0.4, 55.0),
    ):
        f, p = setup(air, hours=6, rain=rain, solid=snow, direct=beam)
        cfg = Physics(
            actions=(
                Action(
                    time=datetime(2026, 1, 1, 2, tzinfo=UTC),
                    salt_g_m2=12,
                    plough_fraction=0.4,
                ),
            )
        )
        road, checkpoint = solve(
            f, p, cfg, scenario="winter_maintenance", cadence=15, threads=2
        )
        diagnosis = classify(road, np.array([True, True]))
        results[name] = dict(
            checkpoint=checkpoint[:, 0].tolist(),
            temperatures=road.surface_temperature.values[:, 0].tolist(),
            states=diagnosis.state.values[:, 0].astype(int).tolist(),
            conditions=diagnosis.conditions.values[:, 0].astype(int).tolist(),
        )
    return results


def test_regression():
    expected = json.loads(Path(__file__).with_name("reference.json").read_text())
    for name, case in evaluate().items():
        for key, value in case.items():
            ref = expected[name][key]
            if key in ("states", "conditions"):
                np.testing.assert_array_equal(value, ref)
            else:
                np.testing.assert_allclose(value, ref, atol=1e-8, rtol=1e-10)


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
