"""Diagnose the change from standard to profile-based downscaling on the same sites."""

import json
import sys
from datetime import datetime

import geopandas as gp
import numpy as np

from stradacast.config import Config
from stradacast.downscaling import downscale
from stradacast.forcing import inputs, normalized
from stradacast.geography import grid_map
from stradacast.grib import MODELS, Request
from stradacast.storage import current


def compare(cfg: Config, model: str, cycle: datetime) -> dict:
    directory = current(cfg.geography.network)
    points = gp.read_parquet(directory / "samples.parquet")
    points = points.loc[points.supported].reset_index(drop=True)
    request = Request(model, cycle, 1, control=True, advanced=True)
    with inputs(request, cfg.weather) as messages:
        cells = grid_map(points, messages, cfg.cache)
        native = normalized(request, messages, np.unique(cells))
    standard = downscale(native.drop_vars(["HHL", "T", "P", "QV"]), points, cells)
    profile = downscale(native, points, cells)

    def at(ds, field):
        return ds[field].sel(hour=1, member=0).values

    diff = at(profile, "air_temperature") - at(standard, "air_temperature")
    delta = profile.elevation_difference.values
    temperatures = at(native, "T")
    inversion = temperatures[:, -5] > temperatures[:, -1]
    ipoint = inversion[native.indexes["cell"].get_indexer(cells)]
    for ds in (standard, profile):
        for key in (
            "pressure",
            "specific_humidity",
            "wet_bulb",
            "air_temperature",
            "rain",
            "solid",
        ):
            if not np.isfinite(at(ds, key)).all():
                raise ValueError(f"Invalid {key}")
        np.testing.assert_allclose(
            at(ds, "rain") + at(ds, "solid"), at(ds, "precipitation"), atol=1e-9
        )

    def report(mask):
        if not np.any(mask):
            return {"samples": 0}
        return dict(
            samples=int(mask.sum()),
            mean_absolute_change_K=float(np.mean(abs(diff[mask]))),
            max_absolute_change_K=float(np.max(abs(diff[mask]))),
            subzero_switches=int(
                np.count_nonzero(
                    (
                        (at(profile, "air_temperature") < 0)
                        != (at(standard, "air_temperature") < 0)
                    )
                    & mask
                )
            ),
            max_absolute_terrain_offset_m=float(np.max(abs(delta[mask]))),
        )

    return dict(
        cycle=cycle.isoformat(),
        model=model,
        network=directory.name,
        cells=len(native.cell),
        inverted_cells=int(inversion.sum()),
        all=report(np.ones(len(points), bool)),
        inverted=report(ipoint),
    )


if __name__ == "__main__":
    config = Config.load(sys.argv[1])
    print(
        json.dumps(
            [
                compare(config, model, datetime.fromisoformat(sys.argv[2]))
                for model in MODELS
            ],
            indent=2,
        )
    )
