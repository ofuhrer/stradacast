"""Compare the explicit v1 mode with an isolated 1.1 Balanced reference."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

CLIENT = """
import sys
import runpy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from stradacast import Balanced, Forecast, Result, StorageError, __version__
from stradacast.physics import STATE
from stradacast.grib import GRID

reference = sys.argv[1] == "reference"
if reference:
    assert __version__ == "1.1.0"
fixture = runpy.run_path("synthetic.py")["fixture_messages"]
cycle = datetime(2026, 1, 1, 12, tzinfo=UTC)
epoch = cycle.replace(hour=0)
for model in ("ch1","ch2"):
    plan = Path("offline.toml")
    def forecast(**kwargs):
        return Forecast.from_config(plan,weather={"path":"input-"+model},**kwargs)
    source = forecast()
    directory = source.config.weather.path
    old = Path("previous-"+model)
    if reference:
        directory.mkdir(parents=True,exist_ok=True)
        with (directory/"input.grib").open("wb") as stream:
            for offset in (0,2):
                request = source.config.plan(model,cycle+timedelta(hours=offset))
                for (field,_,_),message in fixture(request):
                    if not offset or field not in GRID:
                        stream.write(message)
        previous = forecast(execution={"scenarios":["natural"]},
                                         output={"path":old})
        previous.prepare()
        previous.run(model,cycle)
        (first,points,weather,cells), = source.forcing_blocks(model,cycle)
        expected = Balanced(epoch=epoch,first_row=first).forecast(weather,points,cells,minutes=15)
        np.savez(model+".npz",physical=expected.physical.values.astype("U"),
                 member=expected.member.values, **{k:expected[k].values for k in (*STATE,"state","conditions")})
    else:
        previous = Result.latest(old)
        assert previous.verify()["versions"]["schema"] == 1
        with previous.open("natural/members") as legacy:
            assert np.isfinite(legacy.surface_temperature.values).all()
        resume = forecast(execution={"initialization":"restart","restart":previous.path})
        try:
            resume.validate(model,cycle+timedelta(hours=2))
        except StorageError as error:
            assert "restart" in str(error).lower()
        else:
            raise AssertionError("Accepted a 1.x restart")
        result = forecast(execution={"ensemble":"balanced","adaptive_snow":False},output={"variables":[*STATE,"state","conditions"]}).run(model,cycle)
        assert result.verify()["versions"]["schema"] == 2
        with np.load(model+".npz") as expected, result.open("representative/members") as actual:
            for name in expected.files:
                np.testing.assert_array_equal(actual[name].values,expected[name].astype(actual[name].dtype))
            end = np.stack([expected[name][..., -1] for name in STATE],axis=-1)
            state = np.load(result.path/"state.npy")
            np.testing.assert_array_equal(end.reshape(state.shape),state)
            print(model, __version__, "matched 1.1 Balanced", actual.pavement_temperature.shape)
"""


def check(reference: Path, candidate: Path) -> None:
    with TemporaryDirectory() as tmp:
        for name in ("synthetic.py", "offline.toml", "point.toml"):
            shutil.copyfile(
                Path(__file__).resolve().parents[1] / "examples" / name,
                Path(tmp) / name,
            )
        for label, python in (("reference", reference), ("candidate", candidate)):
            subprocess.run(
                [python.absolute(), "-I", "-c", CLIENT, label], cwd=tmp, check=True
            )


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: check_balanced.py V110_PYTHON CANDIDATE_PYTHON")
    check(*map(Path, sys.argv[1:]))
