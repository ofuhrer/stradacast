"""Exercise combined filters and subset identity on cached national vectors."""

import json
import sys
from pathlib import Path

from stradacast.geography import Geography, prepare_samples


def check(cache: Path) -> dict:
    cfg = Geography(
        cantons=("GR",),
        categories=("Autobahn", "Autostrasse", "8m Strasse", "10m Strasse"),
        elevation=(1000.0, 5000.0),
        exposure="open",
    )
    _, points = prepare_samples(cfg, cache)
    assert points.elevation.between(1000, 5000).all()
    assert points.category.isin(cfg.categories).all()
    assert (points.length_m <= cfg.spacing_m + 1e-6).all()
    ids = tuple(sorted(points.road_id.unique())[:25])
    _, subset = prepare_samples(cfg.model_copy(update={"road_ids": ids}), cache)
    expected = points.loc[points.road_id.isin(ids)].reset_index(drop=True)
    if not subset.equals(expected):
        raise AssertionError(
            (
                len(subset),
                len(expected),
                [k for k in subset if not subset[k].equals(expected[k])],
            )
        )
    assert subset.equals(expected)
    return dict(
        canton="GR",
        minimum_elevation_m=1000,
        spacing_m=cfg.spacing_m,
        categories=cfg.categories,
        samples=len(points),
        supported=int(points.supported.sum()),
        roads=int(points.road_id.nunique()),
        sampled_length_m=float(points.length_m.sum()),
        subset_roads=len(ids),
        identical_subset_samples=len(subset),
    )


if __name__ == "__main__":
    print(json.dumps(check(Path(sys.argv[1])), indent=2))
