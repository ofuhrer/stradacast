"""Offline continuous analysis and independent forecast forks. Run as a module."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.synthetic import fixture_messages
from stradacast import AnalysisState, BalancedV2, Forecast

PLAN = Path(__file__).with_name("offline.toml")
HOUR = timedelta(hours=1)


def demo(root: Path):
    """Run three synthetic analysis intervals, skipping forecast delivery at hour two."""
    epoch = datetime(2026, 1, 1, tzinfo=UTC)
    common = dict(cache=root / "cache", geography=dict(network=root / "network"))

    def source(model, start, control, **execution):
        raw = root / f"{model}-{start.hour}-{control}"
        api = Forecast.from_config(
            PLAN,
            **common,
            execution=dict(hours=1, control=control, **execution),
            weather=dict(path=raw),
            output=dict(path=root / "runs", products="members", checkpoint=False),
        )
        raw.mkdir()
        request = api.config.plan(model, start)
        with (raw / "fixture.grib2").open("wb") as stream:
            for _, message in fixture_messages(request):
                stream.write(message)
        return api

    driver = BalancedV2(epoch)
    state = None
    forecasts = []
    for i in range(3):
        start = epoch + i * HOUR
        end = start + HOUR
        # For demonstration a synthetic one-member stream stands in for analyses.
        analysis = source("ch1", start, True)
        if i == 0:
            analysis.prepare()
        ((offset, points, forcing, cells),) = analysis.forcing_blocks("ch1", start)
        state = driver.advance(forcing, points, cells, state)
        saved = AnalysisState.write(
            root / f"history-{i}", driver, points, end, [(offset, state)]
        )
        # A different process could now resume from this directory.
        ((driver, state),) = saved.blocks(points, end)
        if i == 1:
            continue
        for model in ("ch1", "ch2"):
            forecast = source(
                model, end, False, initialization="analysis", analysis=saved.path
            )
            run = forecast.run(model, end)
            run.verify()
            forecasts.append((end, model, run.metadata["road_trajectories"]))
    return forecasts


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        for issue, name, paths in demo(Path(folder)):
            print(issue.isoformat(), name, paths)
