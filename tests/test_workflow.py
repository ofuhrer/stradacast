import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from examples.synthetic import fixture_messages
from stradacast import Forecast
from stradacast.cli import main
from stradacast.grib import InputError
from stradacast.storage import Result, StorageError, Writer, current


def case(tmp_path, req):
    raw = tmp_path / "raw"
    raw.mkdir()
    path = raw / "arbitrary"
    path.write_bytes(b"".join(data for key, data in fixture_messages(req)))
    toml = tmp_path / "case.toml"
    toml.write_text(f"""
[weather]
loader="directory"
path="raw"
[execution]
hours={req.hours}
control={str(req.control).lower()}
scenarios=["natural"]
[geography]
exposure="open"
points=[{{id="test1",lon=9.45,lat=47.10,elevation=480}},{{id="test2",lon=9.46,lat=47.11,elevation=520,structure="tunnel"}}]
[output]
variables=["surface_temperature","precipitation","state","conditions"]
interval_minutes=10
block_points=1
""")
    return toml, path


def test_cli_and_failed_retry(tmp_path, request_ch1, capsys, monkeypatch):
    r = request_ch1
    file, _ = case(tmp_path, r)
    monkeypatch.chdir(tmp_path.parent)
    base = ["--config", str(file)]
    args = base + ["--model", r.model, "--init-time", r.cycle.isoformat()]
    assert main(["prepare", *base]) == 0
    assert main(["validate", *args]) == 0
    assert main(["forecast", *args]) == 0
    root = tmp_path / "forecasts"
    first = current(root)
    fc = Forecast.from_config(file)
    assert main(["inspect", *base]) == 0
    original = Writer.write

    def fault(self, name, start, ds):
        original(self, name, start, ds)
        if start > 0:
            raise OSError("injected")

    with monkeypatch.context() as sandbox:
        sandbox.setattr(Writer, "write", fault)
        with pytest.raises(OSError, match="injected"):
            fc.run(r.model, r.cycle)
    assert current(root) == first
    assert not list(root.glob(".staging-*"))
    second = fc.run(r.model, r.cycle)
    assert current(root) == second.path != first
    x = Result(first).open("natural/members").compute()
    assert x.identical(second.open("natural/members").compute())
    assert x.sizes["time"] == 12
    assert (x.state.values[1] == 0).all()
    assert np.isnan(x.surface_temperature.values[1]).all()
    y = second.open("weather/members").precipitation.values
    np.testing.assert_allclose(y[0].sum(), 0.4, atol=1e-5)
    assert main(["benchmark", *args]) == 0
    assert main(["download", *args]) == 1
    assert main(["validate", *args, "--hours", "90"]) == 1
    with pytest.raises(StorageError, match="restart"):
        Forecast.from_config(
            file, execution=dict(initialization="restart", restart=first)
        ).validate(r.model, r.cycle)


def test_control_and_selection(tmp_path, request_ch1):
    req = replace(request_ch1, hours=1, control=False)
    file, raw = case(tmp_path, req)
    fc = Forecast.from_config(file, output={"products": "both", "members": [0]})
    fc.prepare()
    result = fc.run(req.model, req.cycle)
    full = result.open("natural/members").compute()
    assert result.open("natural/summaries").state_count.values[0, 0] == 11
    control = Forecast.from_config(
        file, execution={"control": True}, output={"interval_minutes": 30}
    ).run(req.model, req.cycle)
    x = control.open("natural/members").compute()
    np.testing.assert_allclose(
        full.surface_temperature.values[..., 2::3],
        x.surface_temperature.values,
        equal_nan=True,
    )
    raw.write_bytes(
        b"".join(data for key, data in fixture_messages(req) if key != ("PS", 1, 7))
    )
    with pytest.raises(InputError, match="PS .*member 7"):
        fc.run(req.model, req.cycle)
    assert current(tmp_path / "forecasts") == control.path


def test_unfinished_state(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"complete": False}))
    with pytest.raises(StorageError):
        Result(Path(tmp_path)).open("members")


def test_history_equivalence(tmp_path, request_ch1):
    from stradacast.grib import GRID

    r = replace(request_ch1, hours=1)
    file, raw = case(tmp_path, r)
    fc = Forecast.from_config(file)
    fc.prepare()
    initial = fc.run(r.model, r.cycle)
    later = replace(r, cycle=r.cycle.replace(hour=1))
    history = dict(initialization="spinup", history=(r.cycle,))
    spin = Forecast.from_config(file, execution=history)
    with pytest.raises(InputError):
        spin.run(later.model, later.cycle)
    with raw.open("ab") as stream:
        for (f, _, _), message in fixture_messages(later):
            if f not in GRID:
                stream.write(message)
    resumed = Forecast.from_config(
        file, execution=dict(initialization="restart", restart=initial.path)
    )
    a = resumed.run(later.model, later.cycle)
    b = spin.run(later.model, later.cycle)
    np.testing.assert_array_equal(
        np.load(a.path / "state.npy"), np.load(b.path / "state.npy")
    )
    assert a.open("natural/members").identical(b.open("natural/members"))


def test_history_missing(tmp_path, request_ch1):
    req = replace(request_ch1, hours=1, cycle=request_ch1.cycle.replace(hour=2))
    file, _ = case(tmp_path, req)
    fc = Forecast.from_config(
        file, execution=dict(initialization="spinup", history=(request_ch1.cycle,))
    )
    fc.prepare()
    with pytest.raises(InputError, match="missing"):
        fc.run(req.model, req.cycle)
    assert not (tmp_path / "forecasts" / "CURRENT").exists()
