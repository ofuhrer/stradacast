# Software contract and migration

This page describes the tagged 2.3 interface. Development on main follows the [main branch policy](development.md#public-interface-changes). Road temperature, road state, hazard probabilities and treatment responses remain experimental. No independent evaluation supports safety decisions. Keep evaluation outcomes separate from forecast inputs.

## Supported surface

| Area | Interface in 2.3.0 |
|---|---|
| Python | Import Forecast, Result, AnalysisState, Balanced, BalancedV2, TemperatureCalibration, RoadDriver, StorageError and __version__ from stradacast. Use Forecast.from_config, prepare, download, validate, run and benchmark_compute. Result accepts a concrete run directory as a pathlib.Path. It exposes path, metadata, latest, verify, open, series and window. Use the documented driver methods and [analysis checkpoints](history.md). Existing stradacast.storage imports remain available. |
| Command line | Use the [documented subcommands and overrides](usage.md). Parse standard output as JSON for successful subcommands. Errors use a nonzero exit status and structured diagnostics. Help and version are plain text. |
| Configuration | Use schema_version = 1. Relative paths resolve from the file declaring each setting. Preserve included files when moving a plan. |
| Files | Use versioned manifests, the [output dictionary](data.md) and the [compatibility matrix](development.md#compatibility). Ignore additional unrecognized metadata fields. Unsupported schema versions are rejected. |

Internal modules, the Rust ABI, research interfaces under stradacast.experimental, verification scripts, benchmark timings and byte-for-byte floating point identity across platforms are outside the documented interface. Configuration defaults and scientific behaviour can evolve with documented changes. Pin the exact release, network, weather inventory, settings and checkpoint for reproducibility. Applications that require a fixed interface should use the corresponding release tag.

## Upgrade from 2.2

Rebuild the package and use a fresh workflow root. The default ensemble layout
is unchanged. To adopt [per-road spacing](usage.md#per-road-spacing), prepare
the network again and regenerate the analysis and forecast products from the
original weather. For [rotating CH2](usage.md#reduced-ch2-forecasts), update
readers for [provenance schema 2](data.md#rotating-forecast-provenance) and
regenerate the viewer feed from the new native summaries. Preserve the old
software, inputs and state for historical replays.

## Upgrade from 2.0

Rebuild Python and Rust together. Balanced v2 with adaptive snow is now the default.
Retain the original configuration and checkpoints to replay Balanced v1. Use
`ensemble = "balanced"` and `adaptive_snow = false` for the 2.0 defaults.
Regenerate analysis and restart histories for v2. Native forecast schema 2
remains readable. See [optional observations](observations.md) and
[temperature calibration](calibration.md) for their distinct input contracts.
Experimental 2.1 snapshots have separate build identities. Refit on compatible
native forecasts before applying calibration.

## Upgrade from 1.x

1. Rebuild Python and Rust together. Remove the old engine setting. Requests for column-2 fail validation. Start from a cold or spin-up initialization and regenerate prior checkpoints. Keep old run directories and their matching geometry for display.
2. For the default [Balanced ensemble](science.md), remove custom materials, actions and scenario overrides. Open `representative/members` and reduce both `physical` and `member` for road probabilities. Weather fields have only a member axis. The upper pavement temperature can differ from the snow skin temperature.
3. For one physical configuration per weather member, set `execution.ensemble = "single"`. List the desired scenarios explicitly and set `physics.cold_profile = "ground"` if you need an isothermal start. Maintenance experiments now use column-3. The solver change affects results even with identical inputs.
4. Use the original release to reproduce historical forecasts. The current reader opens schema 1 and 2 results. Check the manifest before indexing arrays.

## Read an immutable forecast

After the [offline example](usage.md), run this from the checkout root.

```python
from stradacast import Result

run = Result.latest("examples/data/offline-runs")
info = run.verify()
with run.open("representative/members") as members:
    temperature = members.surface_temperature.isel(sample=0).load()
print(info["network_version"], temperature.shape)
```

The expected shape is (16, 11, 8). Result.latest reads CURRENT once and pins the directory. A later publication leaves this handle on the original version. Keep that directory and the corresponding network available while clients read it. For an older version, pass the specific directory to Result. Match network_version before joining sample rows.

Use verify once on ingestion, especially after copying a run. It reads all payload files including any checkpoint and checks the digest index, file membership, group and variable metadata paths, and state digest. It needs memory for file names and rejects symbolic links inside the run. It assumes an immutable local directory and a trusted manifest. It cannot authenticate the publisher, validate the contents of the separate network, or detect a coordinated rewrite of files and manifest. A successful check returns the manifest. On StorageError restore the original run or regenerate it. Ordinary metadata access and lazy open skip this full pass. Inspect with --verify checks the same payload and prints the manifest only after success.

## Upgrade from source previews

1. Install the current source in a fresh checkout with the locked dependencies. Rebuild Python and Rust together. Confirm stradacast --version reports 2.0.0. If an Apple Silicon build fails at import, follow the [linker instructions](development.md#apple-silicon-builds).
2. Identify old checkouts by commit. Several snapshots report 0.1.0rc1. Public revision 2c19a34 already uses aligned LV95 exposure and the optional damped profile. Rebuild bounding-box, administrative and polygon selections in a fresh directory for the corrected clipping of closed roads. Rebuild earlier networks with another exposure algorithm too. Refresh old projected cell caches from the original weather before relying on offline replay. Preserve old runs with their matching network.
3. Keep schema 1 plans and original profiles. Use integer member IDs. Remove the synthetic weather marker when replacing the tutorial inputs with real data. Check model, parameter, initialization, member, scenario and network compatibility before resuming. Regenerate incompatible checkpoints from original inputs. Do not rename a network or edit a manifest to force a restart.
4. Compare a short known cycle before switching consumers. Verify summaries against members where both are exported. Probabilities are conditional on a scenario. Keep scenarios and systems separate.
