# StradaCast implementation evidence

The [acceptance ledger](docs/acceptance.md) links requirements to evidence and outstanding work. The [roadmap](ROADMAP.md) assigns the 105 requirements to phases. Green tests apply only to the recorded cases. Status as of 17 December 2026.

| Phase | State | Evidence and remaining checks |
|---|---|---|
| 0 | Partial | [Workloads](benchmarks/WORKLOADS.md), [inventory requirements](docs/inventory.md), [interval and profile audits](docs/decisions/002-forcing.md). VER-01 requires more site, rights and archive checks. DATA-03 is a continuing isolation constraint. |
| 1 | Decisions made | [ARCH-01, ARCH-03, PERF-03](docs/decisions/001-prototypes.md). Both prototype correctness checks passed on Apple Silicon. |
| 2 | Exercised | Strict metadata, caches, composition and error tests. Matching 2 h inventories, local CLI and API. Apple Silicon and emulated Linux x86-64 builds and tests. The [build record](docs/builds.md) documents platforms and advisories. Copyright confirmed. |
| 3 | Pilot | [Road network and browser evidence](docs/pilot.md), selective caches and standalone tests. Confirm eligibility and national terrain coverage. |
| 4 | Experimental | [Equations and tolerances](docs/decisions/003-physics.md), [independent comparison](docs/comparison.md). Analytical conduction and rounding checked. Coupled-model sensitivity remains open. |
| 5 | Pilot | Both ensembles, scenarios, summary and joint probabilities. Tests cover control, masks, restart and failure atomicity. Control and all members at both full horizons passed on a synthetic point. Real-data horizons remain limited to short pilots. |
| 6 | Partial | [Frozen protocol](verification/PROTOCOL.md), [replay checks](verification/README.md), synthetic reporting and known-answer scores. No admissible held-out pairs yet. |
| 7 | Partial | [National network inventory](docs/evidence/network.json). [Regional timings and equality](docs/pilot.md) at two settings. No full national timing. Hardware choice is flexible. |
| 8 | Development builds | [Build checks](docs/builds.md) and [guide](docs/guide/usage.md). Source-only preview. No PyPI or binary release. |
| 9 | Insufficient evidence | [Decision report](docs/assessment.md). No independent skill claims or operational approval. |
