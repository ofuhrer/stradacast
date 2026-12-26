"""Optional Balanced v2 road temperatures, independent of any data provider."""

import json
from datetime import timedelta
from pathlib import Path

import geopandas as gp
import numpy as np
import pandas as pd
import pytest
import xarray as xr

from examples.observations import HOUR, ISSUE, prepare
from examples.synthetic import fixture_messages
from stradacast import (
    AnalysisState,
    Config,
    Forecast,
    Installation,
    ObservationOptions,
    Reading,
    Result,
    RoadObservations,
    StorageError,
    example_weather,
)
from stradacast.cli import main
from stradacast.ensemble import DESIGN
from stradacast.grib import Request
from stradacast.observations import Donors, _adjust, _innovation, _properties, _select
from stradacast.storage import current

ESTIMATE = "pavement_temperature_estimate"
ROAD = "representative/members"


def report(age=20, **kwargs):
    data = dict(
        sensor="x",
        observed=ISSUE - timedelta(minutes=age),
        received=ISSUE,
        depth=0.0,
        degrees_c=5.0,
        quality=4,
    )
    return Reading(**(data | kwargs))


def test_selection():
    site = Installation(
        sensor="x",
        sample="road",
        structure="open",
        start=ISSUE - 2 * HOUR,
        end=ISSUE + HOUR,
    )
    points = pd.DataFrame(
        dict(sample_id=["road"], supported=[True], structure=["open"])
    )

    def select(*readings, sites=(site,)):
        return _select(
            points,
            ISSUE,
            RoadObservations(schema_version=1, installations=sites, readings=readings),
        )

    for bad in [
        report(-1),
        report(61),
        report(received=ISSUE + HOUR),
        report(received=ISSUE - HOUR),
        report(degrees_c=None),
        report(degrees_c=np.nan),
        report(degrees_c=81.0),
        report(quality=3),
        report(sensor="z"),
        report(depth=0.01),
        report(depth=0.07),
    ]:
        assert not len(select(bad)[1])
    assert not len(select(report(), report(quality=3))[1])
    assert not len(select(report(), sites=(site.model_copy(update={"end": ISSUE}),))[1])
    assert not len(
        select(report(), sites=(site.model_copy(update={"start": ISSUE}),))[1]
    )
    with pytest.raises(ValueError, match="Ambiguous"):
        select(sites=(site, site))
    with pytest.raises(ValueError, match="Ambiguous"):
        select(
            report(),
            sites=(site, site.model_copy(update={"end": ISSUE - timedelta(minutes=5)})),
        )
    with pytest.raises(ValueError, match="structure"):
        select(sites=(site.model_copy(update={"structure": "bridge"}),))
    with pytest.raises(ValueError, match="Unknown"):
        select(sites=(site.model_copy(update={"sample": "missing"}),))
    with pytest.raises(ValueError):
        report(observed=ISSUE.replace(tzinfo=None))
    with pytest.raises(ValueError):
        report(quality=True)
    readings = [
        report(),
        report(quality=3),
        report(60),
        report(30, degrees_c=3.0),
        report(0, depth=0.07),
        report(60, depth=0.3),
    ]
    for order in [readings, readings[::-1]]:
        _, _, values, age, counts = select(*order)
        np.testing.assert_array_equal(values, [[3, 5, 5]])
        np.testing.assert_array_equal(age, [[30, 0, 60]])
        assert counts == {"duplicate": 2, "superseded": 1}


def test_phases_heat_and_alignment():
    z, cap = _properties(np.array([False, True]))
    raw = np.zeros((2, len(DESIGN), 11))
    raw[:, :, :4] = 2.0
    prior = raw.copy()
    prior[:, :, :4] = 6.0
    inc = _innovation(
        prior,
        raw,
        np.array([[50.0, 5.0, 6.0], [-25.0, np.nan, 1.0]]),
        np.array([[30.0, 30.0, 60.0], [0.0, 0.0, 60.0]]),
        z,
    )
    np.testing.assert_allclose(inc[0, :2], np.exp(-0.125) * np.array([8.0, 1.0]))
    assert inc[1, 0] == -8 and np.isnan(inc[1, 2])
    raw[0, 0, 7] = 1
    raw[0, 0, 10] = -3
    raw[0, 1, 5] = 1
    raw[1, 0, 4] = 1
    original = raw.copy()
    new, heat = _adjust(raw, inc, z, cap)
    np.testing.assert_array_equal(raw, original)
    np.testing.assert_array_equal(new[:, :, 4:10], raw[:, :, 4:10])
    assert new[0, 0, 10] == -3 and new[0, 0, 0] == new[0, 1, 0] == new[1, 0, 0] == 0
    assert new[1, 1, 0] == new[1, 1, 10] == -6
    assert -6 < new[1, 1, 1] < new[1, 1, 2] < new[1, 1, 3] < 2
    np.testing.assert_array_equal(heat, ((new[:, :, :4] - raw[:, :, :4]) * cap).sum(-1))


def test_neighbour_tiles_structure_radius_and_ties():
    n = 520
    lat = np.full(n, 47.01)
    lat[-1] = 47.005
    bridge = np.zeros(n, bool)
    bridge[-4:-1] = True
    sources = Donors(lat, np.full(n, 9.0), bridge, np.arange(n, dtype=float))
    p = pd.DataFrame(
        dict(
            lat=[47.0] * 65 + [47.005],
            lon=[9.0] * 66,
            structure=["open"] * 64 + ["bridge", "open"],
        )
    )
    ok = np.ones(len(p), bool)
    shift, count, near, far = sources.interpolate(p, ok, 3)
    np.testing.assert_allclose(shift[:64], (519 * 4 + 1) / 6)
    assert shift[64] == pytest.approx(517)
    assert shift[-1] == 0 and np.isnan(far[-1]) and near[-1] == 0
    shift, count, near, far = sources.interpolate(p, ok, 1)
    assert count[0] == 1 and not shift.any() and np.isnan(far).all()


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    root = tmp_path_factory.mktemp("temperatures")
    weather = root / "weather"
    weather.mkdir()
    (weather / "fixture").write_bytes(
        b"".join(x for _, x in fixture_messages(Request("ch1", ISSUE, 2)))
    )
    return prepare(root, weather)


def test_modes_and_fallback(case):
    root = case.parent
    data = RoadObservations.model_validate_json((root / "packet.json").read_bytes())
    base = Config.load(
        root / "base.toml",
        execution=dict(initialization="analysis", analysis="current"),
    )

    def run(mode, packet, **kwargs):
        options = dict(mode=mode, previous_analysis="previous")
        if mode != "measured":
            options["radius_km"] = 10.0
        cfg = Config.load(
            root / "base.toml",
            execution=base.execution.model_dump(),
            observations=options,
            **kwargs,
        )
        return Forecast(cfg, observations=packet).run("ch1", ISSUE)

    before = [
        (root / name / "state.npy").read_bytes() for name in ("previous", "current")
    ]
    baseline = Forecast(base).run("ch1", ISSUE)
    assert "observations" not in baseline.verify()
    both = Forecast.from_config(
        case, execution=dict(threads=4, spatial_workers=3), output=dict(block_points=7)
    ).run("ch1", ISSUE)
    measured = run("measured", data)
    nearby = run("nearby", data)
    outage = run("both", data.model_copy(update={"readings": ()}))
    assert before == [
        (root / name / "state.npy").read_bytes() for name in ("previous", "current")
    ]
    assert "observations" not in both.metadata["config"]
    assert measured.verify()["state_digest"] == both.verify()["state_digest"]
    assert (
        nearby.verify()["state_digest"]
        == baseline.metadata["state_digest"]
        == outage.verify()["state_digest"]
    )
    m = both.metadata["observations"]
    assert m["eligible"] == m["initialized"] == 3 and m["active"] == 4
    assert "sensor-0" not in json.dumps(both.metadata)
    assert "packet.json" not in json.dumps(both.metadata)
    network = base.geography.network
    names = gp.read_parquet(current(network) / "samples.parquet").sample_id.tolist()
    target, deck, masked, missing = [
        names.index(i) for i in ("target", "deck", "masked", "outage")
    ]
    untouched = [target, deck, masked, missing]
    np.testing.assert_array_equal(
        np.load(baseline.path / "state.npy")[untouched],
        np.load(both.path / "state.npy")[untouched],
    )
    with (
        baseline.open(ROAD) as b,
        both.open(ROAD) as y,
        nearby.open(ROAD) as z,
        outage.open(ROAD) as x,
    ):
        xr.testing.assert_identical(b, z)
        xr.testing.assert_identical(b, x)
        xr.testing.assert_identical(b.isel(sample=untouched), y.isel(sample=untouched))
        median = b.pavement_temperature.median(
            ("physical", "member"), skipna=False
        ).values
        assert not np.array_equal(
            y.pavement_temperature.values[names.index("a")],
            b.pavement_temperature.values[names.index("a")],
        )
    with (
        both.open("observations") as ds,
        nearby.open("observations") as spatial,
        measured.open("observations") as local,
    ):
        assert tuple(ds.physical.values) == tuple(DESIGN)
        assert ESTIMATE not in local
        assert ds.donor_count.values[target] == 3 and ds.deployed.values[missing]
        assert not ds.initialized.values[untouched].any()
        assert (
            not spatial.initialized.values.any() and not spatial.heat_j_m2.values.any()
        )
        assert ds.nearby_applied.values.sum() == 8
        assert np.isnan(ds[ESTIMATE].values[masked]).all()
        np.testing.assert_allclose(
            ds[ESTIMATE].values[[deck, missing]], median[[deck, missing]], atol=1e-6
        )
        np.testing.assert_array_equal(
            ds[ESTIMATE].values[target], spatial[ESTIMATE].values[target]
        )
        residual = ds[ESTIMATE].values[target] - median[target]
        assert residual[0] > 0
        np.testing.assert_allclose(
            residual, residual[0] * np.exp(-np.arange(8) / 16), atol=1e-6
        )
        xr.testing.assert_equal(ds.heat_j_m2, local.heat_j_m2)
    series = both.series(
        network, ["target"], [ESTIMATE, "nearby_applied"], group="observations"
    )
    assert series.nearby_applied.values.all()
    with pytest.raises(StorageError, match="observation-initialized"):
        Forecast.from_config(
            root / "base.toml",
            execution=dict(initialization="restart", restart=both.path),
        ).validate("ch1", ISSUE)


def test_cli_and_schema(case, capsys):
    args = ["--model", "ch1", "--init-time", ISSUE.isoformat(), "--config", str(case)]
    for stage in ["plan", "validate", "forecast"]:
        assert main([stage, *args]) == 0
        response = json.loads(capsys.readouterr().out)
        if stage == "plan":
            assert "observations" in response["output"]["groups"]
        if stage == "validate":
            assert response["observations"]["initialized"] == 3
    result = Result(Path(response["result"]))
    meta = result.verify()
    fc = Forecast.from_config(
        case,
        execution=dict(threads=4, spatial_workers=2),
        output=dict(block_points=5, variables=["state"]),
    )
    hashes = fc.benchmark_compute("ch1", ISSUE)["field_sha256"]
    other = Forecast.from_config(
        case,
        execution=dict(threads=1),
        output=dict(block_points=1, variables=["state"]),
    )
    assert hashes == other.benchmark_compute("ch1", ISSUE)["field_sha256"]
    assert "observations/" + ESTIMATE in hashes
    meta["observations"]["schema"] = 2
    (result.path / "manifest.json").write_text(json.dumps(meta))
    with pytest.raises(StorageError, match="observation provenance"):
        result.verify()


def test_incompatible_inputs(case):
    with pytest.raises(ValueError, match="analysis initialization"):
        Config.model_validate(
            dict(observations=dict(mode="measured", previous_analysis="previous"))
        )
    with pytest.raises(ValueError, match="radius"):
        ObservationOptions(mode="nearby", previous_analysis=case)
    with pytest.raises(StorageError, match="analysis checkpoint"):
        Forecast.from_config(
            case, observations=dict(previous_analysis="current")
        ).validate("ch1", ISSUE)
    with pytest.raises(ValueError, match="schema 1"):
        Forecast.from_config(case, observations=dict(path="base.toml")).validate(
            "ch1", ISSUE
        )
    empty = RoadObservations(schema_version=1, installations=(), readings=())
    with pytest.raises(ValueError, match="Enable"):
        Forecast(Config(), observations=empty)
    with pytest.raises(ValueError, match="one source"):
        Forecast(Config.load(case), observations=empty).validate("ch1", ISSUE)


def test_ch2_labelled_horizon_and_restart(case):
    base = case.parent / "base.toml"
    fc = Forecast.from_config(
        case,
        execution=dict(hours=25),
        observations=dict(mode="nearby"),
        output=dict(interval_minutes=60, block_points=7),
    )
    network = current(fc.config.geography.network)
    points = gp.read_parquet(network / "samples.parquet")

    def weather(time, duration):
        return (
            example_weather("ch2", time, duration)
            .drop_dims("sample")
            .assign_coords(
                sample=points.sample_id.values,
                source_cell=("sample", np.zeros(len(points), int)),
            )
        )

    out = fc.run("ch2", ISSUE, weather=weather(ISSUE, 25))
    assert out.verify()["road_trajectories"] == 336
    row = points.sample_id.tolist().index("target")
    with out.open("observations") as ds, out.open(ROAD) as road:
        assert ds.nearby_applied.values[row, :24].all()
        assert not ds.nearby_applied.values[row, 24]
        assert ds[ESTIMATE].values[row, 24] == pytest.approx(
            np.median(road.pavement_temperature.values[row, :, :, 24]), abs=1e-6
        )
    end = ISSUE + 25 * HOUR
    next_fc = Forecast.from_config(
        base, execution=dict(initialization="restart", restart=out.path)
    )
    resumed = next_fc.run("ch2", end, weather=weather(end, 2))
    assert (
        resumed.verify()["initialization"]["restart_sha256"]
        == out.metadata["state_digest"]
    )
    driver, state = next(AnalysisState(case.parent / "current").blocks(points, ISSUE))
    with pytest.raises(ValueError, match="observation-free"):
        AnalysisState.write(
            case.parent / "assisted",
            driver,
            points,
            ISSUE,
            [(0, state.assign_attrs(observation_update="profile"))],
        )
