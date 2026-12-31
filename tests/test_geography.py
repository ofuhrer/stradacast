import geopandas as gp
import numpy as np
import pytest
import rasterio
import shapely as sh

from stradacast.config import Geography, Point
from stradacast.exposure import horizon, prepare
from stradacast.geography import grid_map, sample
from stradacast.grib import files, index


def test_structures():
    x = [0, 300, 330, 700, 850, 1000]
    roads = gp.GeoDataFrame(
        dict(
            road_id=list("abcde"),
            category="road",
            structure=["open", "bridge", "open", "tunnel", "open"],
        ),
        geometry=[
            sh.LineString([(a, 0, 500), (b, 0, 501)])
            for a, b in zip(x[:-1], x[1:], strict=True)
        ],
        crs=2056,
    )
    p = sample(roads)
    assert p.length_m.sum() == 1000
    assert p.loc[p.structure == "bridge", "length_m"].tolist() == [30]
    assert p.portal.sum() == 2
    assert p.sample_id.is_unique
    assert set(p.sample_id) == set(sample(roads.iloc[::-1]).sample_id)
    assert len(sample(roads.iloc[:1])) == 3
    twin = roads.copy()
    twin["road_id"] += "2"
    twin.geometry = twin.geometry.translate(yoff=5.0)
    assert set(p.sample_id).isdisjoint(sample(twin).sample_id)


def test_horizon(tmp_path):
    path = tmp_path / "ridge.tif"
    grid = np.zeros((40, 40), dtype=np.float32)
    grid[10, :] = 10
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=40,
        height=40,
        count=1,
        dtype="float32",
        crs="EPSG:2056",
        transform=rasterio.transform.from_origin(0, 40, 1, 1),
    ) as raster:
        raster.write(grid, 1)
    a, gaps = horizon(np.array([[20, 20, 0]]), [path], np.array([5, 10]), 1)
    assert not gaps[0] and a[0, 0] == pytest.approx(45) and a[0, 12] == 0
    # A different extent must not move a ray into a neighbouring source pixel.
    xy = np.array([[20, 19.3, 0], [19.4, 20.2, 0]])
    together, missing = horizon(xy, [path], np.array([5, 10]), 1)
    assert not missing.any()
    np.testing.assert_allclose(together[:, 0], [45, 0])
    for i, point in enumerate(xy):
        alone, _ = horizon(point[None], [path], np.array([5, 10]), 1)
        np.testing.assert_array_equal(alone[0], together[i])


def test_points_and_mapping(tmp_path, request_ch1, gribs):
    cfg = Geography(
        network=tmp_path / "net",
        points=(Point(id="a", lon=9.45, lat=47.1, elevation=480),),
        exposure="open",
    )
    version = prepare(cfg, tmp_path)
    assert prepare(cfg, tmp_path) == version
    points = gp.read_parquet(version / "samples.parquet")
    assert points.iloc[0].sky_view == 1
    inventory = index(request_ch1, [gribs])
    assert grid_map(points, inventory, tmp_path).tolist() == [0]
    assert grid_map(points, inventory, tmp_path).tolist() == [0]
    assert len(list(tmp_path.glob("mapping-*.npy"))) == 1
    assert index(request_ch1, files(tmp_path)) == inventory


def test_cache_invalidation(tmp_path, monkeypatch, gribs, request_ch1):
    from dataclasses import replace

    from stradacast import exposure

    path = tmp_path / "ridge.tif"
    cfg = Geography(
        network=tmp_path / "net",
        points=(Point(id="a", lon=9.45, lat=47.1, elevation=480),),
    )

    def obstacle(height):
        from stradacast.geography import TO_METRES

        x, y = TO_METRES.transform(9.45, 47.1)
        cells = np.zeros((40, 40), dtype=np.float32)
        cells[10:12, :] = height
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=40,
            height=40,
            count=1,
            dtype="float32",
            crs="EPSG:2056",
            transform=rasterio.transform.from_origin(x - 20, y + 20, 1, 1),
        ) as raster:
            raster.write(cells, 1)

    monkeypatch.setattr(
        exposure, "_tile_list", lambda xyz, cache, surface: [path] if surface else []
    )
    obstacle(480)
    v1 = prepare(cfg, tmp_path)
    obstacle(500)
    v2 = prepare(cfg, tmp_path)
    assert v1 != v2
    assert (
        gp.read_parquet(v1 / "samples.parquet").sky_view.iloc[0]
        > gp.read_parquet(v2 / "samples.parquet").sky_view.iloc[0]
    )
    inventory = index(request_ch1, [gribs])
    frame = gp.read_parquet(v2 / "samples.parquet")
    grid_map(frame, inventory, tmp_path)
    grid_map(
        frame, {k: replace(v, grid="b" * 32) for k, v in inventory.items()}, tmp_path
    )
    assert len(list(tmp_path.glob("mapping-*.npy"))) == 2
    with monkeypatch.context() as ctx:
        ctx.setattr(
            exposure, "horizon", lambda *args: pytest.fail("horizon not reused")
        )
        assert prepare(cfg, tmp_path) == v2


def test_corrupt_cache(tmp_path, request_ch1, gribs):
    cfg = Geography(
        network=tmp_path / "net",
        points=(Point(id="p", lon=9.45, lat=47.10, elevation=480),),
        exposure="open",
    )
    version = prepare(cfg, tmp_path)
    p = version / "samples.parquet"
    frame = gp.read_parquet(p)
    inventory = index(request_ch1, [gribs])
    original = grid_map(frame, inventory, tmp_path)
    next(tmp_path.glob("mapping-*.npy")).write_bytes(b"damaged")
    np.testing.assert_array_equal(original, grid_map(frame, inventory, tmp_path))
    p.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="damaged network"):
        prepare(cfg, tmp_path)


def test_portal_survives_road_filters(tmp_path, monkeypatch):
    from stradacast import geography

    roads = gp.GeoDataFrame(
        dict(
            UUID=["approach", "tube"],
            OBJEKTART=["8m Strasse", "Autostrasse"],
            BELAGSART="Hart",
            BEFAHRBARK="Wahr",
            KUNSTBAUTE=["Keine", "Tunnel"],
        ),
        geometry=[
            sh.LineString([(a, 0, 500), (b, 0, 500)]) for a, b in [(0, 200), (200, 400)]
        ],
        crs=2056,
    )
    (tmp_path / "index.json").write_text('[{"bbox":[0,0,400,1]}]')
    monkeypatch.setattr(geography, "compact_roads", lambda cache: tmp_path)
    monkeypatch.setattr(geography, "_partition", lambda *args: roads)
    selected, p = geography.prepare_samples(
        Geography(road_ids=("approach",), categories=("8m Strasse",)), tmp_path
    )
    assert list(selected.road_id) == ["approach"]
    assert list(p.sort_values("distance_m").portal) == [False, True]

    import hashlib

    import pandas as pd

    file = tmp_path / "roads.parquet"

    def planned(ids, steps):
        pd.DataFrame(dict(UUID=ids, spacing=steps)).to_parquet(file, index=False)
        return Geography(
            road_plan=file,
            road_plan_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
        )

    cfg = planned(["tube", "approach"], [200, 100])
    _, points = geography.prepare_samples(cfg, tmp_path)
    assert points.road_id.value_counts().to_dict() == {"approach": 2, "tube": 1}
    assert list(points.supported) == [True, True, False]
    _, points = geography.prepare_samples(planned(["approach"], [100]), tmp_path)
    assert points.portal.sum() == 1
    with pytest.raises(ValueError, match="checksum"):
        geography.prepare_samples(cfg, tmp_path)
    for ids, steps in [
        (["missing"], [200]),
        (["tube", "tube"], [100, 200]),
        (["tube"], [0]),
    ]:
        with pytest.raises(ValueError, match="road plan"):
            geography.prepare_samples(planned(ids, steps), tmp_path)


@pytest.mark.parametrize("height", [3, 6])
def test_clipped_closed_line(tmp_path, monkeypatch, height):
    from stradacast import geography
    from stradacast.exposure import VERSION, _algorithm

    roads = gp.GeoDataFrame(
        dict(
            UUID=["ring"],
            OBJEKTART=["8m Strasse"],
            BELAGSART=["Hart"],
            BEFAHRBARK=["Wahr"],
            KUNSTBAUTE=["Keine"],
        ),
        geometry=[
            sh.LineString(
                [(0, 0, 500), (10, 0, 500), (10, 10, 510), (0, 10, 510), (0, 0, 500)]
            )
        ],
        crs=2056,
    )
    (tmp_path / "index.json").write_text('[{"bbox":[0,0,10,10]}]')
    monkeypatch.setattr(geography, "compact_roads", lambda cache: tmp_path)
    monkeypatch.setattr(geography, "_partition", lambda *args: roads)
    monkeypatch.setattr(
        geography, "_selection", lambda *args: sh.box(-1, -1, 3, height)
    )
    selected = geography.select_roads(Geography(), tmp_path)
    assert sorted(selected.offset_m) == [0, 40 - height]
    pts = sample(selected).sort_values("distance_m")
    assert pts.sample_id.is_unique
    np.testing.assert_allclose(pts.geometry.x, [1.5, 0])
    np.testing.assert_allclose(pts.geometry.y, [0, height / 2])
    np.testing.assert_allclose(pts.elevation, [500, 500 + height / 2])
    np.testing.assert_allclose(pts.bearing, [90, 180])
    assert _algorithm({"bbox": [0, 1, 2, 3]}) != VERSION == _algorithm({"points": [{}]})
