#!/bin/sh
# Run from a clean installation. Keep all generated files outside the checkout.
set -eu
bin="$(cd "$1" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp examples/point.toml examples/offline.toml examples/synthetic.py "$work/"
cd "$work"
unset PYTHONPATH
"$bin/stradacast" --help >/dev/null
"$bin/python" synthetic.py
"$bin/stradacast" prepare --config offline.toml
"$bin/stradacast" forecast --config offline.toml --model ch1 --init-time 2026-01-01T00:00Z
"$bin/python" - <<'PY'
from pathlib import Path
import numpy as np
from stradacast import Result, __version__

result = Result.latest(Path("data/offline-runs"))
assert result.verify()["package_version"] == __version__
with result.open("natural/members") as members, result.open("natural/summaries") as summary:
    t = members.surface_temperature.load()
    assert t.shape == (1, 11, 8) and np.isfinite(t.values).all()
    np.testing.assert_allclose(t.mean("member"), summary.surface_temperature_mean, atol=1e-5)
    print("Clean wheel forecast OK", result.metadata["package_version"])
PY
