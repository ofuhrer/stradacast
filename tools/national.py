"""Bounded-memory inventory of the paved road selection, without any forecast."""

import json
import sys
from pathlib import Path

import geopandas as gp
import numpy as np
import shapely as sh

from stradacast.geography import STRUCTURES, compact_roads, eligible_roads
from stradacast.ogd import checksum


def inventory(cache: Path) -> dict:
    count = 0
    length = 0.0
    samples = 0
    excluded = 0
    invalid = 0
    source = compact_roads(cache)
    for item in json.loads((source / "index.json").read_text()):
        path = source / item["path"]
        if checksum(path) != item["sha256"]:
            raise ValueError(f"Corrupt road cache partition {path.name}")
        rows = gp.read_parquet(path)
        keep = eligible_roads(rows)
        g = rows.geometry.to_numpy()[keep]
        distance = sh.length(g)
        valid = (distance > 1e-6) & np.isfinite(distance)
        invalid += int((~valid).sum())
        n = np.ceil(distance[valid] / 100)
        unsupported = (
            rows.loc[keep, "KUNSTBAUTE"]
            .map(STRUCTURES)
            .isin(["tunnel", "covered"])
            .to_numpy()[valid]
        )
        count += int(valid.sum())
        length += float(distance[valid].sum())
        samples += int(n.sum())
        excluded += int(n[unsupported].sum())
    return dict(
        source=json.loads(source.with_name("sources.json").read_text()),
        spacing=100,
        features=count,
        invalid=invalid,
        km=length / 1000,
        samples=samples,
        unsupported=excluded,
    )


if __name__ == "__main__":
    print(json.dumps(inventory(Path(sys.argv[1])), indent=2))
