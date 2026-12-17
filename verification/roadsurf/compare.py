"""Matched idealized weather with no surface measurements."""

import csv
import io
import subprocess
import sys
from datetime import UTC, datetime

import geopandas as gp
import numpy as np
import xarray as xr

from stradacast.config import Physics
from stradacast.downscaling import SIGMA, vapour_pressure
from stradacast.physics import ColumnModel
from stradacast.snow import wet_bulb

CASES = {
    "dry": (6.0, -3.0, 270.0, 0.0, 0),
    "wet": (4.0, 3.0, 320.0, 1.0, 1),
    "ice": (-4.0, -4.5, 270.0, 0.4, 1),
    "snow": (-5.0, -5.5, 270.0, 1.0, 3),
}


def compare(binary, output):
    points = gp.GeoDataFrame(
        dict(sample_id=["flat"], category=["road"], structure=["open"])
    )
    with open(output, "w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "case hour slab_c strada_surface_c strada_pavement_c fmi_surface_c strada_snow fmi_snow strada_water fmi_water strada_ice fmi_ice strada_frost fmi_deposit fmi_secondary_ice".split()
        )
        for name, (air, dew, lw, rate, phase) in CASES.items():
            p = 100000.0
            e = vapour_pressure(np.asarray(dew))
            q = 0.622 * e / (p - 0.378 * e)
            rh = 100 * e / vapour_pressure(np.asarray(air))
            tw = wet_bulb(np.array(air + 273.15), np.array(p), np.array(q))
            if not dew - 0.2 <= tw <= air + 0.2:
                raise ValueError("Wet-bulb temperature outside physical bounds")
            line = f"{air} {dew} 2 {rh} {rate} 0 {lw} {phase}\n"
            result = subprocess.run(
                [binary], input=line * 360, capture_output=True, text=True, check=True
            )
            fmi = np.loadtxt(io.StringIO(result.stdout))
            if fmi.shape != (6, 6) or np.min(fmi) < -100 or not np.isfinite(fmi).all():
                raise ValueError("Invalid comparator result")
            fields = dict(
                air_temperature=air,
                ground_temperature=air,
                pressure=p,
                specific_humidity=q,
                wind_speed=2.0,
                wet_bulb=tw,
                longwave=lw,
                rain=rate if phase == 1 else 0.0,
                solid=rate if phase == 3 else 0.0,
                direct=0.0,
                diffuse=0.0,
                reflected=0.0,
            )
            ds = xr.Dataset(
                {
                    k: (("sample", "member", "hour"), np.full((1, 1, 7), v))
                    for k, v in fields.items()
                },
                coords={"sample": ["flat"], "member": [0], "hour": range(7)},
                attrs={"cycle": datetime(2026, 1, 1, tzinfo=UTC).isoformat()},
            )
            ds["beam_factor"] = (("sample", "slot"), np.zeros((1, 72)))
            road, _ = ColumnModel(Physics()).simulate(
                ds, points, "natural", None, 60, 1
            )
            slab = air
            for j, row in enumerate(fmi):
                for _ in range(60):
                    slab += (
                        60
                        * (
                            0.95 * (lw - SIGMA * (slab + 273.15) ** 4)
                            + 12 * (air - slab)
                        )
                        / 120000
                    )
                t, s, w, i, f, i2 = row
                x = road.isel(sample=0, member=0, time=j)
                writer.writerow(
                    [
                        name,
                        j + 1,
                        slab,
                        x.surface_temperature.item(),
                        x.pavement_temperature.item(),
                        t,
                        x.snow.item(),
                        s,
                        x.water.item(),
                        w,
                        x.ice.item(),
                        i,
                        x.frost.item(),
                        f,
                        i2,
                    ]
                )


if __name__ == "__main__":
    compare(*sys.argv[1:])
