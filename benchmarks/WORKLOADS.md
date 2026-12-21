# Acceptance and prototype workloads

For 2.0 use the [Balanced workload and measurements](../docs/national.md#balanced-20-measurements). The original four-scenario trial below is historical. Its seed files and checkpoints are incompatible with 2.0.

Specification baseline 1. Freeze the fixture definitions before comparing candidates. The prototype uses synthetic arrays openly reproducible without measurements. Its throughput is a lower-complexity sizing input only.

| Case | Inputs | Checks |
|---|---|---|
| P | One exposed horizontal point, one control, one full day | Cold start, conserved budgets, exact cycle, restart |
| S | 1 km synthetic centreline, 30 m bridge from 300 to 330 m, tunnel from 700 to 850 m | Sample boundaries, length and coverage, under-deck exchange |
| R | Pilot in the Rhine valley, LV95 rectangle E 2752000–2763000, N 1218000–1230000, both sides of the border | Swiss and Liechtenstein coverage, shadows, missing border terrain, regional run on 16 GB Mac |
| N | Versioned eligible paved network across the two countries, 100 m nominal plus structures | Record available hardware (original sizing example 32 physical cores, 128 GB RAM, local NVMe Linux), restart, full native ensemble, all scenarios, hourly output, standard mode, no diagnostics or summaries |
| T | 8192 independent four-layer columns, 720 steps of 60 s, mixed dry, wet, frozen and snow starts | Cold dispatch and repeated throughput at 1, 4 and 8 threads, restart at step 317, energy and water residuals |
| B | Synthetic 64 × 64 map samples, 48 hourly times, 21 native member IDs, one scenario, float32 | Geometry and dynamic join, viewport across partition boundaries, adjacent time, full point trajectory, summary and member products |

For N, time from CLI invocation through local committed data and metadata. Exclude initial downloads and geographic preparation. Save input hashes, site counts, machine identifiers, versions, CPU and memory limits, thread counts, peak RSS, physical bytes and cold/warm timing separately. Include all ROAD and MET fields supported by the chosen scenario and model, plus states, flags and quality, preserving all native members. No artificial replication of fields independent of scenario. Report 33 h CH1 and 120 h CH2 separately, 10 and 30 minute limits respectively. Pin input cycles, variable manifest and treatment schedule before attempting N. Never use synthetic throughput as acceptance evidence.

For T, the shared simplified energy model uses four heat capacities, three interlayer conductances, insulated base, a bulk air flux and snow-dependent absorbed sunlight. Precipitation enters at the melting point. Ignore condensed-phase sensible storage, drainage and traffic in this test only. Use ice at 0 °C as enthalpy reference. Require maximum absolute inter-backend and split-run field differences below 1e-8, water residual below 1e-10 kg/m², energy residual below 1e-5 J/m², and nonnegative stores. Time only equivalent updates. Include Python interface costs. Cold timing includes first call and compilation where applicable, build and imports reported separately.

For B use identical partition boundaries for both formats. Measure actual browser calls to local static HTTP files, validate exact member ordering and a joint probability. Compare compressed bytes, write duration, cold and repeated reads, request count and browser heap. Keep geometry common. A public browser must read a local selection without downloading a full cycle. Check payloads independently in Python. Do not use the fixture to claim wide-area network performance.

For N, use the [paired seed and forecast plans](../docs/national.md#reproduction). The [national trial report](../docs/national.md) distinguishes full output, subsets and the cost of finalization.
