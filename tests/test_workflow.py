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


@pytest.mark.parametrize("profile", ["ground", "damped"])
def test_history_equivalence(tmp_path, request_ch1, monkeypatch, profile):
    from stradacast import _core
    from stradacast.grib import GRID

    r = replace(request_ch1, hours=1)
    file, raw = case(tmp_path, r)
    with file.open("a") as stream:
        stream.write(f'\n[physics]\ncold_profile = "{profile}"\n')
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
    assert initial.metadata["restart_contract"]["engine"] == _core.MODEL_VERSION
    assert initial.metadata["config"]["physics"]["cold_profile"] == profile
    # Existing default checkpoints predate this option.
    physics = initial.metadata["restart_contract"]["physics"]
    assert ("cold_profile" in physics) == (profile == "damped")
    changed = Forecast.from_config(
        file,
        physics=dict(cold_profile="damped" if profile == "ground" else "ground"),
        execution=dict(initialization="restart", restart=initial.path),
    )
    with pytest.raises(StorageError, match="Incompatible restart"):
        changed.validate(later.model, later.cycle)
    with monkeypatch.context() as patch:
        patch.setattr(resumed.model, "version", "test-no-traffic-heat")
        with pytest.raises(StorageError, match="Incompatible restart"):
            resumed.validate(later.model, later.cycle)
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


def test_structured_preflight(tmp_path, request_ch1, monkeypatch, capsys):
    import logging
    import shutil
    from types import SimpleNamespace

    from stradacast.physics import ColumnModel

    req = request_ch1
    file, path = case(tmp_path, req)
    opts = [
        "--config",
        str(file),
        "--model",
        req.model,
        "--init-time",
        req.cycle.isoformat(),
    ]
    logger = logging.getLogger("stradacast")
    previous = (logger.handlers[:], logger.level, logger.propagate)

    def failure(stage, category):
        assert main([stage, *opts]) == 1
        err = capsys.readouterr().err
        assert "do-not-echo" not in err
        doc = json.loads(err.splitlines()[-1])
        assert doc["stage"] == stage and doc["category"] == category
        assert doc["inputs"] and doc["remedy"] and doc["message"]
        assert previous == (logger.handlers, logger.level, logger.propagate)
        return doc

    assert failure("validate", "filesystem")["inputs"] == ["geography.network"]
    fc = Forecast.from_config(file)
    fc.prepare()
    disk = fc.validate(req.model, req.cycle)["disk"]
    assert disk["checkpoint_bytes"] == 2 * 11 * 8 and disk["estimated_spill_bytes"] == 0
    with monkeypatch.context() as sandbox:
        sandbox.setattr(shutil, "disk_usage", lambda volume: SimpleNamespace(free=1))
        sandbox.setattr(
            ColumnModel, "simulate", lambda *args: pytest.fail("Simulation started")
        )
        for stage in ["validate", "forecast"]:
            report = failure(stage, "storage")
            assert "Need" in report["message"] and report["inputs"] == ["output.path"]
    assert not (tmp_path / "forecasts" / "CURRENT").exists()
    path.write_bytes(
        b"".join(
            message for (key, h, m), message in fixture_messages(req) if key != "PS"
        )
    )
    assert "PS" in failure("validate", "inputs")["message"]
    file.write_text('[execution]\nthreads="do-not-echo"')
    assert failure("forecast", "configuration")["inputs"] == ["execution.threads"]
    with pytest.raises(SystemExit) as caught:
        main(
            [
                "forecast",
                "--config",
                str(file),
                "--model",
                "ch1",
                "--init-time",
                "https://example.org/?Signature=do-not-echo",
            ]
        )
    parser = capsys.readouterr().err
    assert caught.value.code == 2 and "do-not-echo" not in parser
    assert json.loads(parser)["inputs"] == ["--init-time"]


def test_profile_stability_before_acquisition(tmp_path):
    file = tmp_path / "unstable.toml"
    file.write_text("[physics.deck]\nthickness_m=[0.0001,0.01,0.02,0.03]")
    with pytest.raises(ValueError, match="unstable"):
        Forecast.from_config(file)


def test_cli_error_redaction_and_remedy():
    from stradacast.cli import _diagnostic
    from stradacast.ogd import AcquisitionError
    from stradacast.physics import SimulationError

    for error, category in [
        (StorageError("Incompatible restart"), "storage"),
        (SimulationError("unstable"), "simulation"),
        (AcquisitionError("https://example.org?token=hidden"), "acquisition"),
        (ValueError("Authorization: hidden"), "configuration"),
        (OSError(28, "No space left on device"), "storage"),
        (RuntimeError("hidden"), "internal"),
    ]:
        data = _diagnostic(error, "forecast")
        assert data["category"] == category and "hidden" not in json.dumps(data)
        if isinstance(error, StorageError):
            assert data["inputs"] == ["execution.restart"]


def test_compute_only_matches_saved_fields(tmp_path, request_ch1, capsys):
    import hashlib

    r = request_ch1
    file, _ = case(tmp_path, r)
    fc = Forecast.from_config(file)
    fc.prepare()
    args = [
        "--config",
        str(file),
        "--model",
        r.model,
        "--init-time",
        r.cycle.isoformat(),
    ]
    assert main(["benchmark", "--compute-only", *args]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["benchmark"] == "compute_only"
    assert report["disk"]["checkpoint_bytes"] == 0
    assert not list((tmp_path / "forecasts").iterdir())
    saved = fc.run(r.model, r.cycle)
    expected = {}
    total = 0
    for group in saved.metadata["groups"]:
        with saved.open(group) as dataset:
            for key, arr in dataset.data_vars.items():
                expected[f"{group}/{key}"] = hashlib.sha256(
                    arr.values.tobytes()
                ).hexdigest()
                total += arr.nbytes
    assert report["field_sha256"] == expected
    assert report["logical_bytes"] == total
    larger = Forecast.from_config(file, output={"block_points": 2})
    assert larger.benchmark_compute(r.model, r.cycle)["field_sha256"] == expected
    assert current(tmp_path / "forecasts") == saved.path
    frontend = Forecast.from_config(file, output={"checkpoint": False})
    lean = frontend.run(r.model, r.cycle)
    assert (
        lean.metadata["state_digest"] is None and not (lean.path / "state.npy").exists()
    )
    assert lean.metadata["disk"]["checkpoint_bytes"] == 0
    for name in saved.metadata["groups"]:
        with lean.open(name) as x, saved.open(name) as y:
            assert x.identical(y)
    from datetime import datetime

    from stradacast.execution import _restart

    resume = Forecast.from_config(
        file, execution={"initialization": "restart", "restart": lean.path}
    )
    with pytest.raises(StorageError, match="Incompatible restart"):
        _restart(
            resume.config,
            lean.metadata["restart_contract"],
            datetime.fromisoformat(lean.metadata["state_time"]),
        )


def test_checkpoint_short_final_block(tmp_path, request_ch1):
    """Each row holds all scenarios and all members in the original NPY order."""
    import hashlib

    from stradacast.storage import checkpoint

    request = replace(request_ch1, hours=1, control=False)
    file, _ = case(tmp_path, request)
    points = [
        dict(id=f"test{i}", lon=9.45 + i * 0.001, lat=47.1, elevation=480 + i)
        for i in range(3)
    ]

    def make(size):
        return Forecast.from_config(
            file,
            geography={"points": points},
            execution={"scenarios": ["natural", "representative"]},
            output={"block_points": size},
        )

    fc = make(2)
    fc.prepare()
    first = fc.run(request.model, request.cycle)
    second = make(3).run(request.model, request.cycle)
    full = np.load(second.path / "state.npy", allow_pickle=False)
    assert full.shape == (3, 2, 11, 11)
    expected = tmp_path / "previous.npy"
    old = np.lib.format.open_memmap(expected, mode="w+", shape=full.shape, dtype="<f8")
    old[:] = full
    old.flush()
    del old
    actual = (first.path / "state.npy").read_bytes()
    assert actual == expected.read_bytes()
    digest = hashlib.sha256(actual).hexdigest()
    assert first.metadata["state_digest"] == second.metadata["state_digest"] == digest
    assert (
        f"{digest}  state.npy" in (first.path / "SHA256SUMS").read_text().splitlines()
    )
    assert first.metadata["stage_seconds"]["integrity"] >= 0
    with (
        pytest.raises(StorageError, match="Incomplete checkpoint"),
        checkpoint(tmp_path / "short.npy", full.shape) as stream,
    ):
        stream.write(full[:2].tobytes())


@pytest.mark.parametrize("sizes", [(2, 2, 1), (2, 1, 2)])
def test_checksums_cover_final_files(tmp_path, monkeypatch, sizes):
    import hashlib

    import xarray as xr

    from stradacast import storage
    from stradacast.config import Output

    calls = []
    checksum = storage.checksum

    def record(path):
        calls.append(path)
        return checksum(path)

    monkeypatch.setattr(storage, "checksum", record)
    writer = Writer(tmp_path, sum(sizes), Output(block_points=2, block_times=2))
    start = 0
    for count in sizes:
        rows = np.arange(start, start + count)
        ds = xr.Dataset(
            data_vars={
                "c": (("sample", "time"), rows[:, None] + np.arange(3)),
                "sparse": ("sample", np.where(rows < 4, np.nan, 1.0)),
            },
            coords={"time": np.arange(3).astype("datetime64[h]")},
        )
        for name in ("natural/members", "quality"):
            writer.write(name, start, ds)
        start += count
    np.save(tmp_path / "state.npy", rows)
    writer.finish({"stage_seconds": {}, "processing_seconds": 0})
    manifest = Result(tmp_path).metadata
    listing = tmp_path / "SHA256SUMS"
    assert checksum(listing) == manifest["checksums_digest"]
    assert checksum(tmp_path / "state.npy") == manifest["state_digest"]
    expected = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(tmp_path)}"
        for p in tmp_path.rglob("*")
        if p.is_file() and p not in (listing, tmp_path / "manifest.json")
    ]
    assert sorted(listing.read_text().splitlines()) == sorted(expected)
    assert any(p.name.isdigit() for p in calls) == (sizes[1] == 1)


@pytest.mark.parametrize("weather", [False, True])
def test_event_inputs_do_not_require_member_export(tmp_path, request_ch1, weather):
    req = replace(request_ch1, hours=1, control=False)
    file, _ = case(tmp_path, req)
    rules = [dict(variable="free_water", operator="ge", threshold=0.0)]
    if weather:
        rules.append(dict(variable="rain", operator="ge", threshold=0.0))
    fc = Forecast.from_config(
        file,
        output={
            "variables": ["state"],
            "reductions": [dict(name="eligible", all_of=rules)],
        },
    )
    fc.prepare()
    run = fc.run(req.model, req.cycle)
    assert set(run.metadata["groups"]) == {
        "natural/members",
        "natural/events",
        "quality",
    }
    assert set(run.metadata["groups"]["natural/members"]) == {"state"}
    times = run.metadata["stage_seconds"]
    assert (times["weather_products"] > 0) == weather
    assert times["road_products"] > 0 and times["quality"] > 0
    with run.open("natural/events") as event:
        np.testing.assert_equal(event.eligible.values[0], 1.0)
        np.testing.assert_equal(event.eligible_count.values[0], 11)
        assert np.isnan(event.eligible.values[1]).all()


def test_compression_preserves_products_and_restart(tmp_path, request_ch1):
    import xarray as xr
    import zarr
    from pydantic import ValidationError

    from tools.writer_trial import trial

    req = replace(request_ch1, hours=1, control=False)
    file, _ = case(tmp_path, req)
    with pytest.raises(ValidationError, match="compression"):
        Forecast.from_config(file, output={"compression": "lossy"})
    default = Forecast.from_config(file, output={"products": "both"})
    default.prepare()
    first = default.run(req.model, req.cycle)
    second = Forecast.from_config(
        file, output={"products": "both", "compression": "zstd"}
    ).run(req.model, req.cycle)
    assert first.metadata["state_digest"] == second.metadata["state_digest"]
    assert first.metadata["restart_contract"] == second.metadata["restart_contract"]
    assert first.metadata["groups"] == second.metadata["groups"]
    for name in first.metadata["groups"]:
        for result, mode in [(first, "gzip"), (second, "zstd")]:
            arrays = zarr.open_group(str(result.path / name), mode="r")
            for _, arr in arrays.arrays():
                assert arr.compressors[0].to_dict()["name"] == mode
        with first.open(name) as a, second.open(name) as b:
            xr.testing.assert_identical(a.load(), b.load())

    scratch = tmp_path / "test-writers"
    scratch.mkdir()
    summary = trial(second.path, scratch, workers=2)
    assert summary["fields"] == sum(map(len, first.metadata["groups"].values()))
    assert set(summary["results"]) == {"gzip", "zstd", "gzip-parallel", "zstd-parallel"}
    assert not list(scratch.iterdir())
    with pytest.raises(ValueError, match="block"):
        trial(first.path, scratch, 3)


def test_block_trial_reproduces_compute_only_and_restart(tmp_path, request_ch1):
    import hashlib

    from tools.block_trial import sample_rows, trial

    assert sample_rows(10, 3, 2).tolist() == [0, 1, 4, 5, 8, 9]
    for dims in [(10, 0, 3), (10, 2, -1), (10, 3, 4)]:
        with pytest.raises(ValueError, match="Strips"):
            sample_rows(*dims)
    req = replace(request_ch1, hours=1)
    path, _ = case(tmp_path, req)
    api = Forecast.from_config(path, output={"block_points": 2, "interval_minutes": 60})
    api.prepare()
    with pytest.raises(ValueError, match="block size"):
        trial(api, req.model, req.cycle, strips=3, width=1)
    result = trial(api, req.model, req.cycle, strips=2, width=1)
    published = trial(api, req.model, req.cycle, strips=2, width=1, publish=True)
    for key in ("fields", "bytes", "digest", "state"):
        assert published[key] == result[key]
    assert not list(api.config.output.path.iterdir())
    saved = api.run(req.model, req.cycle)
    assert saved.metadata["checksums_digest"] == published["files_sha256"]
    state = np.load(saved.path / "state.npy", allow_pickle=False)
    assert result["state"] == hashlib.sha256(state.tobytes()).hexdigest()
    hashes = api.benchmark_compute(req.model, req.cycle)["field_sha256"]
    assert result["fields"] == len(hashes)
    assert (
        result["digest"]
        == hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    )


def test_shared_scenarios_match_separate_ensemble_runs(
    tmp_path, request_ch1, monkeypatch
):
    from stradacast import _core
    from stradacast.config import SCENARIOS
    from stradacast.physics import ColumnModel

    req = replace(request_ch1, control=False, hours=1)
    file, _ = case(tmp_path, req)
    api = Forecast.from_config(
        file,
        execution={"scenarios": SCENARIOS},
        output={
            "products": "both",
            "members": [0, 4],
            "block_points": 2,
            "reductions": [
                dict(
                    name="cold",
                    all_of=[
                        dict(
                            variable="surface_temperature", operator="lt", threshold=0.0
                        )
                    ],
                )
            ],
        },
    )
    api.prepare()
    calls = []
    advance = _core.advance_fields

    def counted(*args):
        calls.append(args[3][0, -1])
        return advance(*args)

    class Separate(ColumnModel):
        pass

    monkeypatch.setattr(_core, "advance_fields", counted)
    shared = api.run(req.model, req.cycle)
    assert len(calls) == 2 and calls[0] == 0 and calls[1] > 0
    calls.clear()
    independent = Forecast(api.config, model=Separate(api.config.physics))
    expected = independent.run(req.model, req.cycle)
    assert len(calls) == 4
    for key in ("groups", "state_digest", "checksums_digest"):
        assert shared.metadata[key] == expected.metadata[key]
    for scenario in SCENARIOS:
        for group in ("members", "summaries", "events"):
            name = f"{scenario}/{group}"
            with shared.open(name) as actual, expected.open(name) as baseline:
                assert actual.identical(baseline)
                if group == "members":
                    assert actual.attrs["scenario"] == scenario


def test_treated_histories_stay_distinct_without_a_new_action(tmp_path, request_ch1):
    from stradacast.config import SCENARIOS
    from stradacast.grib import GRID
    from stradacast.physics import ColumnModel

    first = replace(request_ch1, hours=1)
    later = replace(first, cycle=first.cycle.replace(hour=1))
    file, raw = case(tmp_path, first)
    with raw.open("ab") as stream:
        for (field, _, _), message in fixture_messages(later):
            if field not in GRID:
                stream.write(message)

    def forecast(**execution):
        return Forecast.from_config(
            file,
            physics={"actions": [dict(time=first.cycle, salt_g_m2=10)]},
            execution={"scenarios": SCENARIOS, **execution},
            output={"block_points": 2, "variables": ["salt", "surface_temperature"]},
        )

    seed = forecast()
    seed.prepare()
    initial = seed.run(first.model, first.cycle)
    resume = forecast(initialization="restart", restart=initial.path, spatial_workers=2)
    spin = forecast(initialization="spinup", history=[first.cycle], spatial_workers=2)
    results = [api.run(later.model, later.cycle) for api in (resume, spin)]

    class Separate(ColumnModel):
        pass

    expected = Forecast(resume.config, model=Separate(resume.config.physics)).run(
        later.model, later.cycle
    )
    states = np.load(expected.path / "state.npy")
    assert not np.array_equal(states[0, 1], states[0, 2])
    np.testing.assert_array_equal(states[0, 2], states[0, 3])
    for result in results:
        for key in ("groups", "state_digest", "checksums_digest"):
            assert result.metadata[key] == expected.metadata[key]


def test_spatial_workers_preserve_order_and_abort(tmp_path, request_ch1, monkeypatch):
    from stradacast import _core, execution
    from stradacast.config import SCENARIOS
    from stradacast.physics import ColumnModel

    req = replace(request_ch1, control=False, hours=1)
    path, _ = case(tmp_path, req)
    extra = ",".join(
        f'{{id="s{i}",lon=9.45,lat=47.10,elevation={i * 100 + 380}}}' for i in range(6)
    )
    path.write_text(
        path.read_text().replace(
            'structure="tunnel"}]', 'structure="tunnel"},' + extra + "]"
        )
    )
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 6)

    def make(sections):
        return Forecast.from_config(
            path,
            execution=dict(threads=6, spatial_workers=sections, scenarios=SCENARIOS),
            output=dict(
                block_points=5,
                block_times=4,
                products="both",
                members=[0, 4],
                reductions=[
                    dict(
                        name="cold",
                        all_of=[
                            dict(
                                variable="surface_temperature",
                                operator="lt",
                                threshold=0.0,
                            )
                        ],
                    )
                ],
            ),
        )

    serial = make(1)
    api = make(3)
    api.prepare()
    first = serial.run(req.model, req.cycle)
    hashes = serial.benchmark_compute(req.model, req.cycle)["field_sha256"]
    calls = []
    advance = _core.advance_fields

    def counted(*args):
        calls.append(args[8])  # native thread budget
        return advance(*args)

    monkeypatch.setattr(_core, "advance_fields", counted)
    test = api.run(req.model, req.cycle)
    assert calls and set(calls) == {2}
    plan = api.validate(req.model, req.cycle)
    assert plan["resources"]["spatial_workers"] == 3
    assert test.metadata["resources"] == plan["resources"]
    assert test.metadata["stage_seconds"]["section_wait"] >= 0
    for key in ("groups", "state_digest", "checksums_digest"):
        assert test.metadata[key] == first.metadata[key]
    assert api.benchmark_compute(req.model, req.cycle)["field_sha256"] == hashes
    calls.clear()
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 5)
    assert api.benchmark_compute(req.model, req.cycle)["field_sha256"] == hashes
    assert sorted(calls) == [1] * 4 + [2] * 8

    class Custom(ColumnModel):
        pass

    assert execution._section_count(api.config, Custom(api.config.physics), 20, 6) == 1
    assert execution._section_count(api.config, api.model, 5, 2) == 2
    assert execution._section_count(api.config, api.model, 1, 6) == 1
    assert execution._section_count(make(None).config, api.model, 4096, 32) == 4
    assert execution._section_count(make(None).config, api.model, 4096, 6) == 1

    original = execution.downscale
    failed = []

    def fail(native, points, cells):
        if points.index[0] >= 5:
            failed.append(True)
            raise RuntimeError("section failure")
        return original(native, points, cells)

    with monkeypatch.context() as patch:
        patch.setattr(execution, "downscale", fail)
        with pytest.raises(RuntimeError, match="section failure"):
            api.run(req.model, req.cycle)
    root = test.path.parent
    assert failed and current(root) == test.path
    assert not list(root.glob(".staging-*"))
    assert (
        api.run(req.model, req.cycle).metadata["checksums_digest"]
        == test.metadata["checksums_digest"]
    )


@pytest.mark.parametrize("reverse,sections", [(False, 2), (True, 1)])
def test_overlapping_writes_publish_identical_maintenance_groups(
    tmp_path, request_ch1, monkeypatch, reverse, sections
):
    from datetime import timedelta
    from threading import get_ident

    from stradacast.config import SCENARIOS

    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 6)
    req = request_ch1
    file, _ = case(tmp_path, req)
    scenarios = SCENARIOS[::-1] if reverse else SCENARIOS

    def api(overlap):
        return Forecast.from_config(
            file,
            execution=dict(
                threads=6,
                scenarios=scenarios,
                spatial_workers=sections,
                overlap_writes=overlap,
            ),
            physics=dict(
                actions=[
                    dict(time=req.cycle, salt_g_m2=10),
                    dict(time=req.cycle + timedelta(hours=1), plough_fraction=0.8),
                ]
            ),
            output=dict(
                profile="full",
                variables=None,
                block_points=sections,
                compression="zstd",
            ),
        )

    sync = api(False)
    sync.prepare()
    expected = sync.run(req.model, req.cycle)
    owner = get_ident()
    calls = []
    write = Writer.write_sections

    def record(self, name, start, parts):
        calls.append((get_ident(), name, start))
        return write(self, name, start, parts)

    monkeypatch.setattr(Writer, "write_sections", record)
    other = api(True)
    saved = other.run(req.model, req.cycle)
    assert calls and all(thread != owner for thread, _, _ in calls)
    for key in ("groups", "state_digest", "checksums_digest"):
        assert saved.metadata[key] == expected.metadata[key]
    plan = other.validate(req.model, req.cycle)["resources"]
    assert plan == saved.metadata["resources"]
    assert plan["compute_threads"] == 4 and plan["compression_workers"] == 1
    assert (
        other.benchmark_compute(req.model, req.cycle)["resources"][
            "compression_workers"
        ]
        == 0
    )


def test_last_background_failure_aborts_publication(tmp_path, request_ch1, monkeypatch):
    file, _ = case(tmp_path, request_ch1)
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 4)
    api = Forecast.from_config(file, execution=dict(threads=4, overlap_writes=True))
    api.prepare()
    first = api.run(request_ch1.model, request_ch1.cycle)
    write = Writer.write_sections

    def fail(self, name, start, parts):
        write(self, name, start, parts)
        if start == 1 and name == "natural/members":
            raise StorageError("background write failed")

    monkeypatch.setattr(Writer, "write_sections", fail)
    with pytest.raises(StorageError, match="background write failed"):
        api.run(request_ch1.model, request_ch1.cycle)
    assert current(first.path.parent) == first.path
    assert {p.name for p in first.path.parent.iterdir()} == {"CURRENT", first.path.name}
