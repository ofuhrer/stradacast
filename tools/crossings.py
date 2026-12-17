"""Audit grade separation and masks in a fixed regional pilot and two member runs."""

import json
import sys
from pathlib import Path

import geopandas as gp
import numpy as np
import shapely as sh

from stradacast.exposure import network_manifest
from stradacast.storage import Result


def audit(network: Path, runs: list[Path]) -> dict:
    info = network_manifest(network)
    roads = gp.read_parquet(network / "roads.parquet")
    samples = gp.read_parquet(network / "samples.parquet")
    assert roads.road_id.is_unique and samples.sample_id.is_unique
    groups = samples.groupby("road_id").indices
    left, right = sh.STRtree(roads.geometry).query(roads.geometry, predicate="crosses")
    crossings = []
    classes = {"covered": 0, "bridge": 0, "tunnel": 0}
    for i, j in zip(left, right, strict=True):
        a, b = roads.iloc[i], roads.iloc[j]
        if a.structure == "open":
            continue
        assert b.structure == "open" and a.road_id != b.road_id
        classes[a.structure] += 1
        intersection = a.geometry.intersection(b.geometry)
        pair = []
        for road in (a, b):
            rows = samples.iloc[groups[road.road_id]]
            assert intersection.geom_type == "Point"
            along = road.offset_m + road.geometry.project(intersection)
            # Short final intervals can have a nearer centre even if they do not span the crossing.
            contains = (rows.distance_m - along).abs() <= rows.length_m / 2 + 1e-6
            assert contains.any()
            point = rows.loc[contains].iloc[0]
            assert point.structure == road.structure and point.supported == (
                road.structure in ("open", "bridge")
            )
            assert point.geometry.distance(intersection) <= point.length_m / 2 + 1e-5
            pair.append(point)
        top, bottom = pair
        assert top.sample_id != bottom.sample_id
        if a.structure == "bridge":
            crossings.append(
                [
                    top.elevation - bottom.elevation,
                    top.sky_view - bottom.sky_view,
                    top.geometry.distance(intersection),
                    bottom.geometry.distance(intersection),
                ]
            )
    assert sum(classes.values()) * 2 == len(left)
    values = np.asarray(crossings)
    assert (values[:, 0] > 0).all()
    masked = ~samples.supported.values
    expected = np.select(
        [samples.structure == "tunnel", samples.structure == "covered"], [1, 2], 0
    )
    checked = {}
    for path in runs:
        r = Result(path)
        meta = r.metadata
        assert meta["network_version"] == info["version"]
        with r.open("quality") as q:
            np.testing.assert_array_equal(q.coverage_reason.values, expected)
            np.testing.assert_array_equal(
                q.deck_profile.values, samples.structure == "bridge"
            )
        n = 0
        for scenario in meta["config"]["execution"]["scenarios"]:
            with r.open(scenario + "/members") as ds:
                state = ds.state.values
                temp = ds.surface_temperature.values
                assert not state[masked].any() and np.isnan(temp[masked]).all()
                assert (state[~masked] > 0).all() and np.isfinite(temp[~masked]).all()
                n += int(state[masked].size)
        checked[meta["model"]] = dict(
            cycle=meta["init_time"],
            masked_values=n,
            manifest_sha256_index=meta["checksums_digest"],
        )
    assert set(checked) == {"ch1", "ch2"}
    return dict(
        network=info["version"],
        crossings_with_open_roads=classes,
        bridge_minus_lower_sample_m=np.quantile(values[:, 0], [0, 0.5, 1]).tolist(),
        different_sky_view=int((values[:, 1] != 0).sum()),
        max_distance_to_crossing_m=float(values[:, 2:].max()),
        masked_sites=int(masked.sum()),
        checks=checked,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            audit(Path(sys.argv[1]), [Path(path) for path in sys.argv[2:]]), indent=2
        )
    )
