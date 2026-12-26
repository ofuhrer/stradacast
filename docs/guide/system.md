# System architecture

**Decision.** A scientist must be able to prepare roads, supply forcing, initialize the model,
run a forecast and read the results with StradaCast alone. A road maintenance analyst must
be able to open a portable dataset in the viewer without installing a model. Continuous
production and observation-based evaluation are optional clients of the scientific package.

This design uses four independent repositories. The baseline is the 2.2.0 source release.
Forecasts are experimental. The examples establish software behaviour, not operational skill.

## Dependencies and ownership

| Repository | Runtime | Owns |
| --- | --- | --- |
| `stradacast` | Python package and CLI with a Rust extension | Static preparation, forcing interface, physics, state, single-cycle execution, scientific products and portable formats |
| [stradacast-workflow](https://github.com/ofuhrer/stradacast-workflow) | Optional Python application | ICON and KENDA delivery, scheduling, recovery, retention, publication and monitoring |
| [stradacast-frontend](https://github.com/ofuhrer/stradacast-frontend) | TypeScript browser application | Local files, catalogue reader, maps, time series, display filters and cartography |
| `stradacast-verification` | Private Python package | Observation quality, matching, scoring, calibration, campaigns and evidence |

```text
local files / public ICON / custom loader       KENDA and ICON deliveries
                  |                                       |
                  |                                workflow (optional)
                  |                                       |
                  +-------------> core <------------------+
                                   |
                  +----------------+--------------------+
                  |                |                    |
           versioned network   checkpoints          native results
                  |                |                    |
                  +----------------+--------------------+----> private evaluation
                                   |                                 ^
                          portable products                   observations
                              /          \
                      local file        workflow catalogue
                              \          /
                                viewer
```

The diagram shows data flow. Only the workflow and verification packages depend on the
core Python distribution. The viewer reads files. No service, sibling checkout, private
package, observation archive or scheduler is required by the core. Generic regression
tests and synthetic evaluation examples can live with the core outside the installed package.

## Standalone use

Run the [installed demonstration](installed.md) from an empty folder. Also test the [offline GRIB example](usage.md#an-offline-first-run) from the source checkout.
After installation, generate synthetic GRIB, run `stradacast prepare`, forecast one
explicit model and initialization time, then inspect the result. The equivalent Python
entry points are [Forecast and Result](components.md). The [continuous example](history.md)
also exercises checkpoints without a deployment.

The built-in single-cycle public loader and local files remain supported. Keep provider
selection and delivery separate from the physics. Adapters must document time intervals,
units, grid, member identity, missing fields and validation against the forcing contract.
A new provider requires validation. A generic interface alone does not establish support.

## Static preparation

The core owns the scientific meaning of the prepared network. In 2.0, `swiss.py` provides
source access, `geography.py` handles selection, sampling and grid mapping, and
`exposure.py` prepares terrain exposure and versioned output. Keep the standalone
`Forecast.prepare()` path even when production automates downloads and caching.

1. Select a canton, a cross-canton road set, points or the complete eligible network.
2. Prepare geometry, sample offsets, elevation, horizon and coverage information.
   Preserve unsupported rows and the exact ordered sample identity.
3. Pin the version containing `network.json`, `roads.parquet`, `samples.parquet` and
   associated exposure data. Reuse the version across compatible cycles. Bind grid
   mappings to the exact grid identity.
4. Rebuild when source editions, selection, sampling or exposure assumptions change.
   Validate restart compatibility before advancing a checkpoint on a different network.

A map filter can select a canton without changing the simulation. A new computational
subset needs a verified sample mapping and a compatible state. Reuse of national
terrain calculations for arbitrary subsets is a future optimization. Display geometry
and shaded relief must never replace model inputs.

## Continuous production

The workflow determines when to run. The core determines the numerical result.

1. Stage and validate hourly KENDA-CH1 forcing, including timestamps and field coverage.
   Advance a single deterministic weather history while retaining the physical ensemble.
   Stop at a gap and backfill in order from the last good checkpoint.
2. On each complete ICON-CH1-EPS or ICON-CH2-EPS delivery, select the compatible
   checkpoint valid at initialization. Fork both systems independently. A delayed run
   must use its original checkpoint. Forecast branches never update the analysis history.
3. Identify results by network, model, cycle, configuration, forcing revision and
   initialization state. Make retries idempotent. Preserve separate identities for
   control and ensemble runs. Control selects one weather member and retains the
   physical ensemble in Balanced.
4. Verify the completed result, generate portable assets, then publish the catalogue
   atomically. Readers retain the last valid catalogue on failure. Retain referenced
   assets and checkpoints long enough for retries, late cycles and historical queries.

Deployment credentials, internal access logic and site paths stay outside public
repositories. Access to private services is never a requirement for public tests.

## File interfaces

| Interface | Consumer | Contract |
| --- | --- | --- |
| Static network | Core, publisher, verification | Network version and ordered sample index, road IDs and offsets, masks, provenance |
| Analysis checkpoint | Core, workflow, analysis exporter | Compatible design, history epoch, exact valid time and sample order |
| [Optional road temperatures](observations.md) | Core and scientific clients | Local packet 1, two unassisted analysis checkpoints, optional result group 1 |
| [Frozen temperature fit](calibration.md) | Core postprocessing | External JSON schema 1, trained independently, no effect on stored trajectories |
| Native forecast | Scientific clients | Completed manifest, versioned Zarr v3 arrays, quality, units and checksums |
| Standalone viewer file | Browser | GeoParquet geometry, versioned metadata and time-indexed values |
| Operational feed | Browser | Small JSON catalogue referencing immutable compressed Arrow IPC geometry, frames and histories |

See [reading results](data.md) for native semantics. Resolve `CURRENT` once, verify
the pinned publication and retain the matching network. Distinguish analysis valid
time, forecast initialization, forecast valid time and publication time. Record
availability for as-of queries. Preserve units, missingness, valid member counts,
ensemble design and attribution. Unknown or unsupported values must never become dry.
Keep raw station records, credentials and native manifests containing local paths
out of public products.

**Transition from 2.0.** Native output is available in the core. The optional
[viewer export utility](https://github.com/ofuhrer/stradacast-frontend/blob/main/tools/publish.py)
currently converts completed results to standalone GeoParquet and the viewer feed.
The target is a reusable portable writer in the core, with the workflow managing
catalogue updates, hosting and retention. Keep the adapter usable during migration.
Check both output paths against the same synthetic fixture before retiring it.
The browser can always open a standalone file without running the workflow.

## Verification and compatibility

Private verification reads the original results and matching network. Pair observations
by site, location, valid time, cycle and lead time. Preserve quality exclusions,
member counts and independent evaluation periods. Keep calibration separate from
held-out assessment. Record the source revision, lockfile, configuration, network,
forcing, checkpoint and observation versions for every campaign.

Release each repository independently. Pin deployments and studies to tested core
revisions. Treat native schema, classification and viewer formats as separate
compatibility decisions. For a contract change, update producer and reader tests,
retain a small redistributable fixture and describe migration before retiring an old
reader. Exercise standalone preparation, checkpoint replay, local file viewing and
feed refresh independently. Operational scheduling and private evaluation are
outside the 2.2 core release.
