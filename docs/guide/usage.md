# Running forecasts

## An offline first run

For an installed wheel, start with the [standalone walkthrough](installed.md). For the GRIB example, install from the source tree with CPython 3.12, Rust 1.95 and uv 0.13.17. A system linker and the usual C runtime libraries are required. The first dependency installation can access public registries. Run the following commands from the repository root.

```sh
uv sync --locked
uv run --locked python examples/synthetic.py
uv run --locked stradacast prepare --config examples/offline.toml
uv run --locked stradacast forecast --config examples/offline.toml --model ch1 --init-time 2026-01-01T00:00Z
uv run --locked stradacast inspect --config examples/offline.toml
```

The synthetic GRIB stream deliberately orders members backwards. Read the result by member ID. One sample has 16 physical draws, 11 weather members and eight endpoints over two hours. To see how a treatment schedule changes the column, rerun the forecast using `examples/experiment.toml`. All scenarios use the same weather. The 00:30 UTC action adds salt in the two treatment scenarios and removes snow only under winter maintenance.

## Public data and local files

Set `--model` to `ch1` or `ch2` and `--init-time` to a published initial time with an explicit zone. Full product names also work. The application converts to UTC. There is no search for earlier complete cycles. Use short horizons to test a new source.

| Command | Effect |
|---|---|
| prepare | Write a static network version. Repeat after selection or terrain changes. |
| download | Cache the requested OGD files and return SHA-256 hashes. |
| validate | Check inventory, mapping and initialization compatibility. Field value checks continue during forecast. |
| forecast | Run the solver and commit an immutable directory. |
| benchmark | Run a forecast with timing, peak process RSS, allocated bytes and resolved settings. |
| inspect | Read the last committed manifest. Add --verify to check the entire published payload first. |

Use `stradacast --version` to check installation. All subcommands require `--config FILE`. Commands other than prepare and inspect also take the model, time and optional overrides `--hours N`, `--threads N` and `--control` or `--no-control`. A Balanced control run still has 16 physical draws. A single-configuration control run requires member products and no probability reductions. Standard output contains JSON and logs go to standard error. Parse failure exits with 2 and run failure with 1. Inspect the error category and correct inputs before retrying. A failed forecast leaves the previous CURRENT pointer intact.

Use `examples/point.toml` for an open-sky point or `examples/rhine.toml` for a cross-border road subset. The latter uses swisstopo terrain and surface rasters. The national vector source alone can require several GB during preparation. For replay, retain all downloaded GRIB streams including grid constants under the configured weather directory, set loader to directory and keep the cycle unchanged. Narrow pattern if duplicate messages occur. OGD assets can expire.

`examples/regional.toml` requests a two-hour local replay. `examples/national.toml` selects the eligible national network and full product horizon. Prepare on a large volume first. The default design has 16 times as many road trajectories as one fixed configuration per weather member. Size a short subset first. Allow extra space for source data, checkpoints, file allocation, temporary forcing and previous runs. On the measured national network the prepared surface files occupied 721 MB. Creating them used 513 GB of rasters. The network can be copied between machines together with its CURRENT pointer. See the national trial report in docs/national.md for compressed storage and timings. The earlier four-scenario timings do not apply to Balanced. Start with a regional subset, validate the storage estimate and measure your actual workload.

## Configuration

Use TOML schema 1. Tables merge in include order, the current file wins and Python or CLI overrides apply last. Arrays replace earlier arrays. File paths are relative to the declaring file. Defaults and overrides use the root file directory. Cycles in includes and unknown keys fail. The HTML build includes a machine-readable `config.schema.json` with types, choices, bounds and defaults for the merged plan. Resolve include directives and relative paths before validating against that schema. Individual TOML files can contain include directives. Cross-field rules are checked by the Python model.

```toml
include = ["point.toml"]
[execution]
control = true
[output]
products = "members"
variables = ["surface_temperature", "state"]
```

- Geography accepts WGS84 points with metre elevations and optional bearings clockwise from north, or a selection from swissTLM3D. Omitted point bearings give undefined crosswinds. Combine road filters for bounding box, polygon, canton, municipality, category, road ID and elevation. Default spacing is 100 m. Exposure can use terrain plus local surface, terrain alone or an ideal open sky. The public loader currently expects Swiss road data.
- Weather defaults to OGD with temporary extraction of the mapped cells. Set `weather.cache = "cells"` to retain just the projected weather and its mapping for exact replay. Use `weather.cache = true` for persistent full GRIB caching. Local replay scans by GRIB content. The offline tutorial uses weather.synthetic = true to identify generated input in the manifest. For real files start from the regional example or set weather.synthetic = false. Record the original provider separately for user-supplied files. During multi-cycle replay identical static messages can be repeated in separate files. Retain only one copy of each weather message and one consistent grid. Use `weather.pattern` to select files. Forecast execution never falls back to another source. Advanced physics requires T, P and QV profiles and HHL interfaces.
- Balanced v2 is the default. Set `execution.ensemble = "balanced"` for v1 and use matching analysis and restart directories.
- Balanced uses untreated representative traffic and the [damped dry cold start](materials.md). Set `execution.ensemble = "single"` for configurable materials, actions or other scenarios. Hour one holds the first instantaneous forecast constant. Static fields alone may use lead zero. Restart requires a matching prior run directory, physical settings, scenario and member order, network, grid and timestamp. For spinup, list earlier cycles chronologically in `execution.history`. Each supplies the interval until the next cycle. The forecast clock excludes the spinup.
- Balanced forecasts use [adaptive snow integration](science.md#adaptive-snow-integration). Set `execution.adaptive_snow = false` to use the five-second snow limit throughout. Single mode always uses the fixed limit.
- The default minute step must divide five minutes. The four material layers take thickness in m, conductivity in W/(m K) and volumetric heat capacity in J/(m³ K). Actions take zoned timestamps on step boundaries, salt in g/m² and a ploughed fraction from 0 to 1. With a cold start and no actions, both treatment scenarios follow representative traffic. A restart can retain effects of earlier treatments. The built-in model shares calculations for adjacent scenarios with matching traffic, identical incoming states and the same actions. For preventive salting and winter maintenance it can also reuse a member trajectory if ploughing is the only difference and every differing pass encounters exactly zero snow. It checks the full-precision snow store at the start of the step, before new precipitation. A pass between output endpoints forces separate integration. Each scenario keeps its own output and restart position. Custom models run separately.
- Output intervals of 10, 15, 30 or 60 minutes do not change native information content. Default products are all members. Choose summaries or both to add statistics. Export subsets do not reduce the simulation population. Per-variable overrides replace the default statistic and quantile lists. Named event reductions combine continuous predicates on the same member and instant. See the Rhine example.
- Execution uses available CPUs up to the configured thread limit. Set threads to 1 for serial work. The default 4096 MiB memory budget estimates resident data and reduces the configured spatial block size when necessary. The 512 MiB forcing budget is shared between cycles and capped at a third of the remaining budget. Larger selections spill to temporary arrays on the output volume. The budget is a planning estimate. Library allocations, temporary buffers and filesystem pages may increase process memory. Inspect resources in the manifest for effective settings. Tune spatial and temporal blocks to balance peak memory, file counts and viewport reads.

### Per-road spacing

For a complete selection, supply `geography.road_plan` as a Parquet file relative to the TOML and `geography.road_plan_sha256` as its lowercase SHA-256. Use exactly two columns in order, unique string `UUID` from the pinned road release and numeric `spacing` in metres greater than zero and at most 1000. Each line is sampled at the midpoint of every interval, including the final partial interval. Omit other selectors and scalar spacing. Preparation rejects changed bytes, missing links and ineligible IDs. Adjacent tunnels still inform portal detection.

This layout orders supported locations first, then masked locations, each in latitude, longitude and sample ID order. When changing a plan, prepare a fresh network, rebuild all analysis history and regenerate forecasts and maps. The physical random stream depends on absolute row position.

### Reduced CH2 forecasts

Set `execution.ch2_sampling = "rotating-4-v1"` with Balanced v2, all weather members and unassisted analysis or cold initialization. Use the following summary settings. Omit member selection. CH1 and analysis keep all their physical draws.

```toml
[execution]
ch2_sampling = "rotating-4-v1"

[output]
profile = "probabilistic"
products = "summaries"
checkpoint = false
interval_minutes = 60
statistics = ["mean"]
quantiles = []
```

With the default `"full"` setting each CH2 weather member uses all 16 draws. Rotation selects two complementary pairs per member before the solver. The assignment stays fixed across space and time. The 84 equal-weight paths preserve equal weather weights. Physical frequencies vary from four to six uses per setting. This changes joint probabilities and requires independent validation.

## Spatial concurrency

A spatial batch is the set of road samples computed and published together. StradaCast can divide that batch into sections and compute the same output group concurrently across sections. Each section retains all its ensemble members and times. An ordered writer assembles each chunk directly from those sections. This keeps the batch and chunk sizes fixed when the number of workers changes.

With the native model and no explicit setting, batches of at least 4,096 samples use four sections when at least 32 workers are available within the thread budget. Smaller batches use one section, including a short last batch. For an explicit choice set `execution.spatial_workers` to an integer from 1 through 16. The count is capped by the batch size and the effective thread limit. Custom models receive a whole batch.

```toml
[execution]
threads = 32
spatial_workers = 4
```

This example gives each section eight solver workers. If the budget does not divide evenly, the first sections receive one additional worker each. Compression starts after all sections deliver the current group. Idle coordination threads can remain present during native computation or compression. The thread budget limits concurrent work. The operating system can show additional waiting threads and library threads.

Set `execution.overlap_writes = true` to let the native model compute the next group while writing the previous one. This is off by default. With four or more available workers in the configured budget, the planner reserves one writer coordinator and one compression worker per eight budgeted workers, rounded down with a minimum of one and a maximum of 32. For example, a 256-worker budget leaves 223 for computation. The memory estimate includes one extra group and can reduce the spatial batch size. The manifest reports `compute_threads` and `compression_workers`. Custom models, compute-only benchmarks and smaller thread budgets stay synchronous.

The writer completes each group before accepting the next and waits before reusing a maintenance buffer. Publication requires all writes to succeed. With overlap enabled, the serialization timer counts foreground submission, waiting and checkpoint costs. Background work can run during simulation. Use time through publication to compare performance.

Use `spatial_workers = 1` to measure the same job with a single section and retain multithreaded integration. Both validation and the forecast manifest report the planned section count for a full batch in `resources.spatial_workers`. For parallel batches the individual computation stage times are averages over the sections. The `section_wait` entry accounts for coordination and unequal work across sections. Ordered writing is timed once. Compare complete runs using elapsed time.

## Choosing what to keep

See [product presets](data.md#choosing-products) for lightweight map fields and ensemble statistics. Use [continuous initialization](history.md) for a shared, independently advancing history.

The default `output.profile = "road"` writes `pavement_temperature`, `surface_temperature`, `state`, `conditions`, `water`, `snow`, `ice` and `freezing_temperature` plus spatial quality fields. Snow is water equivalent. This profile preserves all selected members and scenarios at storage precision (float32 for the six continuous fields and uint8 for both codes). The weather group is absent unless selected. Use the versioned network to join samples back to road features.

- Set `output.profile = "full"` for all standard road and atmospheric fields. Enabling `output.diagnostics` requests the full set plus diagnostic fields.
- An explicit `output.variables` list takes precedence over either preset. Enable diagnostics when requesting diagnostic variables. Event predicates may reference fields excluded from export.
- Set `output.compression = "zstd"` to use lossless Zstandard for all Zarr arrays, including coordinates. Confirm the reader supports the Zarr v3 `zstd` codec. The default is `"gzip"`. This setting leaves the restart file unchanged.
- Set `output.checkpoint = false` for frontend snapshots that will never be used to restart. Forecasts save a complete restart state by default. A run without one records a null state digest and is rejected as a restart source.

For a new request the built-in OGD loader reads full assets in sequence. With caching disabled the projected values are temporary. A separate validation followed by a forecast repeats the downloads. With `weather.cache = "cells"`, validation writes a checked bundle in `weather.path`. A repeat with the same network version, model, initialization, horizon, control selection and forcing mode can run offline. It reports `projection_reused = true` and skips checking upstream revisions. Change any of those inputs to request a new bundle. The 1.0 reader uses road-cell cache version 2 after tightening GRIB checks. Populate a fresh cache before going offline. Remove an entry only when it is no longer in use. Explicit download always stores raw assets. Projected input volume and cell counts appear in `native_selection`. Low-level loaders without a prepared network cannot apply this spatial selection.

Use `benchmark --compute-only` or `Forecast.benchmark_compute` to calculate selected products and hash each field in storage precision. This mode writes neither forecast nor checkpoint, leaves CURRENT unchanged and can still use temporary forcing space. The reported logical byte count excludes coordinates and uses uncompressed data types. Use ordinary benchmark mode for end-to-end timings.

Batch timings separate `road_products`, `weather_products` and `quality` from the solver and ensemble statistics. A road-only request skips weather output unless a predicate needs a weather field. Road processing includes any hidden predicate inputs. The solver always advances the complete physical state.

## Python API

```{autoclass} stradacast.Forecast
:members:
:undoc-members:
```

```{autoclass} stradacast.storage.Result
:members:
:undoc-members:
```

## Failed runs and resource checks

`validate` returns a disk estimate in bytes. It checks available space in the output directory or its nearest existing parent. It includes the final state payload, a 1 MiB staging allowance and the sum of simultaneous temporary forcing spills. It excludes downloaded assets, static preparation, actual compression, published forecast arrays and other concurrent writes. Leave additional headroom on the local volume. A successful preflight cannot reserve capacity or guarantee completion.

CLI failures emit a JSON record on stderr with stage, category, inputs, message and remedy. Each progress record is a separate line. Set execution.log_level to DEBUG, INFO, WARNING or ERROR. Argument errors use exit status 2 and the arguments stage. Other failures use status 1 and the requested command as stage. Normal completion uses 0. The CLI suppresses sensitive error details. Keep configuration and local paths free of credentials.

| Category | Python exception | Typical response |
|---|---|---|
| configuration | ValueError, including validation errors | Correct the named fields or command arguments. Check that numerical steps divide 300 seconds. |
| inputs | stradacast.grib.InputError | Restore a complete cycle, grid and native members. Identify duplicates by message metadata. |
| acquisition | stradacast.ogd.AcquisitionError | Confirm cycle availability or explicitly configure the local loader. |
| storage | stradacast.storage.StorageError or an out-of-space write | Check the checkpoint and network versions. Select a volume with enough space and retry. |
| simulation | stradacast.physics.SimulationError | Check state bounds, mass budgets, stability and forcing validity. |
| filesystem | OSError | Check paths and permissions. Prepare the configured network if it has no current version. |
| internal | Unexpected exception | Reproduce with a minimal example and retain the software version. |

In Python, catch InputError before ValueError. After failure, read the existing CURRENT pointer only if one was previously published. Never read a staging directory as a forecast.

## Measuring a local deployment

Use `examples/scale.toml` to reproduce the national open-sky workload with your own staged cycle. Check the epoch if using an earlier archive. Place one cycle and grid in the configured directory. Prepare the network once. Validate first, inspecting the resource plan and estimated logical bytes. The member profile can produce terabytes before compression. For a bounded pilot set the horizon with `--hours`, switch to compact and use a regional road selection as in `examples/map.toml`. That example requests public data. Use a directory source if replaying a local archive.

```sh
stradacast prepare --config examples/scale.toml
stradacast validate --config examples/scale.toml --model ch1 --init-time 2026-12-18T06:00Z
stradacast benchmark --compute-only --config examples/scale.toml --model ch1 --init-time 2026-12-18T06:00Z
```

Run the ordinary benchmark without the compute-only flag to measure through publication. Record the network version, cycle, horizon, cache state, exposure, initial conditions, membership, output settings, storage type and available CPU and memory. Retain the run manifest with the measured elapsed time. Use a different root for experimental changes.
