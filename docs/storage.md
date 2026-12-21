# Road forecasts and storage

## What gets sampled

Each eligible road feature is divided into intervals of at most 100 m by default. Each interval has a sample at its midpoint along the vector. Short tails and structure boundaries remain separate. A road segment and a bridge above it may share an atmospheric input cell. Their elevations, shading and pavement response can differ. Geometry lives in the versioned GeoParquet network, and forecast arrays reference the sample rows of that network.

[The vector inventory](evidence/network.json) covers 112,482.8 km of centreline in Switzerland and Liechtenstein. In the [native cell count](evidence/native-cells.json) all 1,877,618 samples, including masked structures, were mapped using the eight nearest ICON candidates, elevation difference and water penalty. The count uses the actual horizontal constants and road elevations. Preparing terrain horizons and running a national forecast are separate steps.

| Product | ICON domain cells | Unique cells used | Fraction | Projected input for one full cycle |
|---|---:|---:|---:|---:|
| CH1 | 1,147,980 | 25,300 | 2.20% | 1.32 GB |
| CH2 | 283,876 | 7,690 | 2.71% | 2.79 GB |

Reproduce the counts with `python tools/native_cells.py CACHE CH1_GRID.grib2 CH2_GRID.grib2` using the same swissTLM3D edition and horizontal constants. The final column estimates the temporary float64 cell file only. Multiply the measured cell counts by 8 bytes and [6,538 or 45,364 standard messages](evidence/horizons.jsonl). Allow additional space for the current downloaded asset, decoded forcing if spilled, any history cycles, static data and forecast output. Atmospheric profiles increase the message count.

## Measured national input storage

[Both full cycles](evidence/national-replay.json) used the 18 December 2026 06 UTC initialization, four horizontal constants, 18 standard weather fields, all members and every hourly lead. Each OGD asset was staged locally on x86-64 Linux before replaying the projection. The experiment covered 1,877,618 vector samples, including masked structures. These figures use decimal GB, corresponding to the sum of file lengths.

| One forecast initialization | CH1 | CH2 |
|---|---:|---:|
| Forecast period and members | 33 h × 11 | 120 h × 21 |
| Full-domain assets | 1,189 | 4,321 |
| Raw GRIB GB | 15.006 | 25.622 |
| Weather values for selected cells GB | 1.323 | 2.791 |
| Complete cell cache GB | 1.339 | 2.808 |
| Saving relative to raw files | 91.1% | 89.0% |
| Cache plus shared open-sky network GB | 1.835 | 3.304 |
| Linux validation to create cache, seconds | 182.80 | 430.54 |
| Linux repeat validation, seconds | 4.73 | 7.03 |
| Mac offline validation, seconds | 2.23 | 3.23 |

The two bundles together with one 496 MB prepared road network total **4.64 GB**. These input sizes exclude the terrain rasters used in separate surface preparation, downloads in progress, temporary decoded arrays, forecast outputs and restart files. An open-sky network can be used to size processing. Its forecasts omit terrain and obstacle shading. A different network version needs its own mapping and cache. Advanced profile data require more fields.

Linux validation used an eight-core allocation with a 22,000 MiB planning budget on shared storage. The initial timing excludes network transfers. Repeat validation disabled source access. Both bundles were transferred individually to a 16 GiB Apple M1 and verified offline against the exact network and inventory. At 32 evenly spaced indices in each sorted unique-cell list the test decoded all leads and members, including the constructed hour zero. All air temperatures were finite. The Mac preflight used 6,144 MiB total, 1,600 MiB forcing, six threads, 256-sample blocks and no output checkpoint. For those settings the planner estimated 2.12 and 4.38 GB of temporary storage respectively for normalized hourly weather. This was a preflight and subset decoding test. The spill estimates are separate from measured file sizes.

## Moving a prepared network to a laptop

A national surface-exposure run used 41,852 two-metre swissALTI3D tiles (46.81 GB) and 32,227 half-metre swissSURFACE3D Raster tiles (466.34 GB). Preparing all of Switzerland and Liechtenstein is a separate task from running the solver. The preparation machine can keep the source rasters. The [Mac test](evidence/portable-terrain.json) needed **721 MB** of prepared files, including the pointer. The network stores the 24 horizon angles and sky-view factor per sample alongside terrain coverage flags.

1. Run `stradacast prepare` once on a machine with room for the selected geography. Make a snapshot of `geography.network/CURRENT` and the directory named in that file. The directory contains `roads.parquet`, `samples.parquet` and `network.json`. Keep the directory name unchanged.
2. Copy those items under a local network root and set `geography.network` to that root. Keep the selection, spacing and exposure unchanged. If the selection used a polygon, retain the original polygon file. Run `validate` to check the network and the requested cycle. Running `prepare` again will access the static inputs.
3. Supply the cycle through the directory loader, OGD or a checked cell cache for that network. Changing exposure changes the network version. Even when the cell counts agree, a cache or restart for the open-sky version cannot be reused as a surface-exposure one.

On an Apple M1 with 16 GiB of memory, a fresh mapping of all 1,877,618 samples selected 25,300 CH1 cells and 7,690 CH2 cells. The local check verified network hashes and, using a separate test loader for archived projected data, validated all 1,984 messages for ten hours of CH1 with acquisition disabled. This was an input check. It did not run the national solver on the Mac.

## Input lifetime

The default OGD forecast consumes one complete GRIB asset at a time. It reads horizontal constants first, maps the samples, then extracts unique native cells from each asset. It retains the original file hashes, aggregation bounds, missing values and GRIB packing errors. It removes each temporary asset before requesting the next. The temporary projection is removed on exit, including exceptions. This reduces disk usage. The STAC loader still transfers full assets. Local directory mode reads existing GRIBs in place. Explicit downloading and persistent caching are available for replay.

### Reusing a projection

| `weather.cache` | After OGD validation or forecast | Suitable for |
|---|---|---|
| `false` (default) | No dynamic inputs retained | One-off runs |
| `"cells"` | Selected values, sample mapping and source inventory | Repeating the same weather request for a fixed network |
| `true` | Full GRIB assets | Arbitrary later spatial selections |

With `"cells"`, run `validate` or `forecast` once after `prepare`. Each requested cycle gets an immutable `cells-*` directory under `weather.path`. Repeat with the same model, initialization, horizon, control or ensemble choice, standard or advanced forcing, and network version. Forecast products, scenarios and reporting frequency may change. The loader checks hashes and message completeness on reuse. A damaged entry raises an input error. Move it aside before retrying. A new key starts a new acquisition and needs access to the exact cycle. No cycle is substituted. A cache hit replays the captured values without checking for upstream revisions. Keep the original raw inputs separately if future changes of domain or forcing mode are needed. Explicit `download` still writes raw GRIB files. Directory and custom loaders handle their own storage.

In the [ten-hour regional CH1 replay](evidence/retained-cells.json), the complete bundle was 1,983,485 bytes. It included 1,777,664 bytes of weather values, 81,400 bytes of sample mapping and 124,421 bytes of inventory and checksum. The input hashes match the [melting point test](evidence/phase-boundary.json). On x86-64 Linux the first validation took 58.65 s using locally staged OGD files in place of network transfers. A second validation in the same process with source access disabled took 0.068 s. The following compute-only forecast took 8.88 s on eight physical cores and reproduced all 40 published road and quality hashes. These are individual trials on shared storage. They exclude startup, downloading, geography and output serialization.

### Inspecting disk use

Run `python tools/storage_breakdown.py RUN` from a checkout on a committed forecast directory or the parent containing `CURRENT`. The report separates file lengths from filesystem block allocation. It counts quality, coordinates, checkpoint and provenance and attributes per-field files to their groups. The road variables share the road group coordinates. Existing summaries and event products are listed separately. Removing files manually would invalidate the run's checksums. Select a narrower export when creating the forecast.

## Balanced 2.0 output

The road and members profiles store eight fields per path. Six float32 values and two one-byte codes require 26 bytes per sample, path and time before compression. Multiply by the number of exported physical and weather combinations. The full Balanced ensembles have 176 paths for CH1 or 336 for CH2. The [national and regional trials](national.md#balanced-20-measurements) give measured compressed sizes for hourly output with no restart. The default road profile also saves a restart unless you disable it.

Use [compact summaries](guide/data.md#choosing-products) to store 21 bytes per sample and time across all paths before compression. Check `disk` in the validation result for the selected plan. Budget separately for static geometry, quality, metadata, inputs, staging, checkpoints and retained runs. Exposure changes and differences in software versions can require rebuilding prepared networks. Check the [compatibility matrix](guide/development.md#compatibility) before copying a network.

## Output comparison

**Historical measurements.** The comparisons and replay instructions below used the earlier solver and four scenarios. The seven-field product omitted pavement temperature. Reproduce these tests with their original builds.

The [regional comparison](evidence/road-output.json) used 10,175 road samples, four scenarios and two hourly endpoints from 17 December 2026 at 12 UTC. Both products used all members. The temporary loader received archived GRIB bytes in place of network transfers. The earlier full forecast was generated by the source preview at `09aedc8`.

| Measurement | CH1 | CH2 |
|---|---:|---:|
| Full input bytes in 73 assets | 945.0 MB | 437.4 MB |
| Largest individual asset | 36.74 MB | 11.36 MB |
| Selected native cells | 112 | 41 |
| Temporary projected input | 358,400 B | 249,280 B |
| Full compressed forecast groups | 24.13 MB | 45.39 MB |
| Road compressed forecast groups | 3.36 MB | 6.23 MB |
| Full run directory including checkpoint | 63.85 MB | 120.92 MB |
| Road run directory without checkpoint | 3.48 MB | 6.35 MB |

Group sizes sum file lengths in Zarr groups including quality, coordinates and array metadata. Directory sizes also count manifests, checksums and the checkpoint when enabled. Neither measures filesystem allocation. The default checkpoint is retained. Removing it is a separate choice for readers that will never resume the simulation.

For a local comparison, run the same prepared network and raw inputs using `examples/regional.toml` and `examples/frontend.toml` with the latter's weather loader set to `directory`. Compare arrays by name and sample row. All 28 road fields across four scenarios and 12 quality arrays matched exactly. With checkpoint writing enabled, the final state hashes also matched. The compute-only checksums matched the same 40 arrays read back from the frontend run. The automated [loader tests](../tests/test_loader_equivalence.py) also cover an offline catalogue, streamed extraction and cleanup.

## National sizes

These figures describe the historical four-scenario workload. See [Balanced 2.0 output](#balanced-20-output) for current plans.

The [revised terrain-aware runs](national.md#historical-national-results-at-a-glance) used Zstandard for the full hourly ensemble and four scenarios. CH1 occupied **102.15 GB** and CH2 **710.66 GB**, including the restart files. The seven original road fields, group coordinates and quality accounted for 19.50 GB and 142.19 GB. State and condition arrays alone accounted for 0.559 GB and 3.507 GB. These are subtotals inside the full run. For a small map export, allow extra space for coordinates, quality, provenance and any requested restart. Chunk sizes and time intervals also affect the result.

With terrain and local shading the [earlier gzip repeats](national.md#terrain-aware-first-and-repeat-runs) used 112.02 GB for CH1 and 810.04 GB for CH2. The seven road fields, group coordinates and quality occupied 20.46 and 149.34 GB respectively. The state and condition arrays alone occupied 0.776 and 6.818 GB. File lengths exclude the separate static network and inputs.

The [national open-sky runs](national.md) measured 106.86 GB of files for CH1 and 793.42 GB for CH2 across all scenarios and members. The seven road fields and quality account for 20.36 and 150.24 GB respectively. The two map codes alone account for 0.75 and 6.48 GB before adding quality, coordinates and provenance. A [separate two-field CH1 run](national.md#a-national-map-of-state-and-condition-codes) wrote 770 MB total, keeping every member and scenario.

### Uncompressed estimates

The seven road fields use five float32 values and two uint8 codes per sample, scenario, member and time. At hourly cadence with four scenarios, that is about 60.0 GB for CH1 and 416.4 GB for CH2 before compression. The previous full dynamic fields require about 269 GB and 1.87 TB. These estimates exclude metadata, quality, coordinates and optional restart state. Restart payloads add 7.27 GB and 13.88 GB respectively. The short regional compression ratios cannot establish national storage or runtime.

The original national timing target used the full profile, all members, four scenarios, restart and actual serialization. A road-only trial and a compute-only trial answer different questions. See the [workload definitions](../benchmarks/WORKLOADS.md).

## Ten-hour input replay and the melting point

For [this regional CH1 replay](evidence/phase-boundary.json), the forecast started on 18 December 2026 at 06 UTC and included all 11 members, four scenarios and ten hourly endpoints. The 361 full-domain GRIB assets totalled 4,571,186,519 bytes. The projected file held 1,777,664 bytes across 112 native cells. This is the size of the extracted values only. During OGD acquisition the current GRIB and its temporary metadata also occupy disk. The regional run kept 10,175 road samples, of which 44 were masked.

The Linux comparison at 82e9fcd used the same assets in the directory loader and as a local replay of the OGD download stream. The full directory run and seven-field projected run agreed byte for byte on 40 shared arrays and the checkpoint. The separately simulated control matched all 122 output and quality fields when compared with member zero and the common quality data.

The Apple Silicon run extracted the 25,300 nationally selected native cells before applying the regional map. Eight of 4,457,640 valid temperatures differed from Linux by at most 6.94 × 10⁻¹⁸ °C. At a strict zero threshold even this residue matters. The column-2 solver sets temperature to the fresh-water equilibrium value during partial melting and freezing. No tolerance band is applied to dry roads or to brine. A repeat with column-2 matched all 40 road and quality arrays across these two machines. On the Mac, 63 outputs moved to exact zero relative to column-1. One ice storage value also changed by 0.000032 mm water equivalent. Road state codes stayed identical. Regenerate older checkpoints for the new solver.

To compare retained inputs, use the regional example with ten hours and hourly output. Set 1,024 points and ten times per block. Compare with the same run using the road profile and the temporary OGD loader, supplying the originally archived assets if the cycle has expired. Match the network and sorted asset hashes first. The evidence records SHA256 of each road or quality array from the reader in C order, without coordinates. This checks reproducibility on this case and cannot measure forecast skill.

## Restart write trial

[Three-hour CH1 initialization](evidence/seed-storage.json) used the national open-sky network, 03 UTC on 18 December 2026, 11 members, four scenarios and the column-2 physics on Linux. Both trials read the same 109 staged GRIB files, used 64 physical cores, wrote hourly state codes and quality, and kept the full 06 UTC checkpoint. The output variable selection applies only to the forecast arrays. Restart requires the full model state. This is a seed for the later timing trial, outside the 33-hour workload.

The earlier writer filled separate scenario slices of a file-backed state array and hashed it twice. The new writer fills one contiguous batch in RAM, appends it in sample order, then derives the state digest from the output integrity check. External CLI wall time was 744.80 s for the earlier invocation and 311.03 s for the repeat. These were different shared nodes with other jobs running. Simulation alone varied from 161.35 s to 83.39 s. The comparison cannot isolate a speedup due to writing.

Both restarts were byte-identical. A direct comparison of checksum listings failed. Rehashing every file and decompressing each differing chunk identified 1,143 gzip timestamps as the sole differences. All other 35 files in the listings agreed. Compare decoded arrays for reproducibility, and verify each run's integrity with its own checksums. The separate manifest contains generation and timing metadata.

## Checking compressed output

For spatial batches aligned with the Zarr chunk boundaries, the writer hashes each compressed chunk in memory as it saves it. The last batch can be shorter. The writer still reads the checkpoint and array metadata at completion. If successive batches share a chunk, the final pass rereads the complete output so the digest describes the last write. The serialization timer includes hashing during writes. The integrity timer covers the final pass.

On Apple Silicon, the ten-hour CH1 regional case above used the full profile, 1,024 points and six times per block. A separate read verified all 2,404 listed files (164,749,643 bytes) in each run. The 122 fields, coordinates, Zarr metadata and restart matched after decompressing chunks. Serialization and final integrity together took 4.80 s with the earlier writer and 4.56 s with write-time hashing. The final pass alone fell from 0.38 s to 0.05 s. This single pair measures those two stages only.

To check stored bytes independently, run `shasum -a 256 -c SHA256SUMS` inside a committed version directory. Also compare the SHA256 of the listing with `checksums_digest` in `manifest.json`. This reads the full output and can take considerable time on shared filesystems.
