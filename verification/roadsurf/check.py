"""Cross-check the optional compiled batch driver against frozen single-column results."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from stradacast.downscaling import vapour_pressure

from .compare import CASES
from .forcing import minute_inputs, roadsurf, slab


def check(binary: Path):
    expected = pd.read_csv(
        Path(__file__).resolve().parents[2] / "docs/evidence/comparator.csv"
    )
    sites = pd.DataFrame(dict(sample_id=["first", "second"], lat=47.0, lon=8.0))
    ds = xr.Dataset(
        coords=dict(sample=sites.sample_id.values, member=[0, 1], hour=np.arange(7))
    )
    for name in [
        "air_temperature",
        "specific_humidity",
        "wind_speed",
        "pressure",
        "rain",
        "solid",
        "longwave",
        "direct",
        "diffuse",
        "reflected",
    ]:
        ds[name] = (("sample", "member", "hour"), np.zeros((2, 2, 7)))
    ds["beam_factor"] = (("sample", "slot"), np.ones((2, 72)))
    for i, (air, dew, lw, rate, phase) in enumerate(CASES.values()):
        coord = dict(sample=sites.sample_id[i // 2], member=i % 2)
        e = vapour_pressure(dew)
        for name, value in dict(
            air_temperature=air,
            specific_humidity=0.622 * e / (100000 - 0.378 * e),
            pressure=100000.0,
            wind_speed=2.0,
            rain=rate if phase == 1 else 0.0,
            solid=rate if phase == 3 else 0.0,
            longwave=lw,
        ).items():
            ds[name].loc[coord] = value
    records = minute_inputs(ds, sites)
    cycle = datetime(2026, 1, 1, tzinfo=UTC)
    fmi = roadsurf(binary, records, cycle)
    reverse = roadsurf(binary, records[::-1, ::-1].copy(), cycle)
    np.testing.assert_array_equal(fmi, reverse[::-1, ::-1])
    for field, column in enumerate(
        (
            "fmi_surface_c",
            "fmi_snow",
            "fmi_water",
            "fmi_ice",
            "fmi_deposit",
            "fmi_secondary_ice",
        )
    ):
        np.testing.assert_allclose(
            fmi[:, :, field].ravel(), expected[column], atol=1e-9, rtol=0
        )
    np.testing.assert_allclose(
        slab(records).ravel(), expected.slab_c, atol=1e-10, rtol=0
    )
    print("Four synthetic cases passed in both column orders.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    check(p.parse_args().binary)
