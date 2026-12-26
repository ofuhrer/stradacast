"""Build a small synthetic observation case and run it entirely offline."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from stradacast import AnalysisState, Forecast, Installation, Reading, RoadObservations

ISSUE = datetime(2026, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)


def prepare(root: Path, weather: Path) -> Path:
    """Create a new case using the GRIB directory written by synthetic.py."""
    base = root / "base.toml"
    base.write_text(f"""
[weather]
loader = "directory"
synthetic = true
path = "{weather.resolve().as_posix()}"
[execution]
hours = 2
[output]
interval_minutes = 15
block_points = 2
products = "members"
variables = ["pavement_temperature", "state", "water", "ice"]
[geography]
exposure = "open"
points = [
  {{id="a", lon=9.45, lat=47.10, elevation=480}},
  {{id="b", lon=9.46, lat=47.11, elevation=485}},
  {{id="c", lon=9.47, lat=47.12, elevation=500}},
  {{id="target", lon=9.47, lat=47.11, elevation=490}},
  {{id="deck", lon=9.46, lat=47.10, elevation=480, structure="bridge"}},
  {{id="outage", lon=9.45, lat=47.12, elevation=482}},
  {{id="masked", lon=9.45, lat=47.11, elevation=480, structure="tunnel"}},
]
""")
    fc = Forecast.from_config(base)
    fc.prepare()
    ((_, points, native, cells),) = fc.forcing_blocks("ch1", ISSUE)
    epoch = ISSUE - 2 * HOUR
    # Invent a two-hour past for this toy example only. Real histories must
    # use independent weather available by the cutoff.
    past = native.isel(member=[0]).assign_attrs(cycle=epoch.isoformat())
    blocks = {"previous": [], "current": []}
    for i in range(len(points)):
        if points.supported.iloc[i]:
            driver = fc.driver(epoch, first_row=i)
            history = driver.history(past, points.iloc[i : i + 1], cells[i : i + 1])
            for name, time in [("previous", ISSUE - HOUR), ("current", ISSUE)]:
                blocks[name].append((i, driver.checkpoint(history, time)))
    for name, time in [("previous", ISSUE - HOUR), ("current", ISSUE)]:
        AnalysisState.write(root / name, fc.driver(epoch), points, time, blocks[name])

    sites = tuple(
        Installation(
            sensor=f"sensor-{i}",
            sample=sample,
            structure="open",
            start=epoch,
            end=ISSUE + HOUR,
        )
        for i, sample in enumerate(("a", "b", "c", "outage"))
    )
    reports = tuple(
        Reading(
            sensor=sites[i].sensor,
            observed=ISSUE - timedelta(minutes=20),
            received=ISSUE - timedelta(minutes=5),
            depth=depth,
            degrees_c=value,
            quality=4,
        )
        for i, depth, value in [
            (0, 0.0, 5.0),
            (1, 0.0, 4.0),
            (2, 0.0, 6.0),
            (1, 0.07, 2.0),
        ]
    )
    packet = RoadObservations(schema_version=1, installations=sites, readings=reports)
    (root / "packet.json").write_text(packet.model_dump_json(indent=2))
    file = root / "forecast.toml"
    file.write_text("""
include = ["base.toml"]
[execution]
initialization = "analysis"
analysis = "current"
[observations]
mode = "both"
previous_analysis = "previous"
path = "packet.json"
radius_km = 10
""")
    return file


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        file = prepare(Path(folder), Path(__file__).parent / "data" / "synthetic")
        engine = Forecast.from_config(file)
        result = engine.run("ch1", ISSUE)
        print(result.verify()["observations"])
        with result.open("observations") as audit:
            print(
                audit[
                    ["initialized", "donor_count", "pavement_temperature_estimate"]
                ].load()
            )
