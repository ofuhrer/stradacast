#!/bin/sh
# Run from a clean installation. Keep all generated files outside the checkout.
set -eu
bin="$(cd "$1" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp examples/point.toml examples/offline.toml examples/synthetic.py examples/observations.py "$work/"
cd "$work"
unset PYTHONPATH
"$bin/stradacast" --help >/dev/null
"$bin/stradacast" demo standalone > demo.json
"$bin/python" -I - <<'PYTHON'
from pathlib import Path
from datetime import UTC,datetime
import json
import numpy as np
from stradacast import Result,example,example_weather,BalancedV2,__version__
info=json.loads(Path("demo.json").read_text())
run=Result(Path(info["result"]))
meta=run.verify()
assert meta["restart_contract"]["engine"]==BalancedV2.design
assert meta["package_version"]==__version__
assert info["plan"]["build_id"]==meta["provenance"]["build_id"]
data=run.series(info["network"],["valley"],["pavement_temperature_mean"],group="representative/summaries")
assert (data.pavement_temperature_count==176).all()
np.testing.assert_allclose(data.pavement_temperature_mean[0],
    [-.42964134,-.26653087,-.17686769,-.11204567,-.05286407,.00705905,.06694207,.12514947],atol=1e-5)
t=datetime(2026,1,1,2,tzinfo=UTC)
next_run=example("standalone",restart=run.path).run("ch1",t,weather=example_weather(cycle=t))
assert next_run.verify()["initialization"]["restart_sha256"]==meta["state_digest"]
print("Installed standalone example, named series and restart OK",__version__)
PYTHON
"$bin/python" synthetic.py
"$bin/python" -I observations.py
"$bin/python" - <<'PYTHON'
from pathlib import Path
from observations import prepare
root = Path("assisted")
root.mkdir()
prepare(root, Path("data/synthetic"))
PYTHON
"$bin/stradacast" forecast --config assisted/forecast.toml --model ch1 --init-time 2026-01-01T00:00Z
"$bin/stradacast" inspect --config assisted/forecast.toml --verify >/dev/null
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
from stradacast import BalancedV2
(offset,points,weather,cells),=ensemble.forcing_blocks("ch2",cycle)
driver=ensemble.driver(cycle,first_row=offset)
assert type(driver) is BalancedV2 and driver.design == full.metadata["restart_contract"]["engine"]
winter=driver.forecast(weather,points,cells)
assert winter.pavement_temperature.shape==(1,16,21,2)
assert np.isfinite(winter.pavement_temperature.values).all()
assert winter.energy_error.max()<1e-5
print("Installed Balanced CH2 forecast OK")
PY
