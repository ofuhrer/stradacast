# Development and verification

Use the pinned lockfiles. The core and test suite use CPython 3.12. Build the guide in a separate CPython 3.13 environment to use Sphinx 9.2 with Docutils 0.23.1. The Python orchestrator assembles labelled batches and the PyO3 extension advances independent road columns using Rayon. The loader interface supplies a validated inventory for one model and reference time. Implement a model with a version string, compatible initial state and a simulate method returning a labelled dataset and checkpoint. Select single mode for custom models. Inject implementations with Forecast(config, loader=..., model=...). Never read observational data in either extension.

```sh
rustup component add llvm-tools-preview
uv sync --locked --group audit
.venv/bin/ruff check src tests tools verification examples
.venv/bin/ty check
UV_PROJECT_ENVIRONMENT=.work/guide-venv uv run --locked --python 3.13 --no-dev --group docs sphinx-build -W -b html docs/guide .work/guide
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
uv sync --locked --reinstall-package stradacast --group audit
.venv/bin/stradacast --version
sh tools/build.sh
```

## Scientific checks

The four finite volumes exchange heat through neighbouring thermal resistances. The exposed surface exchanges shortwave, longwave, turbulent and precipitation heat with the atmosphere. Decks also exchange heat at the lower face. Track water, ice, frost, snow and salt through phase changes and losses. The dry cold start is especially uncertain during the first hours. Traffic and treatment schedules are hypothetical. [Temperature calibration](calibration.md) is a separate opt-in postprocessing step.

From the repository root run `uv run --locked python -m verification.report .work/demo` for a synthetic report. Review the protocol in verification/PROTOCOL.md before handling independent observations. Solver conservation, numerical convergence and comparison with another model cannot establish skill against actual road sensors. This distribution includes no road observations or associated skill scores. See the [numerical comparison](science.md#numerical-evidence) for the scope of the release checks.

## Compatibility

**2.2 migration.** An omitted ensemble now selects `balanced-v2` with adaptive snow. Preserve the original plan and output directory. For a v1 replay set `ensemble = "balanced"` explicitly under `[execution]` and match the original `adaptive_snow` flag (false for 2.0.0). Existing networks and result arrays remain usable. Analysis schema 1 distinguishes `column-3/balanced-2` from `column-3/balanced-1` through the design and geometry digest. The forecast contract also records the forecast clock. Use a new analysis and restart lineage for each design. To roll back, restore the v1 plan and its matching checkpoints.

The [2.3 release](release.md) uses the contracts below. Earlier development snapshots shared the name 0.1.0.dev0. Identify the preview by source revision as well as package version. The reference preview is 65c7c57.

| Component | Version 2.3 | Migration from older snapshots |
|---|---|---|
| Configuration | Integer schema_version 1, also the default | Check included plans separately. To request the former complete output set, choose profile = "full" in the output table. To retain downloaded GRIB files set cache = true in the weather table. |
| Prepared network | Schema 1, algorithm lv95-rays-3-portals-2 with suffix -clip-2 for area selections | Run prepare in a fresh directory to rebuild exposure on the aligned LV95 pixel grid. Keep the original geometry with the original forecasts. |
| Forecast and array layout | Forecast 1, schema 2, Zarr v3 | Open with Result and use the manifest to find available groups and variables. To add missing fields rerun with the selected output profile. |
| Classification | 1 | Retain the versioned meanings of the original codes. A reader that does not recognize a classification refuses to interpret it. |
| Physical model | Balanced v2 with column-3 | Start a new lineage. Use single mode for custom parameters and treatment experiments. |
| Forcing | 2 | Use positive forecast leads. Rebuild older trajectories from the original cycles. |
| Parameter set | 3 | Check the resolved material in the old manifest. For an experiment reproducing an older material, supply its complete profile explicitly and start a new run. |
| Deterministic analysis | Analysis schema 1, Balanced v2 by default | Preserve the epoch, draw order, complete ordered road geometry, supported mask, state fields and exact UTC issue. The same directory can seed both systems. |
| Forecast restart | State 1 and contract 1 | Match the checkpoint time, network, grid mapping, system, member order, scenarios, engine, physics and state fields. Regenerate the checkpoint when any of these or the forcing or parameter versions differ. |

Opening existing arrays for display does not require restarting the original simulation. If the reader rejects a format, use the originating source revision to open the data or replay the original inputs with the new software. Preserve the original manifests and checksums.

### Check migration from 1.1

With two isolated installations, run `python tools/check_balanced.py /path/to/1.1/bin/python /path/to/candidate/bin/python`. The script generates synthetic GRIB for both forecast systems, checks the explicitly selected five-second forecast against the 1.1 Balanced driver at storage precision and compares all final state fields at double precision. It also reads earlier arrays and checks that previous checkpoints are refused.

### Public interface changes

Personal deployments can follow main. While no forecasters or external consumers
depend on a stable interface, small tested changes can land immediately, including
breaking changes. Remove obsolete paths in the same change without a deprecation
period. Update clients, pins, tests and examples across the core, workflow, viewer
and verification tools together. Test all three clients against the candidate,
then update both Python lockfiles to the same tagged core commit and refresh
the viewer fixtures at each release. Preserve archived campaign pins.
Record migration or regeneration instructions in
the changelog. Version changed formats and reject incompatible inputs explicitly.
Keep tags and research evidence reproducible. Revisit these expectations when
someone outside the maintainer's own deployment needs a stable interface.
