# StradaCast

Experimental road weather forecasts for Switzerland and Liechtenstein. StradaCast runs a Rust pavement model for each ICON-CH1-EPS or ICON-CH2-EPS trajectory. The Python package prepares road geometry, reads one explicit forecast cycle, applies local exposure and elevation corrections and writes arrays for downstream applications.

**Version 2.3.0 · experimental forecasts.** [Balanced v2](docs/guide/science.md) runs by default in the CLI and Python Forecast client. Each weather member drives 16 physical draws under untreated representative traffic. CH1 produces 176 road trajectories, CH2 produces 336 and control-only runs produce 16. The default needs no road observations. [Optional road temperatures](docs/guide/observations.md) can initialize measured roads or provide separate estimates at ungauged locations.

With an optional [per-road plan](docs/guide/usage.md#per-road-spacing), each road has its own sample spacing. [Rotating CH2](docs/guide/usage.md#reduced-ch2-forecasts) retains all 21 weather members and evaluates 84 physical trajectories for summary products. Full sampling remains the default.

[Temperature calibration](docs/guide/calibration.md) applies an external frozen fit to a published unassisted forecast. The Python API returns raw and adjusted diagnostics side by side. No fitted parameters are bundled.

The new ensemble varies bridge structure and surface water retention. Start a fresh history for v2. To keep a v1 history, set `ensemble = "balanced"` under `[execution]` and retain the original forecast clock. See [migration](docs/guide/development.md#compatibility).

The [migration guide](docs/guide/release.md) covers the new array layout, single-configuration experiments and restart requirements. Do not use these experimental forecasts to direct traffic, maintenance or public warnings.

## Try the installed package

The source tag is **v2.3.0**. The published 2.0.0 tag retains Balanced v1.
Install the matching wheel into a Python 3.12 environment. Dependencies need a package
index or a populated cache. The example itself runs offline from an empty directory.

```sh
python -m pip install /path/to/stradacast-2.3.0-*.whl
stradacast --version
stradacast demo ./valley
```

This creates a synthetic open-sky point, a complete CH1-shaped ensemble, summary
statistics and a restart checkpoint. The JSON response includes the effective plan,
pinned network, result directory and eight mean pavement temperatures in °C.
Inspect the same publication from a new Python process.

```python
from stradacast import Result

run = Result.latest("valley/runs")
print(run.verify()["provenance"])
print(run.series("valley/network", ["valley"], ["water", "pavement_temperature"]))
```

See [the installed example](docs/guide/installed.md) for changing hourly weather,
estimating work, reading a time range and resuming. From an existing development
checkout, use `uv sync --locked` and `uv run --locked stradacast demo ./valley`.

## What a frontend receives

The default forecast publishes pavement and surface temperatures, road state, condition flags, liquid water, snow water equivalent, ice and freezing temperature for each road sample, physical draw and weather member. Samples lie along road vectors at up to 100 m spacing. Geometry is stored once per network. The [frontend example](examples/frontend.toml) runs a two-hour regional ensemble without a restart file.

Set `output.profile = "full"` for the previous comprehensive fields and `weather.cache = true` to retain full-domain OGD assets. The default OGD forecast downloads one asset at a time and keeps only the required ICON cells temporarily. To repeat a run offline for the same network and cycle, set `weather.cache = "cells"` before validation or forecasting. See [measured cell counts and storage](docs/storage.md).

## Choosing a workload

For pavement-only maps, start with `output.profile = "compact"` to publish mean pavement temperature, subzero and wet-subzero probabilities and valid counts. The standalone viewer requires surface temperature and state. Use [probabilistic output](examples/probabilistic.toml) for quantiles and road-state probabilities. A frontend can [read a window](docs/guide/data.md) of a published run without loading the full domain.

For continuous initialization, [advance a deterministic analysis history](docs/guide/history.md) independently of forecast delivery. Each checkpoint can start both forecast systems. The caller supplies the analyses and chooses when to launch a forecast.

Use the [motorway example](examples/motorways.toml) to start with a smaller network. The [national Balanced trials](docs/national.md#balanced-20-measurements) cover 1,877,618 samples on road vectors. On a 128-core server, the [benchmark solver with simultaneous multithreading](docs/acceleration.md) published all hourly road members under open sky in 26 min 32 s for CH1 (116 GB) and 4 h 56 min 4 s for CH2 (856 GB). These times improve on 2.0 but still exceed the 10- and 30-minute targets. Use `validate` to estimate storage before running the [open-sky workload](examples/scale.toml). Zstandard compression is available with `output.compression = "zstd"`.

## Reproduce the 2.3.0 source release

The following example uses Balanced v2. In an existing checkout of this tag, skip the clone and change-directory steps. There is no PyPI release. In a source checkout, use CPython 3.12, uv 0.13.17 and Rust 1.95 with a system linker. Development targets are Apple Silicon and Linux x86-64. Slim Linux images also need runtime libraries including libexpat. Dependency installation needs network access or a populated cache. No service credentials are required. If macOS reports a LINKEDIT error, use the [Apple Silicon build instructions](docs/guide/development.md#apple-silicon-builds).

```sh
git clone --branch v2.3.0 --depth 1 https://github.com/ofuhrer/stradacast.git
cd stradacast
uv sync --locked
uv run --locked stradacast --version
uv run --locked python examples/synthetic.py
uv run --locked stradacast prepare --config examples/offline.toml
uv run --locked stradacast forecast --config examples/offline.toml --model ch1 --init-time 2026-01-01T00:00Z
uv run --locked stradacast inspect --config examples/offline.toml --verify
```

This writes eight 15-minute endpoints for one synthetic point, 16 physical draws and 11 weather members to a new version under `examples/data/offline-runs`. The first endpoint is 00:15 UTC. Use the Python API to run another forecast from the prepared network.

```python
from datetime import datetime
from stradacast import Forecast

fc = Forecast.from_config("examples/offline.toml")
run = fc.run("icon-ch1-eps", datetime.fromisoformat("2026-01-01T00:00Z"))
with run.open("representative/members") as road:
    print(road.surface_temperature.isel(sample=0).load())
```

A separate reader can pin the published run without running the model. Full verification reads the entire forecast once. For large archives do this on ingestion, outside interactive map requests.

```python
from stradacast import Result

published = Result.latest("examples/data/offline-runs")
manifest = published.verify()
print(manifest["network_version"], list(manifest["groups"]))
```

## Use real data

For a single open-sky point, replace the configuration with `examples/point.toml`, repeat preparation and specify an available UTC initialization time. The default loader downloads MeteoSwiss open forecast fields. Save local copies to reproduce an older cycle. For a road subset see `examples/rhine.toml`. Its first preparation can download several GB of swisstopo data. Read the resource estimates before using `examples/national.toml`.

## Source checkout guide

- [User guide](docs/guide/usage.md), [output dictionary](docs/guide/data.md) and [developer guide](docs/guide/development.md)
- [Balanced science](docs/guide/science.md), [surface processes](docs/guide/materials.md), [input audits](docs/decisions/002-forcing.md) and [comparison with RoadSurf](docs/comparison.md)
- [Requirements](SPECIFICATION.md), [architecture](ARCHITECTURE.md), [2.0 release evidence](docs/release-2.md) and [changes](CHANGELOG.md)

Original software is under BSD-3-Clause. Inputs are obtained separately. Credit MeteoSwiss for ICON-CH forecasts and the Federal Office of Topography swisstopo for swissTLM3D, swissBOUNDARIES3D, swissALTI3D and swissSURFACE3D Raster where used. Retain dataset versions and attribution in downstream products. No restricted measurements ship with StradaCast.
