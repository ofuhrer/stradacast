# StradaCast implementation evidence

The [acceptance ledger](docs/acceptance.md) links requirements to evidence and outstanding work. The [roadmap](ROADMAP.md) assigns the 105 requirements to phases. Green tests apply only to the recorded cases. Status as of 17 December 2026.

| Phase | State | Evidence and remaining checks |
|---|---|---|
| 0 | Partial | [Workloads](benchmarks/WORKLOADS.md), [inventory requirements](docs/inventory.md), [interval and profile audits](docs/decisions/002-forcing.md). VER-01 requires more site, rights and archive checks. DATA-03 is a continuing isolation constraint. |
| 1 | Decisions made | [ARCH-01, ARCH-03, PERF-03](docs/decisions/001-prototypes.md). Both prototype correctness checks passed on Apple Silicon. |
| 2 | Source checks | [Locked dependencies, tests and installation](docs/builds.md) on macOS and Linux. The preview includes source only. |
| 3 | National preparation complete | [Terrain coverage](docs/national.md#coverage-of-terrain-and-local-obstructions) and [network storage](docs/storage.md) for 1,877,618 road samples across Switzerland and Liechtenstein. |
| 4 | Experimental | [Equations and tolerances](docs/decisions/003-physics.md), [thermal sensitivity](docs/evidence/thermal-cycle.json) and [independent model comparison](docs/comparison.md). Road observations are still needed to assess skill. |
| 5 | Full ensembles exercised | [CH1 and CH2](docs/national.md) completed their full horizons with all native members and four scenarios. Separate checks cover control, summaries, joint events, masks and restarts. |
| 6 | Partial | [Frozen protocol](verification/PROTOCOL.md), [replay checks](verification/README.md), synthetic reporting and known-answer scores. No admissible held-out pairs yet. |
| 7 | Runtime targets missed | [National repeats](docs/national.md#national-results-at-a-glance) took 55 min 8 s for CH1 and 4 h 59 min 33 s for CH2 on 64 physical cores. The [compression comparison](docs/national.md#compression-comparison) measures selected blocks only. |
| 8 | Development builds | [Build checks](docs/builds.md) and [guide](docs/guide/usage.md). Source-only preview. No PyPI or binary release. |
| 9 | Insufficient evidence | [Decision report](docs/assessment.md). No independent skill claims or operational approval. |
