"""End-to-end catalogue replay, local GRIB and component equivalence with no network."""

import json
from dataclasses import replace
from datetime import timedelta
from io import BytesIO

import geopandas as gp
import numpy as np
import pytest
import xarray as xr

from examples.synthetic import fixture_messages
from stradacast import Forecast, ogd
from stradacast.cli import main
from stradacast.downscaling import downscale
from stradacast.forcing import inputs, normalized
from stradacast.geography import grid_map
from stradacast.grib import GRID, InputError
from stradacast.physics import ColumnModel
from stradacast.products import ROAD_FIELDS, WEATHER_FIELDS, classify, select
from stradacast.storage import Result


class Reply(BytesIO):
    def getheader(self, name):
        return None


@pytest.mark.parametrize("model", ["ch1", "ch2"])
def test_end_to_end(tmp_path, model, request_ch1, monkeypatch, capsys):
    request = replace(request_ch1, hours=1, control=False, model=model)
    streams = {}
    for (field, h, m), message in fixture_messages(request):
        name = "grid" if field in GRID else f"{field}-{h}-{int(m > 0)}"
        streams.setdefault(name, bytearray()).extend(message)

    def catalogue(url, body=None):
        if body:
            props = body.copy()
            (collection,) = props.pop("collections")
            assert props["forecast:horizon"] == "P0DT01H00M00S"
            props["datetime"] = (request.cycle + timedelta(hours=1)).isoformat()
            key = f"{props['forecast:variable']}-1-{int(props['forecast:perturbed'])}"
            feature = dict(
                collection=collection,
                properties=props,
                assets={"data": {"href": key + "?Signature=testtoken"}},
            )
            return Reply(json.dumps(dict(features=[feature])).encode())
        if url.startswith(ogd.ROOT):
            key = f"horizontal_constants_icon-{model}-eps.grib2"
            return Reply(json.dumps({"assets": {key: {"href": "grid"}}}).encode())
        return Reply(streams[url.split("?")[0]])

    monkeypatch.setattr(ogd, "_request", catalogue)
    file = tmp_path / "run.toml"
    file.write_text("""
[weather]
loader="ogd"
path="inputs"
cache=true
[geography]
exposure="open"
points=[{id="demo",lon=9.45,lat=47.1,elevation=480,bearing=60}]
[execution]
ensemble="single"
scenarios=["natural"]
hours=1
[output]
diagnostics=true
interval_minutes=30
""")
    common = ["--config", str(file)]
    args = common + ["--model", model, "--init-time", request.cycle.isoformat()]

    def cli(command, *argv):
        assert main([command, *argv]) == 0
        out = capsys.readouterr()
        assert "testtoken" not in out.out + out.err
        return json.loads(out.out)

    prepared = cli("prepare", *common)
    # Control-only requests on an empty catalogue must not fetch perturbed assets.
    control = cli("download", *args, "--control")
    assert len(control) == 19 and all(k.endswith("-ctrl.grib2") for k in control)
    from pathlib import Path

    ctrl = Result(Path(cli("forecast", *args, "--control")["result"]))
    assert ctrl.metadata["mode"] == "deterministic"
    assert len(cli("download", *args)) == len(streams)
    # Recreate the STAC calls without a persistent cache. Discard each complete
    # asset after projection, leaving any existing caller files alone.
    use = tmp_path / "transient"
    use.mkdir()
    unrelated = use / "existing.grib2"
    unrelated.write_bytes(b"unrelated")

    def uncached(url, body=None):
        assert not list(use.glob(".stradacast-*/*.grib2"))
        return catalogue(url, body)

    monkeypatch.setattr(ogd, "_request", uncached)
    transient = Forecast.from_config(
        file,
        weather={"cache": False, "path": use},
        output={"diagnostics": False, "products": "members"},
    )
    projected = transient.run(model, request.cycle)
    assert list(use.iterdir()) == [unrelated]
    assert unrelated.read_bytes() == b"unrelated"
    assert set(projected.metadata["groups"]) == {"quality", "natural/members"}
    assert projected.metadata["native_selection"][0]["selected_cells"] == 1
    assert projected.metadata["native_selection"][0]["projected_bytes"] == 8 * (
        4 + 18 * len(request.members)
    )
    from tools.storage_breakdown import measure

    root = tmp_path / "compact"
    retained = Forecast.from_config(
        file,
        weather={"cache": "cells", "path": root},
        output={"diagnostics": False, "products": "members"},
    )
    initial = retained.validate(model, request.cycle)
    selection = initial["native_selection"][0]
    assert not selection["projection_reused"] and selection["streamed"]
    (bundle,) = root.iterdir()
    assert {p.name for p in bundle.iterdir()} == {
        "inventory.json",
        "inventory.sha256",
        "mapping.bin",
        "cells.bin",
    }
    assert (bundle / "cells.bin").stat().st_size == selection["projected_bytes"]
    assert "testtoken" not in (bundle / "inventory.json").read_text()
    monkeypatch.setattr(
        ogd, "_request", lambda *args: pytest.fail("unexpected network access")
    )
    replay = retained.run(model, request.cycle)
    reused = replay.metadata["native_selection"][0]
    assert reused["projection_reused"] and not reused["streamed"]
    for field in ("input_assets", "state_digest", "restart_contract"):
        assert replay.metadata[field] == projected.metadata[field]
    for group in replay.metadata["groups"]:
        with replay.open(group) as actual, projected.open(group) as expected:
            xr.testing.assert_identical(actual.load(), expected.load())
    usage = measure(replay.path)
    assert usage == measure(replay.path.parent)
    assert usage["file_bytes"] == sum(
        p.stat().st_size for p in replay.path.rglob("*") if p.is_file()
    )
    assert set(usage["file_bytes_by_category"]) == {
        "provenance",
        "checkpoint",
        "quality",
        "road",
    }
    for part in ("inventory.json", "cells.bin", "mapping.bin", "inventory.sha256"):
        path = bundle / part
        original = path.read_bytes()
        path.write_bytes(original[:-1])
        with pytest.raises(InputError, match="Damaged"):
            retained.validate(model, request.cycle)
        path.write_bytes(original)
    assert cli("validate", *args)["samples"] == 1
    benchmark = cli("benchmark", *args)
    api = Forecast.from_config(file, weather=dict(loader="directory"))
    web = Result(Path(benchmark["result"]))
    assert cli("inspect", *common)["id"] == web.path.name
    breakdown = measure(web.path)
    assert breakdown["allocated_bytes"] == benchmark["physical_bytes"]
    assert {"weather", "other_road"} <= breakdown["file_bytes_by_category"].keys()
    local = api.run(model, request.cycle)
    for field in ("input_assets", "state_digest", "restart_contract"):
        assert projected.metadata[field] == web.metadata[field]
    with projected.open("natural/members") as lean, web.open("natural/members") as full:
        assert set(lean.data_vars) == {
            "state",
            "conditions",
            "water",
            "ice",
            "snow",
            "pavement_temperature",
            "surface_temperature",
            "freezing_temperature",
        }
        xr.testing.assert_identical(lean.load(), full[list(lean.data_vars)].load())
    assert local.metadata["input_assets"] == web.metadata["input_assets"]
    assert local.metadata["restart_contract"] == web.metadata["restart_contract"]
    assert local.metadata["state_digest"] == web.metadata["state_digest"]
    assert "testtoken" not in json.dumps(web.metadata)
    for group in local.metadata["groups"]:
        with web.open(group) as x, local.open(group) as y, ctrl.open(group) as c:
            xr.testing.assert_identical(x.load(), y.load())
            xr.testing.assert_identical(
                (x.sel(member=[0]) if "member" in x.dims else x), c.load()
            )
            if group == "weather/members":
                assert set(x.data_vars) == WEATHER_FIELDS
            if group == "natural/members":
                assert set(x.data_vars) == ROAD_FIELDS

    points = gp.read_parquet(Path(prepared["network"]) / "samples.parquet")
    with inputs(request, api.config.weather) as inventory:
        cells = grid_map(points, inventory, api.config.cache)
        native = normalized(request, inventory, np.unique(cells))
        forcing = downscale(native, points, cells)
        raw, state = ColumnModel(api.config.physics).simulate(
            forcing, points, "natural", None, 30, 1
        )
    assert native.attrs["grid"] == local.metadata["restart_contract"]["grid"]
    np.testing.assert_array_equal(state, np.load(local.path / "state.npy")[:, 0])
    ok = points.supported.to_numpy()
    road = select(classify(raw, ok), api.config.output, ok)["members"]
    with local.open("natural/members") as published:
        for k, v in road.data_vars.items():
            np.testing.assert_array_equal(
                v.values.astype(published[k].dtype), published[k].values
            )


@pytest.mark.parametrize("retain_for", [None, "network"])
def test_bad_projection_is_removed(tmp_path, request_ch1, monkeypatch, retain_for):
    from stradacast.grib import InputError, Request
    from stradacast.subset import project

    def incomplete(self, root):
        grid = root / "grid.grib2"
        grid.write_bytes(
            b"".join(
                msg for (field, _, _), msg in fixture_messages(self) if field in GRID
            )
        )
        yield grid
        assert not grid.exists()

    monkeypatch.setattr(Request, "download", incomplete)
    points = gp.GeoDataFrame(
        {"lon": [9.45], "lat": [47.1], "elevation": [480.0]},
        geometry=gp.points_from_xy([9.45], [47.1], crs=4326),
    ).to_crs(2056)
    with pytest.raises(InputError, match="missing"):
        with project(
            request_ch1,
            points,
            tmp_path / "cache",
            tmp_path / "temporary",
            retain_for=retain_for,
        ):
            pytest.fail("incomplete projection accepted")
    assert not list((tmp_path / "temporary").iterdir())


def test_road_cell_cache_is_scoped(request_ch1, tmp_path):
    from stradacast.config import Config, Weather
    from stradacast.forcing import Directory
    from stradacast.subset import _identity

    req = replace(request_ch1, hours=2, control=False)
    key = _identity(req, "a")
    assert key != _identity(req, "b")
    for change in (
        dict(model="ch2"),
        dict(cycle=req.cycle + timedelta(hours=1)),
        dict(hours=1),
        dict(control=True),
        dict(advanced=True),
    ):
        assert key != _identity(replace(req, **change), "a")
    with pytest.raises(ValueError, match="OGD"):
        Weather(loader="directory", cache="cells")
    weather = Weather(path=tmp_path, cache="cells")
    with pytest.raises(ValueError, match="OGD"):
        Forecast(Config(weather=weather), loader=Directory())
    with pytest.raises(ValueError, match="prepared network"), inputs(req, weather):
        pytest.fail("unprojected low-level download")


def test_executor_respects_read_only_model_with_missing_output(
    tmp_path, gribs, request_ch1
):
    from stradacast.config import Config

    class ExternalModel(ColumnModel):
        version = "read-only-test"

        def simulate(self, *args):
            road, state = super().simulate(*args)
            road.water.values[0, 0, 0] = np.nan
            for field in road.data_vars.values():
                field.values.flags.writeable = False
            self.original = road
            return road, state

    config = Config.model_validate(
        dict(
            cache=tmp_path / "cache",
            geography=dict(
                network=tmp_path / "network",
                exposure="open",
                points=[dict(id="road", lon=9.45, lat=47.1, elevation=480)],
            ),
            weather=dict(loader="directory", path=gribs.parent, pattern=gribs.name),
            execution=dict(
                hours=2, control=True, ensemble="single", scenarios=["natural"]
            ),
            output=dict(
                path=tmp_path / "output", interval_minutes=60, products="members"
            ),
        )
    )
    model = ExternalModel(config.physics)
    api = Forecast(config, model=model)
    api.prepare()
    result = api.run("ch1", request_ch1.cycle)
    with result.open("natural/members") as out:
        assert out.state.values[0, 0, 0] == 0
        assert out.state.values[0, 0, 1] > 0
        assert np.isnan(out.surface_temperature.values[0, 0, 0])
    assert np.isfinite(model.original.surface_temperature.values).all()
