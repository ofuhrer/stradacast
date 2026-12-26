"""A reproducible point run requiring only an installed StradaCast distribution."""

from datetime import UTC, datetime
from pathlib import Path

from .config import Config
from .execution import Forecast
from .labelled import example_weather


def example(
    root: str | Path,
    *,
    restart: Path | None = None,
    hours: int = 2,
    control: bool = False,
) -> Forecast:
    """Configure an open-sky point with no remote input or cache dependency."""
    base = Path(root).resolve()
    return Forecast(
        Config.model_validate(
            dict(
                cache=base / "cache",
                weather=dict(loader="directory", synthetic=True, path=base / "weather"),
                geography=dict(
                    network=base / "network",
                    exposure="open",
                    points=[
                        dict(id="valley", lon=9.45, lat=47.1, elevation=480, bearing=60)
                    ],
                ),
                execution=dict(
                    hours=hours,
                    threads=2,
                    control=control,
                    initialization="restart" if restart else "cold",
                    restart=restart,
                ),
                output=dict(path=base / "runs", interval_minutes=15, products="both"),
            )
        )
    )


def demo(root: Path) -> dict:
    cycle = datetime(2026, 1, 1, tzinfo=UTC)
    job = example(root)
    network = job.prepare()
    weather = example_weather()
    plan = job.validate("ch1", cycle, weather=weather)
    run = job.run("ch1", cycle, weather=weather)
    meta = run.verify()
    data = run.series(
        network,
        ["valley"],
        ["pavement_temperature_mean"],
        group="representative/summaries",
    )
    return dict(
        plan=plan["plan"],
        network=str(network),
        result=str(run.path),
        id=meta["id"],
        sample="valley",
        time_axis=meta["time_axis"],
        pavement_temperature_mean_C=data.pavement_temperature_mean.values[0].tolist(),
    )
