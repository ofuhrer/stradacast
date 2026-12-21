# Build and installation checks

## 2.0.0 source release

A clean Apple Silicon checkout with CPython 3.12.12 passed 216 Python tests and 19 Rust tests. Combined line coverage was 92.38% overall and 95.56% in the scientific core. Formatting, type checks, Clippy, the requirements mapping, dependency declarations, third-party notices and the documentation build passed. The lockfile advisory check found no listed advisories in the 174 registry versions at the time of the check. Registry results change over time.

The wheel and source archives passed the distribution checks and each installed into its own environment. The [smoke tests](../tools/smoke.sh) exercised both forecast systems outside the checkout. The [1.1 migration comparison](guide/development.md#check-migration-from-11) passed for both systems. The [continuous example](guide/history.md) restored deterministic checkpoints across a skipped issuance. These archives are local test artifacts. Only source is published.

For repeatable checks, see the [build instructions](guide/development.md), [CI configuration](../.github/workflows/test.yml) and [release record](release-2.md). The sections below describe historical versions.

## Experimental 0.1.0rc1 · 19 December 2026

The [reviewed source](https://github.com/ofuhrer/stradacast/commit/a94e047c3be20e0e9a20bf55f7d66cc65c41b815) is available on GitHub. The checks below concern local and CI builds. That preview had no release tag, binaries or registry package. See the [scientific assessment](assessment.md), [changelog](../CHANGELOG.md) and [compatibility matrix](guide/development.md#compatibility).

### Installation

The local Apple Silicon build used Python 3.12.12, uv 0.13.17, Rust 1.95.0 and the [LLVM linker](guide/development.md). All 155 Python tests and eight Rust tests passed. [Combined line coverage](evidence/coverage.json) was 90.86% overall and 95.51% for the scientific core. The thresholds are 80% and 90%. The test suite loads the instrumented native extension into Python.

A clean environment installed the wheel. A second environment built and installed the source distribution offline. Both ran CLI help, generated synthetic GRIB, prepared the point, forecast 11 members for two hours, and compared the 15-minute mean temperatures against the member arrays outside the checkout. The [public CI run](https://github.com/ofuhrer/stradacast/actions/runs/50521576187) also builds and checks the wheel on macOS 15 and Ubuntu 24.04. [Artifact digests](evidence/rc1/artifacts.json) identify these specific builds. Recompiling native code on another toolchain can change the wheel digest.

### Compatibility with the source preview

The reference client and configuration date to [09aedc8](https://github.com/ofuhrer/stradacast/tree/09aedc80faeb539d980d779d077883243324d980). The smoke script, offline plan, included point plan and synthetic input generator were unchanged through [the final dev0 preview](https://github.com/ofuhrer/stradacast/tree/65c7c5786836c9db12907462536167a8dc21d333). The development version alone does not identify older snapshots.

On Apple Silicon the two installed clients each read both runs and resumed from both checkpoints at 02 UTC. All member, summary and quality arrays, including coordinates and attributes, matched exactly for the cold and resumed runs. The final state arrays were identical. The [record](evidence/rc1/compatibility.json) includes the fixture and state hashes. This covers one synthetic site, the natural scenario and two CH1 cycles. For a different parameter set or solver use the migration instructions above.

To repeat, extract each public revision in its own directory and run `sh tools/build.sh` in each. Install each wheel in a separate Python 3.12 environment. From the candidate checkout set PREVIEW and CANDIDATE to the absolute environment directories and OLD_SOURCE to the preview checkout.

```sh
(cd "$OLD_SOURCE" && sh tools/smoke.sh "$CANDIDATE/bin")
sh tools/smoke.sh "$PREVIEW/bin"
python tools/check_compatibility.py "$PREVIEW/bin/python" "$CANDIDATE/bin/python" "$OLD_SOURCE/examples"
```

### Real-input regression check

The installed Apple Silicon wheels also replayed the [Sevelen–Vaduz pilot](pilot.md) from archived MeteoSwiss GRIB for 17 December 2026 at 12 UTC. Use [rhine.toml](../examples/rhine.toml) with the directory loader pointed to the retained GRIB, profile = "full", the same prepared network and separate output paths. The replay covered all four scenarios and eight 15-minute endpoints. Of 74 road samples, one was masked. CH1 supplied 11 members and CH2 supplied 21.

For each system the preview and candidate produced identical contents in all 15 array groups. We rehashed all 2,685 files listed per run and compared the name-to-digest mappings, including the checkpoint. The [comparison record](evidence/rc1/pilot.json) sorts the entries by relative filename and hashes each digest list as UTF-8 lines with two spaces between the digest and filename and a final newline. This excludes run-specific manifest fields such as timestamps. No sensor data entered this check.

### Reference runs

The [CH1 seed](evidence/rc1/ch1-seed.toml), [CH1 run](evidence/rc1/ch1-run.toml), [CH2 seed](evidence/rc1/ch2-seed.toml) and [CH2 run](evidence/rc1/ch2-run.toml) use portable relative paths. [Resolved settings](evidence/rc1/resolved.json) include candidate defaults. Supply the original inputs and follow the [national trial instructions](national.md). The [CH1 measurements](evidence/parallel-national.json) and [CH2 measurements](evidence/overlap-national.json) came from different earlier source revisions. The candidate has no separate national timing.

## Earlier 0.1.0.dev0 checks

17 December 2026 · 0.1.0.dev0 · source preview only

### Platform results

| Check | macOS arm64 | Linux x86-64 |
|---|---|---|
| Native code | Rust 1.95.0, two tests passed | Rust 1.95.0, two tests passed |
| Python 3.12 | 38 tests passed | 36 tests passed in Docker under emulation before two additional planning and packaging tests |
| Installation | Clean environment, CLI, synthetic ensemble and readback passed using LLVM linker | Clean manylinux wheel, synthetic ensemble and readback passed. |

The Linux environment used the Python 3.12 slim Bookworm image. Distribution checks run outside the source directory and include import, CLI help, GRIB generation and reading, geographic preparation, an 11-member forecast and comparison of stored summaries with members. Test scripts are tools/build.sh and tools/smoke.sh. Some macOS toolchains require the [linker workaround](guide/development.md). The local CLI build passed with the 26.5 SDK. Neither Linux emulation nor the regional timings certify production throughput.

[Coverage](evidence/rc1/previous-coverage.json) was measured with LLVM instrumentation of the Python-loaded native extension and Python line coverage. With forcing and parameter versions 2, 128 Python and eight Rust tests passed locally. Overall 90.43% and scientific core 95.35% exceeded the configured 80% and 90% thresholds. The [pilot](pilot.md) covers live inputs, a regional replay, geometry, browser reads and limitations. The [offline verification guide](../verification/README.md) describes retrospective use. No operational claim follows from these tests.

## Dependencies and notices

PyO3 0.27.2 was replaced by 0.30.1 after [RustSec 2026-0176](https://rustsec.org/advisories/RUSTSEC-2026-0176.html) and [RustSec 2026-0177](https://rustsec.org/advisories/RUSTSEC-2026-0177.html). The [repeat OSV scan](evidence/advisories.json) matched no advisories for the 174 public registry package versions in the project and prototype lockfiles. Recheck with `python tools/audit_locks.py`. A dated scan cannot exclude undisclosed vulnerabilities or cover every system library.

[Native notices](../THIRD_PARTY_NOTICES.txt) include the locked transitive Rust crates. The build selects MIT terms where MIT and Apache are alternatives and retains the Unicode, LLVM exception and BSD texts where applicable. Python dependencies are installed separately. The licence scanner did not classify eccodeslib and eckitlib. The local wheel licence files for versions 2.50.2.38 and 2.5.1.38 contain Apache 2.0 text. No binary dependency bundle, external input dataset, compiled comparator or restricted data extract is included in the public source.

Original code is licensed to users under [BSD-3-Clause](../LICENSE). Public input attribution and examples are in the [README](../README.md). The independent comparator has its own [build and comparison instructions](comparison.md). Only the public project source is intended for GitHub. There is no PyPI publication or binary release.

### Source distribution review, 19 December 2026

The [licence inventory](evidence/dependencies.json) records ecosystem, package, version and declaration for all 174 distinct public registry versions in the five lockfiles. Some metadata lists several classifiers without specifying how they combine. The strings record what the packages declare. They do not authorize redistributing third-party binaries.

| Scope | Versions | Disposition for this source preview |
|---|---:|---|
| Rust project and prototype | 30 | Cargo metadata checked against the locks. Native notices are included and regenerated for comparison in CI. The prototype introduces no additional crate versions. |
| Python project and prototype | 110 | Installed separately. Includes alternative Python and platform resolutions. Docutils lists public domain, BSD and GPL classifiers. Hypothesis and certifi list MPL terms. No copies of these packages ship in the source tree. |
| Browser prototype | 34 | All registry entries declare MIT in the npm lock. The developer builds the browser bundle locally. The repository excludes installed modules and the bundle. |

The source review found no vendored dependency trees, binary packages, external comparator sources, raw forecast files or observation extracts. The public evidence includes model metadata, aggregate measurements and synthetic comparisons. Check the separate terms for any new dataset, browser bundle or binary distribution before shipping it.

Run `python -m tools.license_inventory` from the repository root to compare the inventory with the lockfiles. To rebuild it, sync the locked project environment including docs and audit groups, sync the prototype environment, and run `cargo fetch --locked` in each project. Put missing versions from the Python locks in a dedicated wheel directory. This review used the pinned universal wheels for colorama 0.4.6, docutils 0.23.1 and Sphinx 9.2.0. Run `python -m tools.license_inventory --wheels PATH` and review the diff. The tool checks supplementary wheel hashes against the locks before reading metadata. Recheck native texts with `python tools/notices.py --check`. Rerun the advisory scan after updating dependencies.
