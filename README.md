# StradaCast

Experimental road weather forecasts for Switzerland and Liechtenstein. StradaCast runs a Rust pavement model for each ICON-CH1-EPS or ICON-CH2-EPS trajectory. The Python package prepares road geometry, reads one explicit forecast cycle, applies local exposure and elevation corrections and writes arrays for downstream applications.

**Version 1.1.0 · public source · experimental forecasts.** The [1.x software contract](docs/guide/release.md) covers the documented Python interface, command line and file readers. See the [compatibility guide](docs/guide/development.md#compatibility) and [scientific assessment](docs/assessment.md). Independent forecast skill remains unverified. Both national forecasts met their runtime targets once after warm-up. Do not use these outputs to direct traffic, maintenance or public warnings. The four scenarios describe assumptions about traffic, salt and ploughing. They have no assigned probabilities. Observations are confined to separate offline verification.

**New in 1.1** · [Winter physics, physical ensembles and continuous road state](docs/guide/science.md). Existing plans retain column-2. Choose column-3 for untreated winter roads or use the Python Balanced driver to cross 16 physical draws with each forecast member. The national timings below apply to the earlier model.

## What a frontend receives

The default forecast publishes surface temperature, road state, condition flags, liquid water, snow water equivalent, ice and freezing temperature for each road sample, member and scenario. Samples lie along road vectors at up to 100 m spacing. Geometry is stored once per network. The [frontend example](examples/frontend.toml) runs a two-hour regional ensemble without a restart file.

Set `output.profile = "full"` for the previous comprehensive fields and `weather.cache = true` to retain full-domain OGD assets. The default OGD forecast downloads one asset at a time and keeps only the required ICON cells temporarily. To repeat a run offline for the same network and cycle, set `weather.cache = "cells"` before validation or forecasting. See [measured cell counts and storage](docs/storage.md).

## What national runs cost

[Measured national benchmarks](docs/national.md) cover 1,877,618 road samples, including 15,342 masked samples. On a 128-core server the [warmed CH1 forecast](docs/national.md#national-runs-on-128-cores) published in **9 min 19 s** and the [warmed CH2 forecast](docs/national.md#national-ch2-with-overlapping-writes) in **29 min 50 s**. Both included full hourly member output and restart files. Including the separate validation passes brings the totals to 11 min 44 s and 35 min. These are single runs of different builds on one winter cycle.

The prepared terrain-aware network occupies 721 MB and can be [copied to another machine](docs/storage.md#moving-a-prepared-network-to-a-laptop). Its 513 GB of source rasters are only needed for preparation. Use the [motorway example](examples/motorways.toml) to start with a smaller road selection.

For a map that only needs state and condition flags, set `output.variables = ["state", "conditions"]` and `output.checkpoint = false`. The [national open-sky CH1 example](docs/national.md#a-national-map-of-state-and-condition-codes) used 770 MB for all 33 hours, 11 members and four scenarios. This selection omits continuous variables such as pavement temperature.

If your reader supports Zstandard, set `output.compression = "zstd"`. In [tests on national forecast blocks](docs/national.md#compression-comparison), this reduced write time while preserving every field. Gzip remains the default.

## Run a forecast offline

Start with the [tagged source](https://github.com/ofuhrer/stradacast/releases/tag/v1.1.0). There is no PyPI release. In a source checkout, use CPython 3.12, uv 0.13.17 and Rust 1.95 with a system linker. Development targets are Apple Silicon and Linux x86-64. Slim Linux images also need runtime libraries including libexpat. Dependency installation needs network access or a populated cache. No service credentials are required. If macOS reports a LINKEDIT error, use the [Apple Silicon build instructions](docs/guide/development.md#apple-silicon-builds).

```sh
git clone --branch v1.1.0 --depth 1 https://github.com/ofuhrer/stradacast.git
cd stradacast
uv sync --locked
uv run --locked stradacast --version
uv run --locked python examples/synthetic.py
uv run --locked stradacast prepare --config examples/offline.toml
uv run --locked stradacast forecast --config examples/offline.toml --model ch1 --init-time 2026-01-01T00:00Z
uv run --locked stradacast inspect --config examples/offline.toml --verify
```

This writes eight 15-minute endpoints for one synthetic point and 11 members to a new version under `examples/data/offline-runs`. The first endpoint is 00:15 UTC. Use the Python API to run another forecast from the prepared network.

```python
from datetime import datetime
from stradacast import Forecast

fc = Forecast.from_config("examples/offline.toml")
run = fc.run("icon-ch1-eps", datetime.fromisoformat("2026-01-01T00:00Z"))
with run.open("natural/members") as road:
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
- [Scientific assumptions](docs/decisions/003-physics.md), [input audits](docs/decisions/002-forcing.md) and [comparison with RoadSurf](docs/comparison.md)
- [Requirements](SPECIFICATION.md), [architecture](ARCHITECTURE.md), [phase evidence](PROGRESS.md) and [changes](CHANGELOG.md)

Original software is under BSD-3-Clause. Inputs are obtained separately. Credit MeteoSwiss for ICON-CH forecasts and the Federal Office of Topography swisstopo for swissTLM3D, swissBOUNDARIES3D, swissALTI3D and swissSURFACE3D Raster where used. Retain dataset versions and attribution in downstream products. No restricted measurements ship with StradaCast.
