# 2.0 release plan and acceptance record

This is the controlling addendum to the [interview baseline](../SPECIFICATION.md) and [historical acceptance ledger](acceptance.md). It separates software stability from forecast skill. The intended release is a stable developer interface with experimental scientific status. Public source only on GitHub. No package registry upload, scheduling, operational warnings, internal data or provider wiring.

## Acceptance criteria

| Phase | Evidence required for release |
|---|---|
| 1. Scope | This addendum identifies which earlier contracts change and what will remain experimental. |
| 2. Architecture | An explicit Balanced design version, common integration path, stable documented Python and CLI entry points, deterministic partitioning and migration tests. |
| 3. State | A provider-neutral analysis checkpoint can start either system. Tests reject gaps, corruption, wrong location, timestamp and design. The independent history survives missed forecast cycles. |
| 4. Scale | Measure Balanced on a national road network for both full horizons, with input, output and hardware definitions. Separate measured runs from estimates and record any shortfall. Compare subset and full throughput, memory, storage and numerical results before and after optimization. |
| 5. Products | Versioned labelled exports for maps, probabilities, member postprocessing, research and diagnostics. Document subset reads, event definitions, storage estimates and valid counts. |
| 6. Verification | Read both ensemble axes and pair by site and valid instant. Verify reductions, missingness, reliability, quantiles, paired uncertainty and case counts on public fixtures. |
| 7. Development | Check scientific continuity on real weather and document the extent of retrospective seasonal coverage, including deficiencies. |
| 8. Freeze | Freeze the candidate and comparison rules before scoring unused times. Preserve independent evidence privately where rights require. No tuning after evaluation. |
| 9. Review | Resolve release-blocking findings from independent code and science review. Record limitations, equations, settings, release evidence and runnable migration instructions. |
| 10. Distribution | Pass offline regressions, artifact checks, documentation, clean installation, Linux and macOS checks and public-source inspection on the final revision. Tag the reviewed source. |

## Changes to the baseline

* FUNC-02 and SCI-05 retain the four conditional scenarios through single mode. The default is representative untreated traffic under Balanced v1. No probabilities are assigned to maintenance assumptions.
* PROB-02 through PROB-06 and OUT-04 apply to the Cartesian product of the 16 physical draws and each requested weather member. Equal weights give each native member the same total weight. Control-only retains physical uncertainty. Counts represent paths, not independent observations.
* INIT-03 distinguishes deterministic physical histories that can fork to either system from full trajectory restarts bound to one system. Inputs must come from a model or analysis, never road observations.
* PERF-01 and PERF-02 retain 10 and 30 minutes as stretch targets on local inputs. Use 33 h × 11 and 120 h × 21, respectively, each crossed with 16 draws. Keep hourly full road member results distinct from compact products and compute-only trials. Aim for peak resident memory below 128 GiB on one multicore Linux server. Report hardware, initialization, cache state and output scope. The earlier four-scenario numbers cannot establish Balanced throughput.
* VER-01 through VER-08 and REL-01 remain scientific evidence requirements. Availability, rights, sample size and installation metadata limit claims. A seasonal sample is not verification over complete seasons. Unknown treatment cannot establish untreated skill. Calibration, retuning, new physics and distributed execution are outside this release.
