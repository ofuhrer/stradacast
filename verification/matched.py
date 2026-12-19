"""Shared replay checks for verification experiments on immutable local forecasts."""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from stradacast import Forecast
from stradacast.config import Config
from stradacast.ogd import checksum
from stradacast.storage import Result


@contextmanager
def matched(config: Config, run: Result, block: int):
    """Validate the archived member axis, timestamps, raw inputs and native mapping."""
    meta = run.metadata
    req = config.plan(meta["model"], datetime.fromisoformat(meta["init_time"]))
    if (
        block < 1
        or config.weather.loader != "directory"
        or config.execution.initialization != "cold"
        or config.physics.material != "asphalt"
        or req.control
        or meta["mode"] != "raw_ensemble"
        or meta["config"]["execution"]["initialization"] != "cold"
        or meta["exported_members"] != list(req.members)
        or meta["time_axis"]["interval_minutes"] != config.output.interval_minutes
    ):
        raise ValueError(
            "Require local raw inputs, a cold asphalt ensemble and matching member output"
        )
    engine = Forecast(config)
    with (
        engine._validated(req) as (points, cycles, key, _),
        run.open("natural/members") as archive,
        TemporaryDirectory() as temporary,
    ):
        if key != meta["restart_contract"] or len(cycles) != 1:
            raise ValueError("Network, physics or run contract differs")
        cycle = cycles[0]
        assets = sorted({msg.path for msg in cycle.inventory.values()})
        if [
            dict(file=p.name, sha256=checksum(p), bytes=p.stat().st_size)
            for p in assets
        ] != meta["input_assets"]:
            raise ValueError("Raw inputs differ from the archived forecast")
        np.testing.assert_array_equal(archive.member.values, list(req.members))
        np.testing.assert_array_equal(archive["sample"].values, np.arange(len(points)))
        cycle.decode(
            config.execution.forcing_memory_mib * 2**20, Path(temporary) / "native"
        )
        yield points, cycle, archive, req, key


def check_pavement(archive, region, mask, base):
    stored = archive.pavement_temperature.isel(sample=region).values[mask]
    np.testing.assert_array_equal(
        base.astype(stored.dtype), stored, err_msg="Reference forecast differs"
    )
