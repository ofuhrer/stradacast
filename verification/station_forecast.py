"""Generate open-horizon forecasts at station coordinates without loading observations."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from stradacast import Forecast
from stradacast.config import Config, Point

FIELDS = ("native_air_temperature", "air_temperature", "dew_point", "direct", "diffuse")


def geometry(path: Path) -> list[Point]:
    columns = [
        "station_abbr",
        "station_coordinates_wgs84_lon",
        "station_coordinates_wgs84_lat",
        "station_height_masl",
    ]
    table = pd.read_csv(
        path,
        encoding="cp1252",
        sep=";",
        usecols=columns,
        dtype={"station_abbr": str},
        keep_default_na=False,
    )
    if (
        table.empty
        or not table.station_abbr.str.fullmatch("[A-Z0-9]{3}").all()
        or not table.station_abbr.is_unique
    ):
        raise ValueError("Expected distinct three-character station codes")
    return [
        Point(id=code, lon=lon, lat=lat, elevation=height)
        for code, lon, lat, height in table[columns].itertuples(index=False, name=None)
    ]


def forecast(
    stations: Path,
    raw: Path,
    root: Path,
    model: str,
    cycle: datetime,
    hours: int,
    threads: int,
):
    cfg = Config.model_validate(
        dict(
            cache=root / "static",
            weather=dict(loader="directory", path=raw, pattern="*.grib2"),
            geography=dict(
                network=root / "network", points=geometry(stations), exposure="open"
            ),
            execution=dict(
                hours=hours,
                threads=threads,
                ensemble="single",
                scenarios=["natural"],
                initialization="cold",
            ),
            output=dict(
                path=root / model,
                interval_minutes=60,
                products="members",
                variables=FIELDS,
                diagnostics=True,
                checkpoint=False,
            ),
        )
    )
    api = Forecast(cfg)
    api.prepare()
    return api.run(model, cycle)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stations", type=Path)
    p.add_argument("raw", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("model", choices=["ch1", "ch2"])
    p.add_argument(
        "--cycle",
        type=datetime.fromisoformat,
        default=datetime(2026, 12, 18, 6, tzinfo=UTC),
    )
    p.add_argument("--hours", type=int, default=27)
    p.add_argument("--threads", type=int, default=6)
    args = p.parse_args()
    run = forecast(**vars(args))
    print(args.model, run.metadata["network_version"], run.metadata["checksums_digest"])


if __name__ == "__main__":
    main()
