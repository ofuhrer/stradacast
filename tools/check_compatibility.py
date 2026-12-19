"""Cross-read and resume the same synthetic ensemble with two installed wheels."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

# Run inside each isolated interpreter, outside the checkout. The preview supplies
# the fixture generator, configuration and initial network for both clients.
CLIENT = """
import json
import runpy
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import xarray as xr
from stradacast import Forecast
from stradacast.storage import Result, current

phase, label = sys.argv[1:]
start = datetime(2026, 1, 1, tzinfo=UTC)
next_cycle = start.replace(hour=2)
cfg = Path("offline.toml")
if phase == "cold":
    fc = Forecast.from_config(cfg, output={"path": label})
    network = fc.prepare()
    if label == "preview":
        fixture = runpy.run_path("synthetic.py", run_name="__main__")
        with Path("data/synthetic/example.grib2").open("ab") as stream:
            for (field, _, _), message in fixture["fixture_messages"](fc.config.plan("ch1", next_cycle)):
                if field not in fixture["GRID"]:
                    stream.write(message)
    run = fc.run("ch1", start)
    print(json.dumps({"package": version("stradacast"), "network": network.name,
                      "state": run.metadata["state_digest"]}))
else:
    def compare(a,b):
        assert a.metadata["restart_contract"] == b.metadata["restart_contract"]
        assert a.metadata["groups"].keys() == b.metadata["groups"].keys()
        for group in a.metadata["groups"]:
            with a.open(group) as x, b.open(group) as y:
                xr.testing.assert_identical(x.load(), y.load())
        with a.open("natural/members") as data:
            assert data.surface_temperature.shape == (1,11,8)
            assert np.isfinite(data.surface_temperature.values).all()
        np.testing.assert_array_equal(np.load(a.path / "state.npy"), np.load(b.path / "state.npy"))
    if phase == "resume":
        runs = [Result(current(Path(k))) for k in ("preview", "candidate")]
        compare(*runs)
        resumed = []
        for source in runs:
            fc = Forecast.from_config(cfg, output={"path": label+"-resumed"},
                execution={"initialization":"restart","restart":source.path})
            resumed.append(fc.run("ch1", next_cycle))
        compare(*resumed)
        print(json.dumps({"resumed_state": resumed[0].metadata["state_digest"],
                          "groups": sorted(runs[0].metadata["groups"])}))
    else:
        compare(*(Result(current(Path(k+"-resumed"))) for k in ("preview", "candidate")))
        print("true")
"""


def check(preview: Path, candidate: Path, examples: Path) -> dict:
    report = {}
    with TemporaryDirectory() as tmp:
        for name in ("point.toml", "offline.toml", "synthetic.py"):
            shutil.copyfile(examples / name, Path(tmp) / name)
        report["fixture_sha256"] = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(tmp).iterdir())
        }
        for phase in ("cold", "resume", "compare"):
            report[phase] = {}
            for label, python in (("preview", preview), ("candidate", candidate)):
                data = subprocess.check_output(
                    [python.absolute(), "-I", "-c", CLIENT, phase, label], cwd=tmp
                )
                report[phase][label] = json.loads(data)
        if (
            report["cold"]["preview"]["package"]
            == report["cold"]["candidate"]["package"]
        ):
            raise ValueError("Supply two distinct installed versions")
    return report


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(
            "Usage: check_compatibility.py PREVIEW_PYTHON CANDIDATE_PYTHON PREVIEW_EXAMPLES"
        )
    print(json.dumps(check(*map(Path, sys.argv[1:])), indent=2))
