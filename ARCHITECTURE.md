# StradaCast architecture

[System architecture and repository boundaries](docs/guide/system.md)

[Requirements](SPECIFICATION.md) · [Implementation roadmap](ROADMAP.md) · [Scientific background](docs/road-weather-review.md)

For 2.0 use the [programmatic interfaces](docs/guide/components.md), [continuous state contract](docs/guide/history.md) and [version matrix](docs/guide/development.md#compatibility). The release uses a Rust column model with Python orchestration, GeoParquet geometry and Zarr v3 forecast groups.

**Design baseline · 17 December 2026.** StradaCast is a Python library and CLI for one explicitly requested ICON cycle per run. The program produces files for a separate frontend. It uses a single CPU server and local storage. This document describes the proposed implementation. The numerical backend and the dynamic file format depend on prototype results.

## One forecast from request to map

```text
                     PREPARATION, REUSED ACROSS FORECASTS
  swissTLM3D + terrain + surface  →  road samples, horizons, masks
  ICON grid constants           →  per-grid indices and weights
                                      │
                     FORECAST, ONE MODEL AND CYCLE
  TOML + overrides  →  validated plan  │
                         │            │
  OGD or local GRIB  →  field manifest and strict validation
                         │            │
                         └──────┬─────┘
                                ↓
                normalized forcing for a spatial batch
                                ↓
                       local downscaling
                                ↓
  cold start, spin-up  →  physical × weather simulation
  or restart or analysis        ↓
                    state flags and diagnostics
                                ↓
                  optional ensemble reductions
                                ↓
                 staged partitions and manifest
                                ↓
                     complete local result
                       ↙               ↘
            external frontend      verification ← independent observations
```

A developer can call each stage independently. The top-level API and CLI produce the same validated plan and use the same stage implementations. No stage schedules subsequent runs. A failed invocation reports its cause and leaves previous results intact.

## Components and contracts

| Component | Receives | Returns or owns |
|---|---|---|
| `config` and `cli` | TOML, explicit arguments, source locations | Typed, immutable run plan, resource limits and output selections |
| `geography` | Road selection or point coordinates, swisstopo layers | Static GeoParquet network, terrain metadata, coverage masks and geometry version |
| `forcing` | One model, reference time, member set, field requirements and time bounds | Interchangeable OGD and directory loaders, message inventory, grid constants, normalized xarray batches |
| `downscaling` | Native forcing and prepared locations for one grid | Local member forcing with time bounds, units, exposure and confidence flags |
| `observations` (opt-in) | Normalized local packet and two consecutive hourly analyses | [Sparse Balanced v2 initialization and separate temperature estimate](docs/guide/observations.md) |
| `physics` | Local forcing, layer profiles, scenario schedules and prior state | New state, fluxes, transfers, conservation residuals and optional checkpoints |
| `products` | Member trajectories and diagnosed quantities | Versioned state and process flags, optional statistics and event predicates at output times |
| `storage` | Selected fields, coordinates, IDs, schemas and provenance | Staged writes, consistency checks, committed manifest and lazy result reader |
| `execution` | Run plan, plugins and memory budget | Pipeline coordination, deterministic batch sizes and order where needed, worker limits and stage timings |
| `verification/` | Completed forecasts and independently prepared observation tables | Matched samples, comparisons and reports outside the forecasting distribution |

Keep all reusable production Python code under `src/stradacast/`. Keep verification, benchmarks, tests and documentation alongside it. Keep private retrieval adapters and restricted fixtures outside the public repository. An optional native extension has a narrow numerical interface. Its presence does not change how a client starts a forecast or reads output.

### Proposed public interface

The following sketch illustrates the contract for implementation and documentation. The package has not yet been built.

```python
from datetime import datetime, timezone
from stradacast import Forecast

forecast = Forecast.from_config("regional.toml")
result = forecast.run(
    model="icon-ch1-eps",
    init_time=datetime(2026, 12, 17, 6, tzinfo=timezone.utc),
)
```

The proposed result is a handle to completed output, with a lazy xarray view. A caller may load a small selection into memory. A national run streams directly to its configured output directory. The CLI equivalent is `stradacast forecast --config regional.toml --model icon-ch1-eps --init-time 2026-12-17T06:00:00Z`. The example date requires archived local inputs once OGD retention expires.

| CLI command | Responsibility |
|---|---|
| `prepare` | Acquire static datasets, prepare a chosen area, and reuse unchanged derived data. |
| `download` | Resolve the exact request and save raw inputs and a checksum manifest locally. |
| `validate` | Check configuration, expected input inventory, grid and restart compatibility without integration. |
| `forecast` | Execute one validated plan and commit results. |
| `inspect` | Report versions, dimensions, coverage, provenance and available fields without reading every value. |
| `benchmark` | Run named scientific or performance workloads with machine-readable results and environment details. |

Resolve configuration in the order defined by CFG-01. A run must have one unambiguous model, UTC cycle, initialization strategy, source and output location. Reject unknown settings and incompatible combinations early. For example, a control-only execution requesting ensemble probabilities is invalid. Exporting only the control from a full run still requires every input member. Distinguish feature selection in `execution` from field and member selection in `output`.

## Data identity and failure handling

**Static preparation.** Give road segments persistent source IDs and samples stable identities within a network version. Compute along-road distances and length weights in LV95. Split at structure boundaries before sampling. Preserve the original vertical level at crossings. Cache a geometry version derived from source releases, tile checksums, selection, sampling and horizon settings. A change in ICON grid invalidates that grid’s mapping without requiring new horizons. Changes to an obstacle tile invalidate all horizons whose search area intersects it. A changed network must invalidate incompatible restart state.

**Weather loader contract.** Both loaders enumerate candidate GRIB messages for the plan. Match model, grid, cycle, member, variable, level, statistical processing and interval bounds. Local filenames may prune the search. Validate against decoded metadata. Reject duplicates with conflicting content, gaps, incompatible grids and unexpected units. Preserve control member 0 once. Request a complete atmosphere for the chosen downscaling mode. A missing advanced field never triggers an implicit downgrade.

**Forcing normalization.** Represent instantaneous values separately from integrated quantities. Within a single cycle, recover interval mass by differencing cumulative precipitation. Recover the interval mean of a running mean by differencing its time integral and dividing by the interval duration. For the first interval use a zero integral only when the product is known to start at zero. Distribute interval amounts conservatively over integration steps. Compare grid shortwave components and precipitation sums with their totals.

The [open ICON audit](docs/icon-audit.md) found an unexplained positive CH2 precipitation residual. Before fixing a phase scheme, test consecutive leads, both control and perturbed data, multiple regimes and the road domain. Distinguish a physically unresolved phase from a missing message. Keep measured closure residuals in diagnostics. An unresolved share cannot simply disappear or be assigned to rain by default. If no documented conservative treatment applies, fail the affected request explicitly.

**Publication.** Stage partitions in a unique local directory on the target filesystem. Verify requested coverage and checksums, then write a final manifest and atomically expose the completed run. Readers use only complete manifests. A failure leaves diagnostics and no discoverable partial forecast. A fresh attempt cannot overwrite an earlier successful run. Sanitize logs and provenance, including expiring URLs. Keep source reference time, valid interval, run generation time and historical issue time distinct.

## Scientific computation

### Batch boundary

Normalize units and coordinates using labelled arrays outside the numerical loop. Gather native cells once per spatial batch, then supply contiguous arrays with explicit shapes and units to the selected solver. A conceptual call is `advance_batch(state, forcing, profiles, schedule, time_bounds, outputs)`. It advances multiple trajectories through a time block. Avoid a Python call per member, sample or integration step.

| Object | Logical dimensions | Important constraint |
|---|---|---|
| Native forcing | cell, member, time, optional level | Grid identity and averaging bounds are explicit. |
| Local atmosphere | sample, member, time | Share across maintenance scenarios. |
| Road state | sample, scenario, physical × weather path, layer or store | Track temperature, water, ice, frost, snow, salt and solver memory. |
| Member products | sample, physical (Balanced roads), member, time per scenario | Keep IDs stable across batches and exported variables. |
| Summaries | sample, time, scenario, statistic or class | Derive from a complete member set before filtering member output. |

The development default `execution.ensemble = "balanced-v2"` uses `ensemble.BalancedV2` with column-3 and representative traffic. The executor preserves each draw and meteorological member across cycle boundaries. It orders restart paths by physical draw first, then weather member. Statistics and joint events use all paths before output selection. The member product restores both coordinates. Native weather products have no physical axis. Explicit single mode runs each selected scenario with a fixed configuration.

Different solver implementations declare their required forcing and state schema. Compare equivalent physics across languages. Use RoadSurf as a separate scientific comparator. Differences between physical models cannot measure the cost of an implementation language.

### Time, scenarios and restarts

The integrator advances chronologically. Subdivide steps at maintenance actions and output boundaries as necessary, apply each action once and ensure the restart encodes which actions have already occurred. Apply the same schedule to every weather member of a scenario. Never pool scenarios to create probabilities.

- **Cold start** needs only the requested positive-lead forecast and static assumptions. Record the initial temperature profile and stores, including their uncertainty.
- **Spin-up** uses an explicit sequence of prior forecast intervals. Use endpoints from a common cycle for each interval. Track which forecasts were available at the simulated issue time.
- **Restart** restores a versioned physical state for the requested instant, including pending transfers, material properties, stores and schedule progress. Check model, grid mapping, segment IDs, scenario and state versions. For a new forecast cycle, branch from a declared common prior such as a control trajectory. Member numbers do not imply continuity across cycles.

The downscaler provides corrected incident radiation. The solver accounts for absorption and emission, convection, vapour exchange, phase changes, precipitation and conduction. Account for prescribed heat, spray, drainage, salt and ploughed mass consistently. Bound transfers by material availability. Validate the exposed bridge underside separately from a deep pavement boundary. Compare budget residuals before storage rounding.

### Parallel execution and memory

Partition by location first. Each worker integrates independent columns with a fixed member ordering for reductions. Bound concurrency across native threads, decoding, compression and writers to avoid oversubscription. Budget memory for inputs, mappings, live state, diagnostics, reductions and queued writes. Shrink the spatial batch before loading it. If a minimum batch cannot fit, fail before producing an output. Use per-batch complete member sets for exact quantiles where practical.

Keep scientific model selection independent of the execution backend. A scientific plugin describes physics and state. A backend evaluates those equations on the selected hardware. Initial delivery targets CPUs only. Both candidate implementations must pass the same analytic cases and tests of restart, classification and mass conservation before timing comparisons.

## Serving frontend queries

Write the static road network and sample geometry once as GeoParquet. A run manifest references the network version and provides a way to locate partitions by area, valid time and scenario. Include the identifier mapping, units, encoding precision, quality flags, schema and model versions, coverage, forecast member list and exported member list. The two lists may differ. Export either:

- **Members** for downstream statistics and time-dependent or spatially joint probabilities.
- **Summaries** for smaller transfers and declared marginal distributions.
- **Both** when clients need fast maps plus member-level detail.

If two cold members and two wet members are different members, joint occurrence can be zero. A summary file containing only their counts cannot answer the joint query. Do not reconstruct it by multiplying marginal probabilities. Preserve adequate precision around thresholds or export the relevant member flags.

Prototype partitioned Parquet and chunked Zarr with matching variables, precision and network IDs. Test a static server with browser-visible request traces. Measure file and request counts, bytes, latency and memory for map tiles crossing partition boundaries, successive times and one road’s time series. Include actual client decoding and statistics. A browser requiring full-domain transfers for a small selection fails the access goal. If necessary, evaluate a separate lightweight query service and document why direct access fell short.

## Engineering choices

The following is the starting toolchain. Pin compatible releases in the development environment during bootstrap. Keep the public runtime dependency set smaller than the development, documentation and verification environments.

| Area | Choice and rationale |
|---|---|
| Environment | [uv](https://docs.astral.sh/uv/concepts/projects/layout/), `pyproject.toml`, committed `uv.lock`, dependency groups and a `src` layout. Build clean wheels and test them without the source checkout. |
| Python quality | Ruff for formatting and linting, [ty](https://docs.astral.sh/ty/) for static checks, pytest, Hypothesis and coverage.py. Use focused protocols and typed configuration at external boundaries. |
| Scientific data | NumPy and xarray, GeoPandas, PyArrow, pyproj and Rasterio. Evaluate MeteoSwiss meteodata-lab and ecCodes against the loader contract. Keep prototype-only dependencies out of base installs. |
| Solver prototype | Python with Numba versus Rust. If Rust wins, use Cargo, rustfmt, Clippy, PyO3, [maturin](https://www.maturin.rs/project_layout.html) and native coverage via cargo-llvm-cov. If the Python implementation wins, use Hatchling and verify compiled paths with parity tests. |
| Documentation | Sphinx, MyST Markdown and autodoc for equations, API reference and narrative guides. Keep runnable examples in version control. |
| Automation | GitHub Actions with locked dependencies, pinned action revisions, separate live and offline jobs, Dependabot for update proposals, pip-audit and licence inventory checks. Add cargo-deny for Rust if selected. |
| Release | Test tagged artifacts on both targets. Use [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) and GitHub Releases. Keep publishing permissions isolated from ordinary tests. |

## Design decisions to record

Record decisions in the repository with the alternatives tested, exact inputs, decision criteria, evidence, consequences and a trigger for reconsideration. Phase 1 must decide the solver and storage format independently. Avoid coupling the language decision to a convenient output writer. Later records cover the grid and precipitation treatment, restart compatibility, classifier thresholds, validation splits and the output schema. The [roadmap](ROADMAP.md) defines the acceptance evidence for each phase.
