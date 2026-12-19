# Development build verification

17 December 2026 · 0.1.0.dev0 · source preview only

## Platform results

| Check | macOS arm64 | Linux x86-64 |
|---|---|---|
| Native code | Rust 1.95.0, two tests passed | Rust 1.95.0, two tests passed |
| Python 3.12 | 38 tests passed | 36 tests passed in Docker under emulation before two additional planning and packaging tests |
| Installation | Clean environment, CLI, synthetic ensemble and readback passed using LLVM linker | Clean manylinux wheel, synthetic ensemble and readback passed. |

The Linux environment used the Python 3.12 slim Bookworm image. Distribution checks run outside the source directory and include import, CLI help, GRIB generation and reading, geographic preparation, an 11-member forecast and comparison of stored summaries with members. Test scripts are tools/build.sh and tools/smoke.sh. Some macOS toolchains require the [linker workaround](guide/development.md). The local CLI build passed with the 26.5 SDK. Neither Linux emulation nor the regional timings certify production throughput.

[Coverage](evidence/coverage.json) was measured with LLVM instrumentation of the Python-loaded native extension and Python line coverage. With forcing and parameter versions 2, 122 Python and eight Rust tests passed locally. Overall 90.26% and scientific core 95.35% exceeded the configured 80% and 90% thresholds. The [pilot](pilot.md) covers live inputs, a regional replay, geometry, browser reads and limitations. The [offline verification guide](../verification/README.md) describes retrospective use. No operational claim follows from these tests.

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
