# 2.0 release record

This is the controlling addendum to the [interview baseline](../SPECIFICATION.md) and [historical acceptance ledger](acceptance.md). It separates software stability from forecast skill. Version 2.0 provides a stable developer interface. Forecasts remain experimental. Public source only on GitHub. No package registry upload, scheduling, operational warnings, internal data or provider wiring.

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

## Evidence by phase

1. The changes above supersede the matching parts of the original specification. The historical acceptance ledger records checks on earlier software.
2. Both forecast entry points use the same Balanced v1 integration and draw order. See the [interface and migration contract](guide/release.md), [model description](guide/science.md) and [version matrix](guide/development.md#compatibility).
3. The [continuous history example](../examples/continuous.py) advances every analysis even when forecasts are skipped. [AnalysisState](guide/history.md) separates checkpoint publication and restoration from retrieval and scheduling.
4. The [benchmark record](national.md#balanced-20-measurements) distinguishes cold-start road products, window comparisons and earlier four-scenario runs. National peak memory remained below 128 GiB. Neither system met the national runtime target. The surface-exposure trials cover a regional subset.
5. The [frontend contract](guide/data.md) covers uncertainty axes, masks, units, thresholds, denominator counts and bounded reads. [Workflow tests](../tests/test_balanced_workflow.py) compare product selections and storage estimates against the arrays.
6. [Offline verification](../verification/README.md) and the [scoring examples](guide/science.md) cover native comparators, aligned cases, quantile and probability diagnostics and paired uncertainty. Use public synthetic cases to check calculations.
7. The [continuity comparison](guide/science.md#numerical-evidence) includes sampled winter and summer issues on development dates. Identical results relative to 1.1 Balanced establish numerical continuity on those inputs.
8. The [frozen source](https://github.com/ofuhrer/stradacast/tree/37496ab830df6073224582169241ff2627ac69c6) and predeclared comparison rules preceded the separate temporal evaluation. Subsequent documentation and release work preserve that model. Private pavement scores and provider-specific analysis workflows are outside the public distribution. These dates have been used and cannot serve as a fresh test.
9. Independent review identified an input dimension-order assumption. The driver now validates coordinates and normalizes named dimensions before indexing. The release documents the inherited solar calendar approximation, including its leap-year limitation. No scientific parameters changed after evaluation.
10. [Build and migration checks](builds.md) cover the source distribution, wheel, isolated installs, coverage and synthetic comparison to the 1.1 driver. The [CI workflow](../.github/workflows/test.yml) repeats build, test and install checks on Linux and macOS. Only source is distributed.
