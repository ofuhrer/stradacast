# Development and verification

Use the pinned lockfiles. The Python orchestrator assembles labelled batches and the PyO3 extension advances independent road columns using Rayon. The loader interface supplies a validated inventory for one model and reference time. Implement a model with a version string, compatible initial state and a simulate method returning a labelled dataset and checkpoint. Inject implementations with Forecast(config, loader=..., model=...). Never read observational data in either extension.

```sh
rustup component add llvm-tools-preview
uv sync --locked --group docs --group audit
.venv/bin/ruff check src tests tools verification examples
.venv/bin/ty check
.venv/bin/sphinx-build -W -b html docs/guide .work/guide
sh tools/coverage.sh
uv run --locked cargo test --locked
sh tools/build.sh
```

The coverage script instruments the extension loaded by Python. Native and Python coverage thresholds apply to project code. Build unsigned archives in a clean checkout. Run the artifact scanner and install each exact wheel into a new environment. Use sh tools/smoke.sh with the environment's bin directory. Review dependency licences and security audits separately. Do not distribute private observations, local cache files, third-party source checkouts or credentials.

## Apple Silicon builds

If dyld reports a misaligned LINKEDIT string pool, check the installed Apple SDK and linker. The local development build on the macOS 27 toolchain passed the clean wheel test using the installed 26.5 SDK and the LLVM linker bundled with Rust. Use this workaround only with that SDK available.

```sh
export SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk
host="$(rustc -vV | sed -n 's/^host: //p')"
export RUSTFLAGS="-C link-arg=-fuse-ld=$(rustc --print sysroot)/lib/rustlib/$host/bin/gcc-ld/ld64.lld"
sh tools/build.sh
```

## Scientific checks

The four finite volumes exchange heat through neighbouring thermal resistances. The exposed surface exchanges shortwave, longwave, turbulent and precipitation heat with the atmosphere. Decks also exchange heat at the lower face. Track water, ice, frost, snow and salt through phase changes and losses. The dry cold start is especially uncertain during the first hours. Traffic and treatment schedules are hypothetical. No probabilistic calibration is applied.

From the repository root run `uv run --locked python -m verification.report .work/demo` for a synthetic report. Review the protocol in verification/PROTOCOL.md before handling independent observations. Solver conservation, numerical convergence and comparison with another model cannot establish skill against actual road sensors. No measured forecast skill is available for this build.

## Compatibility

Development version 0.1.0.dev0 uses configuration, network, forecast, restart, classification and array schema versions 1, forcing and parameter versions 2 with the column-1 model. Check the manifest and restart contract. Recompute networks or rerun incompatible forecasts from retained inputs. Record any incompatible change in CHANGELOG.md during 0.x. From 1.0, deprecations require documented warnings for at least one minor release before removal in a later major version.
