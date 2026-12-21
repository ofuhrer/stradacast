"""Generate a small, entirely synthetic ICON-like 2 h ensemble for the offline tutorial."""

from datetime import UTC, datetime
from pathlib import Path

import eccodes as ec
import numpy as np

from stradacast.grib import FIELDS, GRID, GUST, MEANS, MODELS, SUMS, Request


def encode(
    field,
    lead,
    member,
    model="ch1",
    grid="a" * 32,
    hour=0,
    overrides=None,
    date=20260101,
):
    code = next(k for k, v in FIELDS.items() if v == field)
    g = ec.codes_grib_new_from_samples("GRIB2")
    try:
        for k, v in dict(
            centre=215,
            generatingProcessIdentifier=MODELS[model][0],
            gridDefinitionTemplateNumber=101,
            uuidOfHGrid=grid,
            productDefinitionTemplateNumber=1,
            perturbationNumber=member,
            dataDate=date,
            dataTime=hour * 100,
            stepType="avg"
            if field in MEANS
            else "accum"
            if field in SUMS
            else "max"
            if field == GUST
            else "instant",
            endStep=lead,
            discipline=code[0],
            parameterCategory=code[1],
            parameterNumber=code[2],
            typeOfFirstFixedSurface=code[3],
            scaleFactorOfFirstFixedSurface=0,
            scaledValueOfFirstFixedSurface=code[4],
        ).items():
            ec.codes_set(g, k, v)
        if field in SUMS + MEANS:
            ec.codes_set(g, "startStep", 0)
        if field == GUST:
            ec.codes_set(g, "startStep", lead - 1)
        v = {
            "T_2M": 272 + min(lead, 2) + member * 0.1,
            "TD_2M": 271,
            "T_G": 272,
            "PS": 95500,
            "CLAT": 47.1,
            "CLON": 9.45,
            "FR_LAND": 1,
            "HSURF": 480,
            "CLCT": 65,
            "VIS": 2000,
            "SNOWLMT": 550,
            "U_10M": 2,
            "V_10M": 1,
            "ASOD_S": 100 * min(lead, 2),
            "ASWDIR_S": 60 * min(lead, 2),
            "ASWDIFD_S": 40 * min(lead, 2),
            "ATHD_S": 300,
            "TOT_PREC": 0.2 * lead,
            "RAIN_GSP": 0.1 * lead,
            "SNOW_GSP": 0.1 * lead,
            "GRAU_GSP": 0,
            "VMAX_10M": 6,
        }[field]
        values = np.full(16, (overrides or {}).get(field, v), dtype=float)
        if field == "CLAT":
            values += np.arange(16) // 4 * 0.01
        if field == "CLON":
            values += np.arange(16) % 4 * 0.01
        ec.codes_set_values(g, values)
        return ec.codes_get_message(g)
    finally:
        ec.codes_release(g)


def fixture_messages(r, overrides=None):
    for f in GRID:
        yield (f, 0, 0), encode(f, 0, 0, r.model)
    for f, h in r.fields():
        for m in reversed(r.members):
            yield (
                (f, h, m),
                encode(
                    f,
                    h,
                    m,
                    r.model,
                    hour=r.cycle.hour,
                    date=int(r.cycle.strftime("%Y%m%d")),
                    overrides=overrides(m) if overrides else None,
                ),
            )


if __name__ == "__main__":
    root = Path(__file__).resolve().parent / "data" / "synthetic"
    root.mkdir(parents=True, exist_ok=True)
    with (root / "example.grib2").open("wb") as output:
        request = Request("ch1", datetime(2026, 1, 1, tzinfo=UTC), 2)
        for _, message in fixture_messages(request):
            output.write(message)
