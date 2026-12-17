"""Test the meaning of the snowfall-limit bitmap against independent GRIB fields."""

import csv
import sys
from datetime import datetime
from pathlib import Path

import eccodes as ec
import numpy as np

from stradacast.grib import MODELS, Request, files, index
from stradacast.ogd import checksum, fetch
from stradacast.snow import SnowLimit, classify_limit, wet_bulb


def levels(path):
    with path.open("rb") as stream:
        while (g := ec.codes_grib_new_from_file(stream)) is not None:
            try:
                yield (
                    ec.codes_get_long(g, "scaledValueOfFirstFixedSurface"),
                    ec.codes_get(g, "uuidOfHGrid"),
                    ec.codes_get_values(g),
                )
            finally:
                ec.codes_release(g)


def audit(root, cycle, target):
    with target.open("w") as stream, target.with_suffix(".sha256").open("w") as hashes:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "model scope cycle lead member masked cells median_terrain_m median_t2m_c cold_columns masked_warm unmasked_cold wet_cells snow_dominant rain_dominant graupel_dominant".split()
        )
        for model in MODELS:
            a = index(Request(model, cycle, 1, True), files(root, "*.grib2"))

            def read(f, h=1, a=a):
                return a[f, h, 0].read()

            terrain = read("HSURF", 0)
            mask = np.isnan(read("SNOWLMT"))
            max_tw = np.full_like(terrain, -np.inf)
            grid = a["CLAT", 0, 0].grid
            paths = [
                fetch(root, model, cycle, f, int(f != "HHL"))
                for f in ("T", "P", "QV", "HHL")
            ]
            for path in paths:
                print(checksum(path), path.name, sep="  ", file=hashes)
            hhl = levels(paths[-1])
            upper = next(hhl)
            for k, rows in enumerate(
                zip(*(levels(path) for path in paths[:3]), strict=True), 1
            ):
                lower = next(hhl)
                if any(x[:2] != (k, grid) for x in (*rows, upper)) or lower[:2] != (
                    k + 1,
                    grid,
                ):
                    raise ValueError("misaligned profiles")
                if np.min(lower[2]) < 8000:
                    tw = wet_bulb(*(x[2] for x in rows))
                    np.maximum(max_tw, tw, out=max_tw)
                upper = lower
            cold = max_tw < 1.3
            if not np.allclose(terrain, upper[2], atol=0.3):
                raise ValueError("terrain")
            total = read("TOT_PREC")
            lon, lat = read("CLON", 0), read("CLAT", 0)
            flag = classify_limit(read("SNOWLMT"), lat, lon, max_tw)
            assert np.array_equal(flag == SnowLimit.BELOW_LOWEST_LEVEL, mask & cold)
            target_area = (lon >= 5.8) & (lon <= 10.7) & (lat >= 45.7) & (lat <= 47.9)
            for scope, area in [
                ("native", np.ones_like(mask)),
                ("ch_li_box", target_area),
            ]:
                selected = mask & area
                wet = selected & (total >= 0.1)
                writer.writerow(
                    [
                        model,
                        scope,
                        cycle.isoformat(),
                        1,
                        0,
                        selected.sum(),
                        area.sum(),
                        np.median(terrain[selected]),
                        np.median(read("T_2M")[selected]) - 273.15,
                        (cold & area).sum(),
                        (selected & ~cold).sum(),
                        (~mask & cold & area).sum(),
                        wet.sum(),
                        *(
                            (wet & (read(f) > total * 0.5)).sum()
                            for f in ("SNOW_GSP", "RAIN_GSP", "GRAU_GSP")
                        ),
                    ]
                )


if __name__ == "__main__":
    audit(Path(sys.argv[1]), datetime.fromisoformat(sys.argv[2]), Path(sys.argv[3]))
