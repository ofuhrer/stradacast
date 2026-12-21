"""Exercise all native lead hours on synthetic local GRIBs, independent of OGD."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from examples.synthetic import fixture_messages
from stradacast import Forecast
from stradacast.grib import MODELS, Request


def check(root: Path, model: str):
    _, members, hours = MODELS[model]
    cycle = datetime(2026, 1, 1, tzinfo=UTC)
    raw = root / model
    raw.mkdir()
    request = Request(model, cycle, hours)
    with (raw / "data.grib").open("wb") as output:
        n = 0
        for _, msg in fixture_messages(request):
            output.write(msg)
            n += 1
    kwargs = dict(
        cache=root / "cache",
        geography={"network": root / "network"},
        weather={"path": raw},
        output={
            "path": root / "runs",
            "products": "members",
            "profile": "full",
            "block_times": 12,
            "interval_minutes": 60,
        },
        execution={"hours": hours, "threads": 4},
    )
    fc = Forecast.from_config("examples/offline.toml", **kwargs)
    fc.prepare()
    full = fc.run(model, cycle)
    kwargs["execution"].update(control=True, threads=1)
    control = Forecast.from_config("examples/offline.toml", **kwargs).run(model, cycle)
    variables = 0
    for group in (*fc.config.execution.scenarios, "weather"):
        with (
            full.open(group + "/members") as ds,
            control.open(group + "/members") as ctr,
        ):
            assert ds.sizes["time"] == hours and ds.sizes["member"] == members
            assert ds.sel(member=[0]).load().identical(ctr.load()), group
            if group != "weather":
                assert ds.sizes["physical"] == 16
                assert np.isfinite(ds.surface_temperature.values).all()
                assert (ds.state.values > 0).all()
            variables += len(ds.data_vars)
    return dict(
        model=model,
        synthetic=True,
        hours=hours,
        members=members,
        messages=n,
        scenarios=list(fc.config.execution.scenarios),
        trajectories=full.metadata["road_trajectories"],
        identical_control_variables=variables,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for model in MODELS:
            print(json.dumps(check(Path(tmp), model)), flush=True)
