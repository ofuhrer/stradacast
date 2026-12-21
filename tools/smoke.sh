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
with result.open("representative/members") as members, result.open("representative/summaries") as summary:
    t = members.surface_temperature.load()
    assert t.shape == (1, 16, 11, 8) and np.isfinite(t.values).all()
    np.testing.assert_allclose(t.mean(("physical", "member")), summary.surface_temperature_mean, atol=1e-5)
    print("Installed CH1 forecast OK", result.metadata["package_version"])
PY
"$bin/stradacast" inspect --config offline.toml --verify >/dev/null
"$bin/python" - <<'PY'
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from stradacast import Forecast, Result
from synthetic import fixture_messages

cycle = datetime(2026, 1, 1, tzinfo=UTC)
root = Path("data/offline-runs")
pinned = Result.latest(root)
ensemble = Forecast.from_config("offline.toml")
with Path("data/synthetic/example.grib2").open("wb") as stream:
    for _, message in fixture_messages(ensemble.config.plan("ch2", cycle)):
        stream.write(message)
full = ensemble.run("ch2", cycle)
assert full.verify()["expected_members"] == list(range(21))
control = Forecast.from_config(
    "offline.toml", execution={"control": True}, output={"products": "members"}
).run("ch2", cycle)
assert control.verify()["expected_members"] == [0]
assert Result.latest(root).path == control.path
assert pinned.verify()["expected_members"] == list(range(11))
with full.open("representative/members") as members, control.open("representative/members") as single:
    for name in members.data_vars:
        if "member" in members[name].dims:
            np.testing.assert_array_equal(members[name].sel(member=0), single[name].sel(member=0))
print("Installed CH2 ensemble and control agree")
from stradacast import Balanced
(offset,points,weather,cells),=ensemble.forcing_blocks("ch2",cycle)
driver=Balanced(cycle,first_row=offset)
winter=driver.forecast(weather,points,cells)
assert winter.pavement_temperature.shape==(1,16,21,2)
assert np.isfinite(winter.pavement_temperature.values).all()
assert winter.energy_error.max()<1e-5
print("Installed Balanced CH2 forecast OK")
PY
