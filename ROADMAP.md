# StradaCast development roadmap

**Version 2.0** · See the [release criteria and changes to this baseline](docs/release-2.md). Earlier checks apply to the versions and workloads named below.


[Requirements](SPECIFICATION.md) · [Architecture](ARCHITECTURE.md) · [Open ICON audit](docs/icon-audit.md)

**Baseline 1 · 17 December 2026.** The requirements interview is complete. The literature review and one-cycle data audit are available. Development, historical inventory, prototype timing, scientific validation and publication remain ahead.

The first public delivery is an experimental open-source package for generating road weather forecasts. A later, independently evaluated release can claim skill for the targets supported by the evidence. A release tag alone carries no scientific endorsement.

## Sequence and dependencies

| Phase | Depends on | Deliverable and decision |
|---|---|---|
| 0 | Interview and existing audit | Inventory and benchmark definitions. Establish which historical comparisons are feasible. |
| 1 | Phase 0 workloads | Equivalent solver prototypes and a browser access trial. Choose the numerical core and dynamic file format independently. |
| 2 | Phase 1 decisions | Package foundation, CI, typed configuration and both ICON loaders. |
| 3 | Phase 2 grid and configuration contracts | Reusable network and geographic mappings. |
| 4 | Phase 2 forcing contract and Phase 3 exposure fixtures | Verified physical model, downscaling and initialization. Synthetic physics work can start before a national network exists. |
| 5 | Phases 2–4 | Complete ensemble pipeline, selective output and a browser-readable trial forecast. |
| 6 | Phase 0 inventory and Phase 5 schema | Verification framework, agreed comparisons and first hindcasts where possible. |
| 7 | Phase 5 and scientific checks from Phase 6 | Reproducible national performance and resource evidence. |
| 8 | Phases 6 and 7 | Experimental GitHub and PyPI release with documentation and public tests. |
| 9 | Phase 6 frozen protocol and Phase 8 candidate | Independent evaluation and a scientific release decision. |

Each **Primary IDs** line assigns a requirement to the phase responsible for its main evidence. Later phases rerun relevant checks. Cross-cutting requirements apply from the first affected change. The assignment does not claim that a requirement has already passed.

## Phase 0 — Establish the evidence base

**Primary IDs** · DATA-03, VER-01

1. Inventory road weather data through the authorized private retrieval workflow. Start by distinguishing catalogue entries from retrievable time series. Check a recent interval and representative earlier winter and summer windows for each provider. Determine usable spans and restrictions before planning any large extraction.
2. Match provider-specific identifiers to physical sites over time. Inventory sensor depth, surface status codes, sampling, gaps, site moves and available treatment context. Keep the private catalogue separate. Produce a shareable summary of usable counts and limitations where permitted.
3. Establish the intersection of observation dates, archived ICON cycles and any historical MeteoSwiss road forecasts. Account for publication delays and identify whether prospective capture is needed. Keep archiving external to the forecasting package.
4. Repeat the existing open-data audit over consecutive intervals for both models, including control and perturbed messages. Check precipitation residuals, field definitions and grid versions. Record candidate inputs and failure cases for standard and advanced modes.
5. Define reproducible workloads for a point, a small road with a short bridge and tunnel, a regional network spanning varied terrain, and the full national run. Specify output variables, data types, benchmark timing boundaries and the browser queries before comparing prototypes.

**Exit evidence.** A dated coverage and access matrix, a list of unresolved scientific gaps, test fixture provenance and benchmark manifests. If historical overlap is inadequate, document a prospective evaluation plan. Engineering work can proceed with synthetic and open cases. Independent claims remain limited by available data.

## Phase 1 — Run two decision experiments

**Primary IDs** · ARCH-01, ARCH-03, PERF-03

**Numerics.** Implement the same representative multilayer heat transfer, water and phase-change update in compiled Python with Numba and in Rust with Python bindings. Include branching through freeze–thaw, cold dry pavement and snow. Compare numerical outputs, budgets and restart continuity first. Measure cold start, steady throughput, peak memory, thread scaling and Python interface overhead on the same batches. Estimate national cost using measured throughput, then retest the actual product in Phase 7.

**Storage.** Write identical full-member and summary results as partitioned Parquet and chunked Zarr, sharing the same GeoParquet geometry. Use the browser trials in [the architecture](ARCHITECTURE.md#serving-frontend-queries). Compare map and time-series access, client memory, bytes transferred, requests, write cost and disk footprint. Validate member identity across partitions. Test a lightweight query backend only if static access cannot meet the defined needs.

**Exit evidence.** Two decision records with runnable tests, raw timings, hardware, correctness and trade-offs. Prefer Rust when it meets the targets and its engineering cost is justified. Neither the preferred language nor the preferred browser delivery model overrides failed correctness tests. If neither candidate fits, profile the bottleneck and revise the prototype before freezing an interface.

## Phase 2 — Build the package foundation and loaders

**Primary IDs** · DATA-01, DATA-04, DATA-05, DATA-06, DATA-07, DATA-08, STORE-01, RUN-01, RUN-02, RUN-03, ARCH-02, CFG-01, CONV-01, CONV-02, QA-01, QA-04, REL-02

- Set up the BSD-3-Clause project for `ofuhrer/stradacast`, the toolchain, test fixtures, lockfiles and CI on both target architectures. Confirm the copyright holder and retain required notices.
- Implement typed TOML composition and validation, UTC, units, logging and error categories. Build a single-run execution plan and the download and validation paths.
- Normalize the same OGD and local GRIB inputs into common arrays. Handle separate control assets, arbitrary message order, duplicate identities, temporal aggregation and checksummed local caching.

**Exit evidence.** Compare the two loaders on matching inputs. Run locally with networking disabled. Demonstrate explicit failure for wrong cycles, missing members, incompatible grids, malformed configuration and required history gaps. No inputs silently change source or cycle.

## Phase 3 — Prepare the road network

**Primary IDs** · DATA-02, GEO-01, GEO-02, GEO-04, GEO-05, GEO-06, OUT-02

- Acquire the open geographic layers. Filter eligible roads, apply combined selections and split at structures before nominal 100 m sampling. Derive orientation, elevation, terrain horizons, local screening and both ICON grid mappings.
- Save versioned static geometry, sampling weights and explicit masks. Record coverage at national boundaries. Rebuild affected mappings and horizons when inputs change.

**Exit evidence.** Verify a Swiss and Liechtenstein subset, a cross-border road, a standalone point, divided carriageways, a bridge shorter than the sample interval and a masked tunnel. Check length conservation, stable IDs and cache reuse. Demonstrate the effect of changing an obstacle tile and an ICON grid separately.

## Phase 4 — Verify the physics

**Primary IDs** · GEO-03, SCI-01, SCI-02, SCI-03, SCI-04, SCI-05, SCI-06, FUNC-02, INIT-01, INIT-02, INIT-03, ROAD-01, ROAD-02, ROAD-03, MET-01, MET-02, MET-03, MET-04, DIAG-01, NUM-01, NUM-02, VER-07

- Implement the selected solver, material profiles, deck boundary, radiation and turbulence, snow, water, salt, traffic and prescribed maintenance. Implement both downscaling modes, with a documented treatment of unresolved precipitation.
- Define physical constants, tolerances, parameter sources, threshold conventions and test cases before evaluating the model. Test all three initialization strategies and replay a restart across a maintenance action.
- Compare dry, wet, icy and snowy trajectories with a simplified model and the independent uncoupled RoadSurf comparator. Document differences in layer depth, surface definitions, stores and assumptions.

**Exit evidence.** Automated conservation, convergence, analytical, cross-platform and restart tests, plus a comparison report. Inspect near-freezing classification changes under float32 storage. A cold start runs with one complete forecast cycle and no observation access.

## Phase 5 — Deliver the end-to-end workflow

**Primary IDs** · PROD-02, PROD-03, PROD-04, PROD-05, PROD-06, FUNC-01, STATE-01, STATE-02, HAZ-01, HAZ-02, HAZ-03, PROB-01, PROB-02, PROB-03, PROB-04, PROB-05, PROB-06, PROB-07, PROB-08, PROB-09, PROB-10, TIME-01, TIME-02, TIME-03, OUT-01, OUT-03, OUT-04, RUN-04, API-01, API-02, CLI-01, PROV-01

- Connect orchestration, plugins, high-level Python, component calls and all six CLI commands. Keep CH1 and CH2 independent. Implement control, full ensemble, member selection for export, statistics and summaries. Publish schemas and resolved provenance.
- Exercise all four output cadences. Confirm that the physical solution and forcing totals remain consistent. Define categorical ties, quantile and standard deviation conventions, and handling of unknowns.
- Validate browser access with an independent reader. Inject a failed write after several partitions. Readers must see either the previous complete forecast or the newly committed one.

**Exit evidence.** Run both products in control and ensemble modes. Run the Python API and CLI on the same fixture. Compare the control-only forecast with the control trajectory of the full ensemble. Reproduce a joint probability from members in a client. Verify that a missing required message prevents publication even when that member would not have been exported. Confirm public operation without private network access.

## Phase 6 — Build verification and lock the evaluation protocol

**Primary IDs** · FUNC-03, VER-02, VER-03, VER-04, VER-05, VER-06, VER-08

Use private adapters to produce authorized observation tables for the separate verification framework. Exercise the public workflow on freely distributable fixtures. Freeze definitions of valid time, treatment groups, sample matching and exclusions, event thresholds, blocks for uncertainty estimates and the list of primary scores before evaluating held-out data.

**Exit evidence.** Known-answer metric tests, a repeatable hindcast workflow, an initial report with inclusion counts and a recorded plan for reserved sites and seasons. Keep exploratory samples separate from the final test. Record absences such as missing treatment logs or former operational forecasts.

## Phase 7 — Demonstrate production performance

**Primary IDs** · SCALE-01, PERF-01, PERF-02, PERF-04, PERF-05, PERF-06

Run [the national acceptance benchmark](SPECIFICATION.md#national-acceptance-benchmark) with the unabridged member output manifest, both full horizons and four scenarios. Include serialization in the timer. Require at most 10 minutes for CH1 and 30 minutes for CH2 on the agreed 32-core Linux server. Verify bounded memory and a regional run on a 16 GB Apple Silicon Mac.

**Exit evidence.** Report timings, worker limits, memory, disk usage, output checksums and browser results. Compare thread counts and partition layouts within scientific tolerances. Record failed targets openly and repeat after profiling. Summary-only timings cannot establish national acceptance.

## Phase 8 — Release the experimental package

**Primary IDs** · PROD-01, QA-02, QA-03, DOC-01, DOC-02, REL-03, REL-04, REL-05

Build a 0.x release candidate, run public CI, check the scientific and overall coverage floors and test installed wheels independently of the source tree. Complete the guides, reproducible examples, scientific report, compatibility matrix and changelog. Verify the public artifacts contain only permitted material.

**Exit evidence.** Archive the source, distribution checksums, resolved benchmark settings, compatibility information and declared limitations. Test installation on both target platforms. Publish the authorized tag through GitHub and PyPI. Identify the experimental status visibly. Reserve scientific validation claims for Phase 9.

## Phase 9 — Assess independent forecast skill

**Primary IDs** · REL-01

Use the frozen Phase 6 protocol and an identified release candidate. Compare paired targets, including the former service when compatible evidence exists. Assess the impact of geometry, downscaling, initialization and ensemble propagation. Report event counts and uncertainty by supported scope. Link outcomes to a model and parameter version.

**Exit evidence.** A decision report distinguishing demonstrated improvements, regressions and insufficient evidence. Retain experimental status where evidence falls short. Define absolute skill thresholds only after enough representative evidence exists and evaluate them on a further independent sample.
