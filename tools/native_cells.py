"""Count native cells used by all eligible road samples without preparing horizons."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gp
import numpy as np
import pandas as pd

from stradacast.geography import (
    STRUCTURES,
    compact_roads,
    eligible_roads,
    grid_map,
    sample,
)
from stradacast.grib import GRID, Request, scan
from stradacast.ogd import checksum


def count(cache: Path, ch1: Path, ch2: Path) -> dict:
    root = compact_roads(cache)
    parts = []
    for row in json.loads((root / "index.json").read_text()):
        path = root / row["path"]
        if checksum(path) != row["sha256"]:
            raise ValueError("Invalid cached road partition")
        roads = gp.read_parquet(path)
        frame = roads.loc[eligible_roads(roads)].copy()
        if frame.empty:
            continue
        frame["structure"] = frame.KUNSTBAUTE.map(STRUCTURES).fillna("open")
        frame = frame.rename(columns={"UUID": "road_id", "OBJEKTART": "category"})
        # Portal flags have no influence on cell selection.
        points = sample(frame, 100, tunnels=np.array([]))
        parts.append(points[["geometry", "elevation"]])
    points = gp.GeoDataFrame(pd.concat(parts, ignore_index=True))
    if not np.isfinite(points.elevation).all():
        raise ValueError("Missing sample elevations")
    coords = points.to_crs(4326).geometry
    points["lon"], points["lat"] = coords.x, coords.y
    records = {}
    for model, asset in (("ch1", ch1), ("ch2", ch2)):
        # The four constant fields are independent of forecast time.
        request = Request(model, datetime(2026, 1, 1, tzinfo=UTC), 1)
        constants = dict(scan(request, asset))
        assert set(constants) == {(k, 0, 0) for k in GRID}
        mapping = grid_map(points, constants, cache)
        grid = constants["CLON", 0, 0]
        selected = len(np.unique(mapping))
        records[model] = dict(
            grid_sha256=checksum(asset),
            grid_id=grid.grid,
            grid_cells=grid.cells,
            selected_cells=selected,
            percent=100 * selected / grid.cells,
        )
    return dict(samples=len(points), spacing_m=100, models=records)


if __name__ == "__main__":
    print(json.dumps(count(*map(Path, sys.argv[1:])), indent=2))
