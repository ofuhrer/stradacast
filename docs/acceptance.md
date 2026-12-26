# Acceptance evidence for the experimental source

**Version 2.0** · See the [release criteria and changes to this baseline](release-2.md). Earlier checks apply to the versions and workloads named below.


Read this alongside the [specification](../SPECIFICATION.md) and [roadmap](../ROADMAP.md). Checked means exercised in the cited scope. Partial means some required evidence or capability remains outstanding. Pending means the target has no measurement. Deferred means a release or owner decision limits the scope. Neither a green build nor this ledger establishes operational skill. Run `python tools/check_acceptance.py` to check IDs, phase assignments and local evidence links.

| Phase | Requirements | Status | Evidence and limits |
|---|---|---|---|
| 0 | DATA-03 | Checked | [Cold start, restart and spin-up](../tests/test_workflow.py) use only forecasts and static data. [Weather inventory](../tests/test_inputs.py) excludes lead-zero weather. [Observation option](../tests/test_observations.py) checks isolation, as-of inputs and unassisted fallback. |
| 0 | VER-01 | Partial | [SwissMetNet diagnostic](atmosphere.md) covers atmospheric inputs. [Additional sources and collection plan](validation-sources.md) identify options for pavement and treatment records. The road [inventory](inventory.md) lacks approved sensor associations, confirmed rights and complete historical overlap. |
| 1 | ARCH-01, PERF-03 | Checked | [Matched solver and browser trials](decisions/001-prototypes.md) informed the Rust and Zarr choices. |
| 1 | ARCH-03 | Checked | [Independent CPU batches](../src/stradacast/physics.py) isolate the native implementation. No accelerator required. |
| 2 | DATA-01 | Checked | [Short operational-input replays](pilot.md) for both systems. |
| 2 | DATA-04, DATA-05, DATA-06, DATA-07 | Checked | [Loader equivalence](../tests/test_loader_equivalence.py) uses simulated discovery and real GRIB decoding. [Live audit](decisions/002-forcing.md) covers a short cycle. |
| 2 | DATA-08, STORE-01 | Checked | [Missing fields, duplicates, incompatible grids and spill](../tests/test_inputs.py) and [failed-run isolation](../tests/test_workflow.py). |
| 2 | RUN-01, RUN-02, CFG-01 | Checked | [Explicit invocations](../tests/test_loader_equivalence.py) and [config validation](../tests/test_inputs.py). |
| 2 | RUN-03 | Checked | [CLI failures and preflight](../tests/test_workflow.py) cover invalid settings, missing fields, checkpoint incompatibility, secret redaction and disk exhaustion. Forecast array compression remains unknown before execution. |
| 2 | ARCH-02 | Checked | [Platform builds](builds.md) and [CI](../.github/workflows/test.yml). |
| 2 | CONV-01, CONV-02 | Checked | [Coordinates, UTC, units and field names](guide/data.md) with [array checks](../tests/test_metadata.py). |
| 2 | QA-01 | Checked | [Annotations and isolated execution](../tests/test_examples.py), [numerical checks](../tests/test_physics.py), [documented constants](guide/materials.md) and [CI](../.github/workflows/test.yml). |
| 2 | QA-04 | Checked | [Build checks](builds.md), [dependency proposals](../.github/dependabot.yml) and [advisory audit](evidence/advisories.json). [Locked dependency review](evidence/dependencies.json) covers the source preview only. Reassess any binary bundle separately. |
| 2 | REL-02 | Checked | Public repository and [BSD-3-Clause](../LICENSE). |
| 3 | DATA-02, GEO-01, GEO-05, OUT-02 | Checked | [Two-country pilot](pilot.md) and [point and cache tests](../tests/test_geography.py) cover preparation and reuse. |
| 3 | GEO-02 | Checked | [Short bridge and length conservation](../tests/test_geography.py). |
| 3 | GEO-04 | Checked | [Structure and portal tests](../tests/test_geography.py) and [masked probabilities](../tests/test_products.py). [Regional audit](evidence/crossings.json) covers 62 grade-separated crossings including 28 distinct deck and lower-road exposures. |
| 3 | GEO-06 | Checked | [High roads in GR and ID subset](evidence/selection.json), [two national surface preparations](evidence/terrain-metrics.json) and [Mac readback](evidence/portable-terrain.json). |
| 4 | GEO-03, SCI-04 | Checked | [Mapped inversions](evidence/profiles.json) and [synthetic profile checks](../tests/test_metadata.py). Sensitivity only. |
| 4 | SCI-01 | Checked | [Model interface](../src/stradacast/physics.py) and [uncoupled comparison](comparison.md). |
| 4 | SCI-02, SCI-03 | Checked | [Named profile assumptions](guide/materials.md), [36-hour budgets](evidence/thermal-cycle.json) and [controlled tests](../tests/test_physics.py) cover sparse overrides, storage, phase change and deck exchange. |
| 4 | SCI-06 | Checked | [Equations and tolerances](decisions/003-physics.md), [replaceable process laws and tests](../native/processes.rs), [build example](guide/materials.md) and [restart checks](../tests/test_workflow.py). Individual laws are selected at compile time. |
| 4 | SCI-05, FUNC-02 | Checked | [Four scenarios](evidence/horizons.jsonl) and [timed actions](../tests/test_physics.py). |
| 4 | INIT-01, INIT-02, INIT-03 | Checked | [History and restart equivalence](../tests/test_workflow.py) and [cold start sensitivity](evidence/first-hour.json). |
| 4 | ROAD-01, ROAD-02, ROAD-03 | Checked | [Stores and transitions](../tests/test_physics.py) and [per-sample depths](../tests/test_metadata.py). |
| 4 | MET-01, MET-02, MET-03, MET-04, DIAG-01 | Checked | [Weather and diagnostic contract](guide/data.md), [radiation closure and masks](decisions/002-forcing.md), [cadence tests](../tests/test_metadata.py). |
| 4 | NUM-01, NUM-02, VER-07 | Checked | [Cross-platform cases](../tests/test_reference.py), [rounding](../tests/test_products.py), [analytic convergence](decisions/003-physics.md). |
| 5 | PROD-02, PROD-03, PROD-04, PROD-06 | Checked | [Read-only consumer](../benchmarks/prototype/production.py) and [member data](guide/data.md) leave decisions to applications. |
| 5 | PROD-05, HAZ-02 | Checked | [Synthetic summer fractions](../tests/test_metadata.py) and [winter transitions](../tests/test_physics.py). |
| 5 | STATE-01, STATE-02, HAZ-01, HAZ-03 | Checked | [Classes and flags](guide/data.md) and [overlap tests](../tests/test_products.py). No inferred grip or fog. |
| 5 | FUNC-01, API-01, CLI-01, PROB-10 | Checked | [Component, API and CLI equivalence](../tests/test_loader_equivalence.py) on both products. |
| 5 | API-02, OUT-03 | Checked | [Lazy reads and partitioned writes](../src/stradacast/storage.py), [resource tests](../tests/test_resources.py). |
| 5 | OUT-01 | Checked | [Browser measurements](evidence/browser-pilot.json) on a small network. |
| 5 | PROB-01, PROB-02, PROB-03, PROB-04, PROB-05 | Checked | [Member-wise statistics](../tests/test_products.py), [coverage and mask checks](../tests/test_metadata.py), [control comparison](evidence/horizons.jsonl). |
| 5 | PROB-06 | Checked | [Policy substitution test](../tests/test_products.py) covers state, condition, continuous and joint reductions. Only the equal-weight policy is used in forecasts. |
| 5 | PROB-07, PROB-08, PROB-09 | Checked | [Raw statistics](guide/data.md), [joint events](../tests/test_products.py) and [physical units](../tests/test_metadata.py). |
| 5 | TIME-01, TIME-02 | Checked | [Independent full synthetic horizons](evidence/horizons.jsonl) and [timestamp checks](../tests/test_metadata.py). [Regional replays](pilot.md) passed all 33 and 120 hourly endpoints with real independent CH1 and CH2 cycles and separate control runs. |
| 5 | TIME-03 | Checked | [Mass and flux checks](../tests/test_metadata.py) for 10, 15, 30 and 60 minutes. |
| 5 | OUT-04, PROV-01 | Checked | [Run metadata](../src/stradacast/execution.py) and [consumer checks](../tests/test_metadata.py) include explicit unknown issue time. |
| 5 | RUN-04 | Checked | [Failure and retry tests](../tests/test_workflow.py). |
| 6 | FUNC-03, VER-02, VER-03 | Partial | [Reviewed-register replay](../verification/replay.py), [installation changes and holdout tests](../tests/test_installations.py), [layer, film, frost and snow depth checks](../tests/test_secondary.py) and [protocol](../verification/PROTOCOL.md). [Station comparison](atmosphere.md) covers atmospheric forcing. No admissible independent road matches. |
| 6 | VER-04 | Partial | [Native and adjusted ensembles and control](../tests/test_examples.py), [paired sensitivities](sensitivity.md), [slab and RoadSurf](comparison.md). [Persistence](../verification/cohort.py) handles late reports. The [matched ICON replay](../verification/roadsurf/paired.py) measures model differences. No independent road skill results. |
| 6 | VER-05 | Pending | [Season and holdout plan](../verification/PROTOCOL.md) awaits verified overlap. [Site and season checks](../tests/test_coverage.py) and [resampling trial](evidence/season-trial.json) use synthetic data only. |
| 6 | VER-06 | Checked | [Known-answer tests](../tests/test_verification.py) cover continuous, categorical, probabilistic and timing scores, including ties, empty bins and censored edges. [Definitions and support](../verification/README.md) apply before independent testing. |
| 6 | VER-08 | Partial | [Exploratory reports](../verification/README.md) include [seasonal coverage](../verification/coverage.py) and missing sites within the selected forecast cohort. [Hazards and episode timing](../verification/hazards.py) include gap handling. Independent case studies remain outstanding. |
| 7 | SCALE-01, PERF-06 | Checked | [National timings](national.md), [staging and ensemble statistics](evidence/acquisition-reductions.json), [terrain](evidence/terrain-metrics.json) and [subset scaling](pilot.md). Both models ran on the full road network. Runtime targets are scored separately. |
| 7 | PERF-01 | Checked | One [national CH1 forecast](evidence/parallel-national.json) met the 10-minute target on 128 physical cores with a warmed filesystem cache. It took 9 min 19 s through publication, including full GRIB validation and decoding. The separate validation pass took 2 min 25 s. Without deliberate warm-up the first invocation took 11 min 19 s. Repeatability on a cold filesystem remains unverified. |
| 7 | PERF-02 | Checked | One [national CH2 run](evidence/overlap-national.json) met 30 minutes through publication with 128 physical cores, 256 hardware threads and overlapping writes. The forecast took 29 min 50 s including validation and decoding. An earlier standalone validation pass added 5 min 10 s. The [earlier build](evidence/parallel-national.json) took 45 min 55 s without warm-up. No cold-cache or repeatability claim. |
| 7 | PERF-04, PERF-05 | Checked | [Thread results](pilot.md), [batch planning](../tests/test_resources.py), [ordered publication timings](evidence/ordered-writer.json) and [failure recovery](../tests/test_workflow.py) on sampled workloads. No hard process memory guarantee. |
| 8 | PROD-01, QA-02, QA-03 | Checked | [Source builds](builds.md), [CI](../.github/workflows/test.yml) and [combined coverage](evidence/coverage.json). |
| 8 | DOC-01 | Checked | [User guide](guide/usage.md), [dictionary](guide/data.md) and [developer notes](guide/development.md). [Material assumptions](guide/materials.md) documented. [Component guide](guide/components.md) exercised in [offline tests](../tests/test_examples.py). |
| 8 | DOC-02 | Checked | [Runnable examples and full plan validation](../tests/test_examples.py). National execution remains separate. |
| 8 | REL-03 | Checked | [Candidate compatibility matrix](guide/development.md), [changes](../CHANGELOG.md), [archived settings and benchmark results](builds.md) and [invalid version tests](../tests/test_compatibility.py). |
| 8 | REL-04 | Checked | [Early development policy](guide/development.md), [release migration](guide/release.md), [restart trial](evidence/rc1/compatibility.json) and [compatibility checks](../tests/test_compatibility.py). |
| 8 | REL-05 | Deferred | [Local distribution checks](builds.md). Publication restricted to public source by the owner. |
| 9 | REL-01 | Partial | [Assessment](assessment.md) records insufficient evidence for skill or operational use. |
