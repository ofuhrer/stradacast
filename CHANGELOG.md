# Changelog

## 2.3.0 · Per-road spacing and rotating CH2 forecasts

- Select roads and spacing with a SHA-256 pinned Parquet plan. A new plan changes row order and requires a fresh network and analysis history.
- Optionally run four complementary physical draws per CH2 member. Forecast provenance schema 2 records the 84 paths. Use the matching viewer to regenerate exports. For individual member output or distribution scoring, rerun with full sampling. The default Cartesian layout retains provenance schema 1.

## 2.2.0 · Balanced v2 and optional temperature calibration

- Apply a frozen [temperature calibration](docs/guide/calibration.md) to a verified full unassisted forecast with `TemperatureCalibration.apply`. Fit schema 1 binds the system, initialization, input kind, build and training cutoff. Raw forecasts and stored formats stay unchanged. The release includes no fitted parameters or independent skill claim.

- Add [optional road temperatures](docs/guide/observations.md) for Balanced v2 analysis forecasts. Local packets and the optional result group use schema 1. Measured updates create terminal forks. Nearby estimates leave physical forecasts intact. Forecast schema 2 and the observation-free default remain unchanged.

- Add the installed offline demo, labelled hourly forcing, offline planning, driver selection and named sample/time reads. See [the walkthrough](docs/guide/installed.md).
- Identify builds by a digest of installed Python and native code. Add optional provenance schema 1 to native forecast schema 2. Existing schema 2 outputs stay readable. Sample ordering and the checkpoint contract remain strict. Labelled input has its own grid identity and requires a matching restart.

- Default to `balanced-v2` for CLI and Python forecasts. Vary bridge wearing course, effective depth and water retention across the existing 16 draws. Keep the native solver, draw labels, static inputs and array layout. Resolve retained and free water with each draw's own capacity.
- Use `BalancedV2` for new analyses and regenerate v2 checkpoints from weather. Explicit `ensemble = "balanced"` and `Balanced` retain v1. Forecast restarts require the original design and snow clock. Existing results remain readable.

- Add [experimental partial shade](docs/guide/components.md#partial-shade-in-balanced) for small Balanced batches with five horizon profiles per road interval. This separate experiment uses v1 materials and its own checkpoint identity.

- Enable [adaptive snow integration](docs/snow-clock.md) for Balanced forecasts and ensemble spin-up. Deterministic analyses and single mode retain the five-second snow limit. Reuse fixed analyses of the matching ensemble version. Set `execution.adaptive_snow = false` to reproduce fixed forecasts or resume their checkpoints. Regenerate experimental `adaptive-snow-1` histories and forecasts before switching to `adaptive-snow-2`.

- Document the [standalone core and integrations](docs/guide/system.md). During early development, interface changes can ship without a deprecation period. Pin a release for a fixed interface.
- Build documentation with Python 3.13, Sphinx 9.2 and Docutils 0.23.1 in a separate environment. Core installation and tests still support Python 3.12.

- Reuse weather perturbations and native workers across Balanced draws. Large batches can prepare one draw ahead within the configured thread budget.
- Specialize untreated minute steps and copy selected outputs after checking the full diagnostic budget. The physics, restart format and product schema are unchanged.
- Add [paired timing and restart checks](docs/acceleration.md) and preserve absolute row offsets in Balanced block trials.

## 2.0.0 · Balanced by default

- Balanced v1 is the default in Forecast and the CLI. The representative road product crosses all 16 physical draws with each requested weather member. The road profile includes pavement temperature.
- Remove the column-2 implementation and selector. Rebuild the extension and start a fresh checkpoint lineage. Existing schema 1 arrays remain readable.
- Schema 2 road members have a physical axis in Balanced mode. Road statistics and events use all physical and weather paths before member selection. Counts are unsigned 16-bit integers. Weather groups retain their native member axis.
- Set `execution.ensemble = "single"` to run one column-3 configuration, use a custom model or specify scenarios and treatments. Cold starts default to the damped profile. Maintenance is experimental. Fresh snowfall exchanges heat with warm pavement before the brine equilibrium calculation.
- Advance a deterministic, [continuous analysis history](docs/guide/history.md) outside the forecast schedule. Use AnalysisState to publish verified checkpoints and fork either forecast system from the same valid time.
- Use the [product profiles](docs/guide/data.md) to publish compact map summaries, probabilities, members, research variables or diagnostic budgets. Validate storage estimates before launching a large forecast. Load selected variables and intervals with Result.window.
- Reuse downscaled forcing and allocate only requested output buffers. See [Balanced trials](docs/national.md#balanced-20-measurements) for timing, storage and limitations.
- Normalize labelled weather axes in the driver. Extend offline replay and verification to both ensemble axes, paired comparisons, reliability and quantile scores.
- See [migration](docs/guide/release.md) and [model details](docs/guide/science.md). Source only. Forecasts remain experimental.


## 1.1.0 · Scientific consolidation

- Select column-3 for untreated roads. Keep the 1.0 engine and restart contract by default.
- Use Forecast.forcing_blocks with RoadDriver or Balanced. Advance a deterministic road history and branch it into weather ensembles. Balanced v1 provides separate physical and meteorological axes.
- Compute per-case scores, tie-aware ranks, paired cluster intervals and factorial variance diagnostics in stradacast.evaluation.
- See the [replay evidence and restrictions](docs/guide/science.md). This release establishes numerical equivalence on a development panel. Independent skill and national throughput for the new options remain unverified.

## 1.0.0 · 21 December 2026

First stable [software interface](docs/guide/release.md). Forecasts remain experimental. This GitHub release distributes source only. No new physical model, calibration or scientific validation claim.

- Pin a published run with Result.latest and check the full local payload with Result.verify or stradacast inspect --verify. Existing reads remain lazy. Verification now uses the same file checks across the CLI, public client and offline replay.
- Export Result, StorageError and __version__ alongside Forecast. Check the Python and native versions at import and print the installed version with stradacast --version.
- For users of public revision 2c19a34, rebuild both components together. Point and unrestricted network workflows retain their contracts. Rebuild area selections and projected weather caches before reusing them. Checkpoint reuse requires the matching network.
- Correct clipped samples near the seam of a closed road. Area selection version -clip-2 prevents reuse of earlier clipped networks. Reject invalid static GRIB messages, sub-minute reference times and non-integer output member IDs. Identical grid constants from separate cycle files are allowed. Projected caches use version 2.
- Record the configured weather origin and actual network attribution. The synthetic tutorial declares its input explicitly. For older 0.1.0rc1 snapshots, check the exposure migration below.

- Add an opt-in damped cold profile and a small-batch Python experiment for local shading along road intervals. The default profile, stored weather members and existing ground-profile restart contracts are unchanged.
- Align terrain and surface raster windows to the LV95 pixel grid. Previously, adding a nearby road sample could change which pixel a shadow ray read. Rebuild prepared networks in a fresh directory. The new exposure algorithm invalidates earlier ray caches and changes network identities. Keep existing forecasts and checkpoints with their original network and software revision.

## 0.1.0rc1 · experimental source candidate

This source candidate retains the [experimental assessment](docs/assessment.md). No binary or registry release has been published. The [compatibility matrix](docs/guide/development.md#compatibility) lists the supported configuration, data and model versions.

### Changes since the last source preview (65c7c57)

- No change to scientific equations, output contents or stored formats. Rebuild the Python package and native extension together.
- Specify schema versions as integers in every configuration file, including inherited files. Replace `true` or `1.0` with `1` only for a plan written for version 1. Invalid or incomplete manifests now produce specific errors.
- The reader still opens version 1 forecasts with earlier parameter sets. To resume a run, use a checkpoint produced with matching parameter and forcing versions. Rerun earlier cycles from their original inputs when necessary. Never edit a stored manifest to force compatibility.

### Changes across earlier development snapshots

- Add optional `execution.overlap_writes` for ordered background writes with separate compute and compression budgets. Retain the preceding cumulative GRIB values within each native cell selection to avoid decoding them twice.

- Reuse maintenance trajectories when the stored snow mass is exactly zero at every additional plough pass and all other inputs match. Rebuild the Rust extension with the Python package. Forecast and restart formats are unchanged.

- Compute large road batches in parallel sections on multicore servers. Set `execution.spatial_workers = 1` for a single section. The ordered writer preserves the output chunk layout and restart order. Empty ensemble reductions now leave Python warning filters unchanged.

- Skip empty-store calculations and check a proposed brine equilibrium interval before completing the original bisection. The physical model, time step and restart format are unchanged.

- Add forecast and observation coverage by site and season to offline verification. Distinguish missing observations from rejected matches. Group paired losses by lineage and week before resampling.
- Clear timestamps in plain gzip headers so repeated writes of the same coordinates and partial chunks can reproduce their checksums. Existing archives remain readable.
- Reuse identical built-in scenario calculations within a spatial block and cycle. Preserve all scenario outputs, joint events and restart positions. [Regional comparisons](docs/pilot.md#sharing-identical-scenarios) cover runs with and without maintenance.
- Mask unsupported samples in the native model’s own output buffer. [Regional checks](docs/pilot.md#masking-native-road-samples) found lower memory use with identical stored arrays and restart files. Public classification calls and custom model outputs keep their original inputs.
- Compress and hash independent Zarr chunks in parallel within a spatial batch. Keep the existing byte order, data types and codec options. Sensor installation changes are now tracked in the separate verification workflow.
- Reuse packed weather across scenarios and store each variable’s time series contiguously in the native batch. Rebuild the extension with the Python code. The private native function changed to `advance_fields`. The Python model interface, checkpoint format and exported array dimensions are unchanged. See the [full-horizon block trials](docs/national.md#full-horizon-block-trials).
- Added lossless Zstandard compression for forecast arrays with `output.compression = "zstd"`. Gzip remains the default. The [writer and browser comparisons](docs/national.md#compression-comparison) include read-back checks.
- Added reproducible national benchmark plans, including [the 128-core settings](docs/national.md#national-runs-on-128-cores) with `--parallel-128` and [overlapping writes](docs/national.md#national-ch2-with-overlapping-writes) with `--overlap-256`, and a browser trial that checks a geographic subset against the national member arrays.
- Skip unused road products while preserving inputs to joint events. Report time spent on road products, weather products and quality data separately.
- Hash aligned compressed Zarr chunks during writes and retain a final file pass for unaligned writes. Existing forecast and restart formats are unchanged.

- Write restart data in sequential sample blocks and record integrity-check time separately. The existing NPY layout and solver version are unchanged. The native extension now shares static material and shade arrays across members. Rebuild it with the matching Python source.
- Added `weather.cache = "cells"` for offline reuse of an exact OGD road-cell selection. Use `tools/storage_breakdown.py` for measured field and restart sizes.
- The column-2 solver preserves exactly 0 °C during partial fresh-water freezing and melting. This prevents floating-point residue from flipping strict temperature thresholds. Forecasts remain readable. Regenerate column-1 checkpoints before restarting with column-2.
- Changed the default export to seven road fields and the default OGD forecast to temporary spatial extraction. To reproduce the previous defaults set `profile = "full"` under `[output]` and `cache = true` under `[weather]`. Explicit variable lists still take precedence. The export settings are independent of the solver version.
- Added `output.checkpoint = false` for snapshots and `benchmark --compute-only` for field checksums without forecast writes. The original national and regional benchmarks explicitly select full output.

- Added local directory and MeteoSwiss OGD inputs, static road preparation, four scenario simulations, member and probability products, CLI and Python interfaces.
- Introduced version 1 persistence contracts and the experimental column-1 solver. No previous released data formats exist.
- Added snowfall-limit mask diagnostics, explicit shortwave split corrections and local spill storage for large forcing arrays.
- Forcing version 2 uses only positive forecast leads. Regenerate old checkpoints and rerun prepare to capture neighbouring tunnel portals when filtering by road ID or category.
- Added per-variable coverage, diagnostic native temperatures, layer depths and event metadata. Invalid output requests fail before retrieval.
- Parameter version 2 fixes sparse overrides of heavy asphalt, concrete and bridge decks. Compare archived resolved profiles before rerunning. If the material differs, regenerate affected checkpoints. To reproduce version 1 parameters, specify the complete material recorded in that manifest.
- A single ensemble policy now covers continuous statistics, conditions, states and joint events. Invalid member coordinates are rejected before selection.
- Added offline cohort selection, paired model comparisons, issue-time persistence and wetness, ice and snow event verification. Select a cohort before passing private tables to the report CLI.
- Preflight checks minimum checkpoint and temporary storage and validates material stability. CLI errors include affected inputs and a remedy. A tested Python guide covers both orchestration and individual components.
- Separated surface process laws from the native integrator. Research builds can replace individual laws and identify their engine in the restart contract. Default equations and engine identity are unchanged.
- National throughput and independent skill remain unverified. No operational release.
