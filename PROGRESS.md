# StradaCast implementation evidence

See the [2.0 release record](docs/release-2.md) for the Balanced default, continuous state, product profiles, verification and national trials.

## Historical baseline

The [acceptance ledger](docs/acceptance.md) links requirements to evidence and outstanding work. The [roadmap](ROADMAP.md) assigns the 105 requirements to phases. Green tests apply only to the recorded cases. As of 19 December 2026, 96 requirements were checked, seven were partial, one was pending and one was deferred.

| Phase | State | Evidence and remaining checks |
|---|---|---|
| 0 | Partial | [Workloads](benchmarks/WORKLOADS.md), [inventory requirements](docs/inventory.md), [interval and profile audits](docs/decisions/002-forcing.md). VER-01 requires more site, rights and archive checks. DATA-03 is a continuing isolation constraint. |
| 1 | Decisions made | [ARCH-01, ARCH-03, PERF-03](docs/decisions/001-prototypes.md). Both prototype correctness checks passed on Apple Silicon. |
| 2 | Source checks | [Locked dependencies, tests and installation](docs/builds.md) on macOS and Linux. Distribution covers public source only. |
| 3 | National preparation complete | [Terrain coverage](docs/national.md#coverage-of-terrain-and-local-obstructions) and [network storage](docs/storage.md) for 1,877,618 road samples across Switzerland and Liechtenstein. |
| 4 | Experimental | [Equations and tolerances](docs/decisions/003-physics.md), [thermal sensitivity](docs/evidence/thermal-cycle.json) and [independent model comparison](docs/comparison.md). Road observations are still needed to assess skill. |
| 5 | Full ensembles exercised | [CH1 and CH2](docs/national.md) completed their full horizons with all native members and four scenarios. Separate checks cover control, summaries, joint events, masks and restarts. |
| 6 | Partial | [Frozen protocol](verification/PROTOCOL.md), [replay checks](verification/README.md), synthetic reporting and known-answer scores. The [SwissMetNet comparison](docs/atmosphere.md) covers one cycle of atmospheric inputs. No admissible held-out road pairs yet. |
| 7 | Both targets met once after warm-up | Full hourly member output reached publication in [9 min 19 s for CH1](docs/national.md#national-runs-on-128-cores) and [29 min 50 s for CH2](docs/national.md#national-ch2-with-overlapping-writes). With standalone validation the totals were 11 min 44 s and 35 min. The two trials used different builds. Cold-cache performance remains unverified. |
| 8 | [1.0.0 software contract](docs/guide/release.md) | [Build checks](docs/builds.md) and [guide](docs/guide/usage.md). [Two-way compatibility](docs/builds.md#compatibility-with-the-source-preview) and [real-input tests](docs/builds.md#real-input-regression-check) passed. Source only. No PyPI or binary release. |
| 9 | Insufficient evidence | [Decision report](docs/assessment.md). No independent skill claims or operational approval. |
