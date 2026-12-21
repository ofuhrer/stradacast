# Software contract and migration

Version 1.1.0 distributes source on GitHub. The software contract lets applications build against stable interfaces. Road temperature, road state, hazard probabilities and treatment responses remain experimental. No independent evaluation supports safety decisions. Use meteorological predictions and static inputs for forecasts. Keep observations in separate verification workflows.

## Supported surface

| Area | Commitment within 1.x |
|---|---|
| Python | Import Forecast, Result, StorageError and __version__ from stradacast. Use Forecast.from_config, prepare, download, validate, run and benchmark_compute. Result accepts a concrete run directory as a pathlib.Path. It exposes path, metadata, latest, verify and open. Existing stradacast.storage imports remain available. |
| Command line | Use the [documented subcommands and overrides](usage.md). Parse standard output as JSON for successful subcommands. Errors use a nonzero exit status and structured diagnostics. Help and version are plain text. |
| Configuration | Use schema_version = 1. Relative paths resolve from the file declaring each setting. Preserve included files when moving a plan. |
| Files | Use versioned manifests, the [output dictionary](data.md) and the [compatibility matrix](development.md#compatibility). Ignore additional unrecognized metadata fields. Unsupported schema versions are rejected. |

Internal modules, the Rust ABI, research interfaces under stradacast.experimental, verification scripts, benchmark timings and byte-for-byte floating point identity across platforms are outside the stability commitment. Configuration defaults and scientific behaviour can evolve with documented changes. Pin the exact release, network, weather inventory, settings and checkpoint for reproducibility. A deprecated public interface keeps working for at least one minor release with a runtime warning identifying its replacement and earliest removal in a later major version.

## Upgrade from 1.0

Existing configurations retain the column-2 model. They can resume matching column-2 checkpoints. To try column-3, start a new lineage and select untreated scenarios explicitly. See [scientific options](science.md). The new Python science drivers, block interface, diagnostic arrays and evaluation helpers are experimental. Pin the software and design version. These in-memory checkpoints are separate from published Result directories.

## Read an immutable forecast

After the [offline example](usage.md), run this from the checkout root.

```python
from stradacast import Result

run = Result.latest("examples/data/offline-runs")
info = run.verify()
with run.open("natural/members") as members:
    temperature = members.surface_temperature.isel(sample=0).load()
print(info["network_version"], temperature.shape)
```

The expected shape is (11, 8). Result.latest reads CURRENT once and pins the directory. A later publication leaves this handle on the original version. Keep that directory and the corresponding network available while clients read it. For an older version, pass the specific directory to Result. Match network_version before joining sample rows.

Use verify once on ingestion, especially after copying a run. It reads all payload files including any checkpoint and checks the digest index, file membership, group and variable metadata paths, and state digest. It needs memory for file names and rejects symbolic links inside the run. It assumes an immutable local directory and a trusted manifest. It cannot authenticate the publisher, validate the contents of the separate network, or detect a coordinated rewrite of files and manifest. A successful check returns the manifest. On StorageError restore the original run or regenerate it. Ordinary metadata access and lazy open skip this full pass. Inspect with --verify checks the same payload and prints the manifest only after success.

## Upgrade from source previews

1. Install the tagged source in a fresh checkout with the locked dependencies. Rebuild Python and Rust together. Confirm stradacast --version reports 1.1.0. If an Apple Silicon build fails at import, follow the [linker instructions](development.md#apple-silicon-builds).
2. Identify old checkouts by commit. Several snapshots report 0.1.0rc1. Public revision 2c19a34 already uses aligned LV95 exposure and the optional damped profile. Rebuild bounding-box, administrative and polygon selections in a fresh directory for the corrected clipping of closed roads. Rebuild earlier networks with another exposure algorithm too. Refresh old projected cell caches from the original weather before relying on offline replay. Preserve old runs with their matching network.
3. Keep schema 1 plans and original profiles. Use integer member IDs. Remove the synthetic weather marker when replacing the tutorial inputs with real data. Check model, parameter, initialization, member, scenario and network compatibility before resuming. Regenerate incompatible checkpoints from original inputs. Do not rename a network or edit a manifest to force a restart.
4. Compare a short known cycle before switching consumers. Verify summaries against members where both are exported. Probabilities are conditional on a scenario. Keep scenarios and systems separate.
