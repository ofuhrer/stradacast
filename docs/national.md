# National forecast trials

These engineering trials measure the cost of publishing forecasts. They contain no comparison with observations. An open-sky run omits terrain and building shadows and cannot establish performance or skill for the terrain-aware configuration.

For the subsequent comparison with the 2.0 release, see the [Balanced acceleration trials](acceleration.md).

## Balanced 2.0 measurements

The 2.0 workload uses one representative untreated scenario crossed with 16 physical draws and every native weather member. The cycle is 18 December 2026 at 06 UTC. Both systems use the same open-sky selection of 1,877,618 samples at nominal 100 m along roads, with unsupported rows retained. Geographic version `1322d4d4f346518f56379a98e2dacf085f6b3bc15f4292f35043b85bd5a56818`. A single Linux node has two AMD EPYC 7713 processors, 128 physical cores in total and simultaneous multithreading. Each run uses 128 worker slots, four spatial sections, a 96 GiB working budget and 16 GiB forcing allowance. Inputs are staged GRIB files on shared storage. Cache state is uncontrolled.

### Numerical and performance comparison

Three non-overlapping windows at the start, middle and end of the network were run on the full horizons before and after downscaling reuse and selected-field buffering. Every group matched by SHA-256 at storage precision. Median times cover each window from mapped weather through road member hashes, excluding national validation and decoding. Peak RSS includes preceding windows in the same process. No files were published by this comparison.

| System | Samples per window | Median before | Median after | Peak RSS before | Peak RSS after |
|---|---:|---:|---:|---:|---:|
| CH1 | 4,096 | 8.78 s | 5.41 s | 20.06 GiB | 7.19 GiB |
| CH2 | 768 | 12.78 s | 9.64 s | 26.24 GiB | 9.61 GiB |

The measured short national trials published compact hourly data, Zstandard compression and no restart file. Cold starts used the standard mode and a fixed draw epoch of 1 January 2026 UTC. Both results passed payload verification. The reader loaded two fields for the first 1,000 samples and first time and found a maximum count of 176 or 336, respectively. The payload includes spatial quality, coordinates and metadata. Timings run from the Python run method through publication. Subsequent viewport and integrity reads are separate.

| System | Selected native cells | Horizon | Elapsed | Size | Peak RSS | First viewport |
|---|---:|---:|---:|---:|---:|---:|
| CH1 | 25,300 of 1,147,980 | 2 h | 499 s | 44.2 MB | 4.29 GiB | 2.71 s |
| CH2 | 7,690 of 283,876 | 1 h | 484 s | 35.7 MB | 4.24 GiB | 2.36 s |

### Full hourly road member output

The measured implementation is [114ee26](https://github.com/ofuhrer/stradacast/tree/114ee26ea495b4b48d66a41f724ee8c8fa963b42). Subsequent package changes concern the external labelled driver and evaluation. The national runs used open sky. A fresh preparation with national terrain and local obstructions did not finish within the trial allocation. The separate Rhine Valley runs include terrain and local obstructions on 10,175 samples, network `35567a79a30dc046c544a999c41e901747aecee9eb0cf6227e01150aa81e6712`.

All four runs used the damped cold start, the same epoch as the short trials and Zstandard. They stored eight road fields for each path plus quality, coordinates and metadata. No restart, weather groups or diagnostics were exported. Publication includes validation of the local files, decoding, simulation and writing. The first viewport loaded pavement temperature for the first hour, all paths and the first 1,000 samples. The projected column counts uncompressed dynamic variables only. The stored column sums actual file lengths in decimal GB. Peak resident memory was sampled through publication.

| Network | System | Hours × paths | Publication | Peak RSS | Projected | Stored | First viewport |
|---|---|---:|---:|---:|---:|---:|---:|
| National | CH1 | 33 × 176 | 48 min 43 s | 21.41 GiB | 283.54 GB | 116.22 GB | 3.91 s |
| National | CH2 | 120 × 336 | 8 h 45 min 41 s | 20.15 GiB | 1,968.34 GB | 855.77 GB | 7.55 s |
| Rhine Valley | CH1 | 33 × 176 | 2 min 8 s | 6.27 GiB | 1.54 GB | 0.54 GB | 2.40 s |
| Rhine Valley | CH2 | 120 × 336 | 7 min 11 s | 10.46 GiB | 10.67 GB | 4.15 GB | 0.46 s |

All six publications passed a separate full integrity read. This added 6 min 2 s for the national CH1 member run and 2 h 16 min 41 s for CH2 on shared storage. The [measurement records](evidence/balanced-2.json) include readback times, native cell counts, variable size estimates, batch sizes and the six matched windows.

**Both national runtime targets were missed.** CH1 took 4.9 times the 10-minute target and CH2 took 17.5 times the 30-minute target. Both stayed below 128 GiB. The national blocks held up to 6,481 or 934 samples, respectively. Of the 128 worker slots, 111 went to computation, 16 to compression and one to coordination. Averaging across concurrent sections and summing over batches, simulation accounted for 2,488 s and 27,868 s. These are elapsed stage estimates with overlapping output. They differ from CPU time. At the measured simulation cost, even eliminating serialization entirely would still miss both targets.

For a national map the compact profile projects 1.30 GB for CH1 and 4.73 GB for CH2 before compression, excluding fixed data. These are estimates from 21 bytes per sample and time. The short compact trials above do not establish full-horizon compact timings. All sites still require the full ensemble simulation.

### Reproducing the Balanced workload

Use [scale.toml](../examples/scale.toml) on a large volume. Put one complete raw cycle, including grid constants, in the weather directory. Use separate directories for each system. Configure those paths before running. For the regional trial replace the geography section with the one in [regional.toml](../examples/regional.toml) and explicitly set `exposure = "surface"`. Keep the execution and output sections from scale.toml so both systems run their full horizons. Preparation and downloads are separate.

```sh
plan=examples/scale.toml
uv run --locked stradacast prepare --config "$plan"
uv run --locked stradacast benchmark --config "$plan" --model ch1 --init-time 2026-12-18T06:00Z
uv run --locked stradacast inspect --config "$plan" --verify
```

Repeat for ch2 with its own path. The recorded timings use `Forecast.run` inside Python. The CLI benchmark additionally reports disk allocation, which can differ from the sum of file lengths. The run manifest contains local input paths and hashes. Keep a copy with the exact inputs for replay. For the short compact trials, select only the corresponding lead files, set `execution.hours` to 2 or 1 and `output.profile` to compact.

All measurements and reproduction plans below this section use earlier software. Check out the original revision before using those plans.

## Historical national results at a glance

The [terrain-aware runs](#terrain-aware-first-and-repeat-runs) cover the complete paved road selection in Switzerland and Liechtenstein. The model calculates one forecast per sample along a road vector. The map can join the sample number to the static road network and retrieve only the chunks visible in a viewport.

| Measurement | ICON-CH1-EPS | ICON-CH2-EPS |
|---|---:|---:|
| Hourly endpoints × members × scenarios | 33 × 11 × 4 | 120 × 21 × 4 |
| Earlier gzip repeat | 55 min 8 s | 4 h 59 min 33 s |
| [64 cores, Zstandard](#revised-national-runs) | 27 min 31 s | 2 h 10 min 58 s |
| [128 cores, Zstandard](#national-runs-on-128-cores) | 11 min 19 s | 45 min 55 s |
| Time saved vs. 64-core Zstandard run | 58.9% | 64.9% |
| 128 cores after standalone validation | [**9 min 19 s**](#national-runs-on-128-cores) | [**29 min 50 s**](#national-ch2-with-overlapping-writes) |
| Standalone validation | 2 min 25 s | 5 min 10 s |
| Validation and forecast combined | 11 min 44 s | 35 min 0 s |
| Target | 10 min | 30 min |
| Full directory on 128 cores, including restart | 102.15 GB | 710.66 GB |
| Seven road fields, group coordinates and quality | 19.50 GB | 142.19 GB |
| State and condition arrays alone | 0.559 GB | 3.507 GB |
| Restart file alone | 7.27 GB | 13.88 GB |

The size rows overlap. Only the full directory includes all provenance. State and conditions are included in the seven-field subtotal. The shared 721 MB network, input files, preceding restart and temporary files are outside these sizes. All measurements refer to a single winter cycle and use decimal GB.

The [128-core trials](#national-runs-on-128-cores) without deliberate warm-up missed the targets by 79 s and 955 s. Each system met its target in one warmed trial. The CH2 repeat used a newer build and two hardware threads per core. These results do not establish cold-cache or routine performance. The checksum lists for both models matched the 64-core Zstandard runs. These results cover the complete hourly member output, including the restart. The seven-field default uses a subset of these arrays.

For a map of state and condition flags, [the two-hour chunk experiment](#shorter-time-chunks-for-a-map) reduced CH2 transfers for an initial viewport from 27.93 MB to 2.81 MB without altering the codes. The trial used one scenario. Large multi-scenario archives need not be sent to the browser.

## Initial open-sky trials

[CH1 evidence](evidence/open-ch1.json) covers all 1,877,618 road samples and 33 hourly forecasts from 18 December 2026 at 06 UTC. It includes all 11 members, four scenarios and 15,342 masked tunnel or covered samples. [CH2 evidence](evidence/open-ch2.json) covers the same samples and initialization, 21 members and 120 hourly forecasts. Each of the 122 arrays holds values along the road network. The static network is separate. Atmospheric variables shared across scenarios appear once.

| Storage component | CH1, GB | CH2, GB |
|---|---:|---:|
| Seven road fields with group coordinates and metadata | 20.350 | 150.231 |
| Shared quality data | 0.013 | 0.013 |
| Other road variables | 53.154 | 391.622 |
| Weather | 26.066 | 237.663 |
| Final restart | 7.270 | 13.879 |
| Manifest and checksums | 0.009 | 0.015 |
| **Full output directory** | **106.862** | **793.424** |

File lengths in decimal GB. The seven-field groups plus quality total 20.36 GB for CH1 and 150.24 GB for CH2. These are subtotals of the full runs. A separate road-only publication has its own manifest and checksum list. Surface temperature alone accounts for 9.86 and 67.50 GB respectively. State and condition arrays across all four scenarios occupy 0.746 and 6.480 GB. See [storage choices](storage.md) for input costs, optional restarts and the regional comparison.

### Timing and readback

**Both full trials missed their timing targets.** The publication clock runs from CLI invocation until the new version becomes current. Timestamps have one-second resolution. External CLI wall time also includes a disk allocation survey. The Python clock starts after imports. Maximum process RSS was 13.81 GB for CH1 and 37.35 GB for CH2.

| Measurement | CH1, s | CH2, s |
|---|---:|---:|
| Target | 600 | 1,800 |
| **Invocation to publication** | **6,975** | **28,091** |
| External CLI wall time | 7,073 | 28,251 |
| Python elapsed time | 6,898.2 | 27,996.9 |
| ↳ Validation including matching restart | 257.8 | 656.1 |
| ↳ Decoding | 71.5 | 234.2 |
| ↳ Downscaling | 289.5 | 1,292.5 |
| ↳ Simulation | 1,023.2 | 5,799.7 |
| ↳ Selection, no ensemble reductions requested | 0.6 | 1.3 |
| ↳ Serialization | 1,334.0 | 7,530.4 |
| ↳ Remaining API time including finalization and checksums | 3,921.7 | 12,482.8 |

The initial build did not have a separate timer for final checksums. The last row is a subtraction and includes other uninstrumented work. Simulation alone exceeded the target. The [new writer](storage.md#checking-compressed-output) hashes aligned compressed chunks during serialization. Timings across these versions include different work in this stage.

A separate Python process verified the input inventory, restart compatibility, output schema, member ordering and checksum-list digest. For CH1, selecting by sample coordinates in the Rhine valley took 4.97 seconds for 10,143 samples, including 44 masked. This selection uses sample midpoints in the national network. A separately prepared regional network can differ at the boundary. Opening the arrays and checking coordinates took 0.17 seconds. Reading natural-scenario surface temperature and state for all members touched 11 spatial chunks and took 0.182, 0.100 and 0.099 seconds for the first, next and repeated first frame. The repeated values were identical and a single supported point's complete time series took 0.097 seconds. For CH2, the same selection took 4.32 seconds and opening arrays took 0.32 seconds. The three frames touched 22 spatial blocks and took 0.795, 0.610 and 0.580 seconds. Retrieving the complete point trajectory took 0.255 seconds. These are server-side reads on shared storage. Browser and network costs are separate.

## A national map of state and condition codes

A second Linux CH1 invocation at revision `f0e3390` used the same network, initialization, preceding restart, 11 members, 33 hourly steps, four scenarios and block sizes. It read a [previously validated cell cache](storage.md#measured-national-input-storage) with network requests disabled. The following keys replace their counterparts in the benchmark plan. Keep the original output interval, chunk sizes, restart input and other settings.

```toml
[weather]
loader = "ogd"
cache = "cells"
path = "data/selected-weather"

[output]
path = "data/condition-map"
variables = ["state", "conditions"]
products = "members"
checkpoint = false
```

The committed directory occupied **770,127,475 bytes** by file length. This includes 755.92 MB of road groups, 13.22 MB of quality data and 0.99 MB of provenance. The [independent comparison](evidence/open-ch1.json) verified both listings and each selected file against the corresponding digest. It matched all 7,307 decompressed chunks and 39 metadata files to the full publication. State and condition masks still describe individual members. A client can count the fraction of members indicating ice, but cannot recover pavement temperature from these codes.

The external invocation took 1,814.94 seconds, including startup and the allocation survey. This run used different inputs on disk and a different writer, produced fewer variables and omitted the final restart. It does not measure the effect of one change or satisfy the full timing test. The old 7.27 GB restart was still an input. A client reading a published snapshot needs only its forecast and corresponding geometry.

## Reproduction

The first build used the source and solver at public revision `e2b1c3d` with CPython 3.12.13 on x86-64 Linux, 64 physical AMD EPYC 7713 cores, a 98,304 MiB application budget and shared storage. The filesystem cache state was uncontrolled. This was the first invocation for this horizon. Geographic preparation, data acquisition and the preceding cycle were outside the timer. A previous-cycle cold start supplies a compatible restart but does not establish realistic initial stores.

Generate plans in the current checkout. The commands below assume an empty trial directory, already staged GRIB2 files and the installed CLI. Running the full workloads requires substantial space. Never run a download for an expired cycle expecting that the original files are still available.

```sh
mkdir -p trial
python tools/benchmark_plan.py ch1 open 2026-12-18 --seed > trial/seed.toml
python tools/benchmark_plan.py ch1 open 2026-12-18 > trial/run.toml
stradacast prepare --config trial/run.toml
stradacast benchmark --config trial/seed.toml --model ch1 --init-time 2026-12-18T03:00Z
stradacast benchmark --config trial/run.toml --model ch1 --init-time 2026-12-18T06:00Z
python tools/storage_breakdown.py trial/data/open-ch1-run
```

Under `trial/data`, place the preceding-cycle files in `ch1-2026121803` and the full cycle in `ch1-2026121806`, including the horizontal constants for each. For CH2 use `ch2` throughout, the 00 UTC seed, six hours of preceding weather and 120 forecast hours. Select `surface` instead of `open` in both plans to prepare the terrain-aware case. Rebuild its restart. Keep separate trial directories for separate dates.

Each plan uses a 60-second solver step. The two prescribed actions are a 10 g/m² application at 09 UTC and removal of 80% of snow at 16 UTC for the scenarios that include those actions. They are synthetic treatments. Compare hashes of the sorted input file names, byte counts and SHA256 values, plus the network version and the solver version before interpreting differences. The two trial plans set the same material and treatment parameters to preserve restart compatibility.

## Browser access to the national output

The [CH1 Chrome trial](evidence/viewport-ch1.json) used the same 10,143 samples as the server check. The map used two fields, state and condition flags, with all 11 natural-scenario members. Each frame contained 223,146 codes. The browser assembled the values by row number in the national network and checked the mask against the selected geometry. Python independently computed the SHA256 of the two arrays concatenated in sample and member order. Both frames and the repeated frame matched.

Preparing the geographic subset from the national GeoParquet file on Linux took 11.23 seconds, outside the browser timer. The subset retains the original global row numbers alongside the stable sample IDs. The Zarr chunks were copied without re-encoding. The local server exposed only the necessary chunks and array metadata, the geographic subset and a test page. Running the trial on a Mac over localhost measures decoding and local retrieval. It excludes map rendering, wide-area network latency and application startup.

| Browser step | Chrome transfer bytes | Requests | Time, ms |
|---|---:|---:|---:|
| Sample geometry, member IDs and array metadata | 828,796 | 5 | 35.1 |
| First frame | 3,455,423 | 22 | 42.4 |
| Next hour in the same chunks | 0 | 22 | 41.4 |
| Repeat first hour | 0 | 22 | 41.3 |

The browser still decompresses and gathers cached data. Each first-frame request reads a complete spatial and temporal chunk, including points outside the viewport. The 22 requests cover 11 blocks for each of two variables. The trial demonstrates one possible downstream spatial index. A browser does not have to deserialize the national GeoParquet file to display a regional map.

To reproduce, run the following from the repository root, with the full national forecast prepared as above. The staging directory must be new. The browser test requires the locked prototype environment, Node.js and a local Chrome installation.

```sh
mkdir -p .work
root=trial/data/open-ch1-run
python benchmarks/prototype/viewport.py stage trial/data/national-open "$root/$(cat "$root/CURRENT")" .work/viewport
cd benchmarks/prototype
npm ci
npm run bundle
uv run --locked python viewport.py read ../../.work/viewport
```

## Preparing the national terrain network

The [preparation trial](evidence/terrain-metrics.json) separated raster acquisition, calculation of horizon angles and the two subsequent network preparations. The input was the national road selection, partitioned into 8,362 groups of 2 km. The trial staged the latest available tiles in a conservative envelope for each group. The 74,079 unique raster files occupied 513.15 GB. The initial catalogue lookup, road extraction and previous 96-tile pilot were outside these clocks.

| Stage | Seconds | Scope |
|---|---:|---|
| Raster acquisition | 19,849.7 | 73,983 new files plus verification of 96 existing files with the source checksums |
| Compute and cache horizon angles | 1,806.5 | Eight worker processes, through the last returned group |
| First offline preparation | 4,871.7 | Build the surface network from the staged cache and save versioned files |
| Repeat offline preparation | 4,771.6 | Repeat with the same cache and verify the existing version |

This staged workflow used a separate script to distribute independent horizon calculations across processes before calling the public preparation code. Both offline preparations disabled acquisition and produced the same network identity. Both checked the planned source hashes, sample positions and elevations against the open-sky network. The repeat reuses cached angles but still reads the raster files to establish their hashes. The [portable network](storage.md#moving-a-prepared-network-to-a-laptop) avoids that step during routine forecasts.

## Coverage of terrain and local obstructions

The [prepared surface network](evidence/portable-terrain.json) has 1,862,276 supported samples and 15,342 masked samples. Among supported samples, 124,470 have at least one missing terrain value and 6,038 have at least one missing local surface value. The union is 126,914 (6.81%). The categories overlap. Read `quality/terrain_incomplete` and `quality/local_incomplete` alongside the forecast. A missing ray sample neither masks the entire road nor proves the horizon is unobstructed. The algorithm uses the maximum available positive angle in each of 24 sectors, with zero where no positive angle is available.

The median sky-view factor for supported samples was 0.800. At 26,919 locations (1.45%) it was below 0.05. To investigate, the [raster consistency check](evidence/sky-check.json) sampled 128 supported rows from each side of this exploratory threshold, using pandas `sample` with random state 184. It compared the two source rasters at the road coordinates with the elevation from the road vector. The ground elevation agreed within 3 m for 127 of the 128 low-sky locations. The surface raster was over 10 m higher than the road at 119 of them, compared with 5 in the comparison sample.

A surface far above the road is consistent with overhanging vegetation or other structures. This test does not identify individual obstructions. A static surface treated as opaque may overstate shading under a sparse or seasonally changing canopy. The comparison is a check on input geometry and cannot validate the radiation or road temperature forecasts.

### Shorter time chunks for a map

The [CH2 browser trial](evidence/viewport-ch2.json) used the same 10,143 road samples and both codes across 21 members. Selecting and preparing the geographic subset took 7.11 seconds on Linux. On the Mac the browser fetched 828,812 bytes during setup. Each original CH2 chunk held 24 hourly forecasts, although a single frame needed just one. For the [layout comparison](evidence/viewport-chunks.json), the trial repacked only the first two hourly slots from the staged blocks. It preserved the original array dimensions, global row numbers, gzip level and all member IDs. Every browser frame matched the original Python digest.

| Model | Samples × hours per chunk | First-frame bytes | Requests | First frame, ms | Next hour, ms |
|---|---:|---:|---:|---:|---:|
| CH1 | 16,384 × 6 | 3,455,423 | 22 | 42.4 | 41.4 |
| CH1 | 16,384 × 2 | 1,532,263 | 22 | 21.9 | 18.8 |
| CH1 | 2,048 × 2 | 1,505,833 | 166 | 76.1 | 44.3 |
| CH2 | 8,192 × 24 | 27,925,298 | 44 | 280.2 | 253.8 |
| CH2 | 8,192 × 2 | 2,814,757 | 44 | 36.0 | 34.6 |
| CH2 | 2,048 × 2 | 2,718,544 | 166 | 77.6 | 55.2 |

Shortening time chunks to two hours cut the first CH2 frame transfer by about 90%. Smaller spatial chunks saved little extra and increased the number of requests. All adjacent frames used the HTTP cache. The comparison covers one viewport, one cycle and a single trial per layout on localhost. Repacking two frames cannot establish total archive size, throughput or performance across chunk boundaries.

To rerun the layout trial, append `--chunks 16384 2` to the CH1 browser command. For a staged CH2 viewport use `--chunks 8192 2`. Both can use `--chunks 2048 2`. In a forecast plan, use `output.block_times = 2` to request two output slots per chunk. Smaller time chunks increase the number of files over a complete horizon.

## Costs outside the national forecast clock

[Acquisition and reduction measurements](evidence/acquisition-reductions.json) cover two different workloads. The timed national invocations start with complete local GRIB files and publish members without ensemble summaries.

| Linux acquisition, 18 December 2026 at 06 UTC | CH1 | CH2 |
|---|---:|---:|
| Forecast assets, excluding the grid | 1,188 | 4,320 |
| Forecast assets, GB | 14.969 | 25.613 |
| Catalogue, downloads and per-asset checks, s | 157.5 | 465.5 |
| Subsequent full GRIB inventory, s | 124 | 349 |

These staging trials used a separate four-worker downloader on shared storage. The two jobs overlapped in time. Timings start after the grid file was obtained. Each lead included catalogue discovery, transfer, per-file message checks and SHA256. Workers within a lead could overlap. The subsequent inventory ran serially and verified 6,538 and 45,364 messages including grid constants. The timed forecast still validates its input. These numbers do not characterize the sequential OGD cell-cache loader.

### Ensemble statistics on the Mac

The [regional network](pilot.md) used the 17 December 2026 12 UTC cycle, 10,175 samples, 44 masked, four scenarios, all members and two hourly endpoints. The Apple M1 trial used six solver threads, 512 samples per batch and two times per chunk. It read previously staged GRIBs and published the seven road variables with both member trajectories and default summaries. It disabled checkpoint writing. To repeat, start from the regional example and set `output.profile = "road"`, `output.products = "both"` and `output.checkpoint = false`.

| Regional measurement | CH1 | CH2 |
|---|---:|---:|
| Forecast API including summary output, s | 18.93 | 19.89 |
| Time inside ensemble summaries, s | 9.51 | 9.70 |
| Summary calls | 80 | 80 |

The summary timer used the monotonic performance counter around each call to `stradacast.products.summarize`. That time is included in selection and statistics and in the API time. Independent readback compared every supported nine-class probability with member counts, with absolute tolerance 5 × 10⁻⁸. Masked probabilities were missing. The maximum discrepancy between the stored surface temperature mean and the mean of stored member values was below 7 × 10⁻⁷ °C in both runs.

## Terrain-aware first and repeat runs

Each model used one allocation on x86-64 Linux with 64 physical AMD EPYC 7713 cores, a 98,304 MiB application budget, local GRIB inputs on shared storage and a preceding-cycle restart. The surface network and forcing were fixed for each pair. The same node ran the two invocations sequentially, with no operating system cache flush. The first run may already have benefited from warm filesystem caches. Both include all members, four scenarios, hourly values and the full profile. Use the [reproduction commands](#reproduction) with surface exposure and invoke the forecast benchmark twice, keeping the original seed.

The seed build was `f0e3390`. The forecast build was `c39f776` with the same column-2 physics. It includes earlier filtering of unused fields, sequential checkpoint writing and hashing of compressed chunks during serialization. The open-sky trial used different code, exposure and machine allocations. These measurements do not isolate the effect of any single change.

### CH1 surface results

[First and repeat evidence](evidence/surface-ch1.json) includes the two output listing digests, input inventory hash, stage times, readback, thread counts, block sizes, memory and storage. Both invocations exceeded the 10-minute target. The restart digests matched. The readback matched the first two map frames and a repeat of the first frame for temperature and state on the same 10,143-sample viewport. These checks cover the full final checkpoint and selected forecast values. They do not compare every forecast value.

The original CH1 comparison script reused a report filename and failed after both forecasts committed. The corrected check read both immutable output versions again and passed. The table uses the original publication times and the corrected readback reports.

| Measurement | First | Repeat |
|---|---:|---:|
| Invocation to publication, s | 3,520.0 | 3,308.0 |
| External CLI wall time, s | 3,613.0 | 3,400.9 |
| Python elapsed time, s | 3,458.8 | 3,261.2 |
| Validation, s | 189.3 | 197.9 |
| Decode, s | 104.6 | 158.4 |
| Downscaling, s | 266.4 | 229.6 |
| Simulation, s | 772.1 | 671.2 |
| Road products, s | 533.6 | 482.6 |
| Weather products, s | 204.6 | 217.4 |
| Quality, s | 3.2 | 1.6 |
| Selection, s | 1.1 | 0.3 |
| Serialization, s | 1,341.8 | 1,267.3 |
| Final integrity pass, s | 9.3 | 10.7 |
| Other Python time, s | 32.9 | 24.2 |
| Peak resident memory, GB | 11.79 | 13.16 |

The repeat used **112.02 GB** by file length. The seven road fields with group coordinates and quality accounted for 20.46 GB. Within those fields, state and condition arrays alone accounted for 0.776 GB. The final restart used 7.27 GB.

### CH2 surface results

[First and repeat evidence](evidence/surface-ch2.json) includes the two output listing digests, input inventory hash, stage times, readback, thread counts, block sizes, memory and storage. Both invocations exceeded the 30-minute target. The restart digests matched. The readback matched the first two map frames and a repeat of the first frame for temperature and state on the same 10,143-sample viewport. These checks cover the full final checkpoint and selected forecast values. They do not compare every forecast value.

| Measurement | First | Repeat |
|---|---:|---:|
| Invocation to publication, s | 17,954.0 | 17,973.0 |
| External CLI wall time, s | 18,103.0 | 18,117.0 |
| Python elapsed time, s | 17,892.6 | 17,930.5 |
| Validation, s | 288.0 | 315.1 |
| Decode, s | 125.8 | 133.5 |
| Downscaling, s | 1,250.0 | 1,250.1 |
| Simulation, s | 4,255.5 | 4,270.8 |
| Road products, s | 3,077.4 | 3,074.5 |
| Weather products, s | 1,180.7 | 1,182.4 |
| Quality, s | 1.4 | 1.2 |
| Selection, s | 0.6 | 0.5 |
| Serialization, s | 7,661.3 | 7,650.2 |
| Final integrity pass, s | 15.3 | 15.7 |
| Other Python time, s | 36.7 | 36.4 |
| Peak resident memory, GB | 33.07 | 33.84 |

The repeat used **810.04 GB** by file length. The seven road fields with group coordinates and quality accounted for 149.34 GB. Within those fields, state and condition arrays alone accounted for 6.818 GB. The final restart used 13.88 GB.

## Compression comparison

Use `compression = "zstd"` under `[output]` if the reader supports Zstandard. Both Zstandard and the default gzip use level 1. The original surface and open-sky trials used gzip. The revised national runs used Zstandard. Selecting fewer variables has a much larger effect on storage than switching codecs in these trials.

### Writing national forecast blocks

The [Linux trial](evidence/codec-linux.json) copied the first two spatial blocks of each terrain-aware repeat through both writers. Every block included the full time axis, ensemble, four scenarios and all 122 fields. Each pair of writes used the same in-memory data. Gzip ran first for block one and Zstandard first for block two.

| Forecast | Road samples | Gzip write | Zstandard write | Gzip size | Zstandard size |
|---|---:|---:|---:|---:|---:|
| CH1 | 32,768 | 21.59 s | 10.28 s | 1,797 MB | 1,724 MB |
| CH2 | 16,384 | 61.52 s | 16.76 s | 5,544 MB | 5,202 MB |

Write time includes array creation and inline chunk hashing. The size is the sum of file lengths in the checksum listing, in decimal MB. The trial excludes simulation, source reads, restart and final integrity checks from the write timer. It verifies each listed file and compares the SHA-256 of every decoded field with the input. The first two blocks represent a geographically limited sample. These timings cannot establish a new national runtime.

To repeat with an existing forecast and an empty workspace on the target filesystem, run the following from the project root. The writer removes both temporary copies when done.

```sh
mkdir -p trial/scratch
python tools/writer_trial.py trial/data/surface-ch1-run trial/scratch --blocks 2
python tools/writer_trial.py trial/data/surface-ch2-run trial/scratch --blocks 2
```

### Regional forecast and browser checks

The [Apple M1 trial](evidence/codec-mac.json) ran ten hours of the same CH1 cycle from a cold start on 10,175 regional road samples. It used six threads, all members and scenarios, hourly output, 1,024 samples and six times per chunk. Across four runs the gzip serialization times were 4.02 and 4.03 seconds. Zstandard took 1.99 and 2.00 seconds. This stage includes writing the restart. All 139 arrays including coordinates and the restart file matched after decoding. Overall API times varied from 10.94 to 21.58 seconds.

Using the [open-sky browser setup](#browser-access-to-the-national-output), Chrome read the same 10,143 road samples and both state and condition codes at two consecutive hours. The table shows transfers after setup for the first frame. All eight tests matched the Python reference digests.

| Forecast | Samples × hours per chunk | Gzip | Zstandard |
|---|---:|---:|---:|
| CH1 | 16,384 × 6 | 3.46 MB | 2.60 MB |
| CH1 | 16,384 × 2 | 1.53 MB | 1.14 MB |
| CH2 | 8,192 × 24 | 27.93 MB | 15.06 MB |
| CH2 | 8,192 × 2 | 2.81 MB | 1.90 MB |

For CH2, append `--chunks 8192 2 --compression zstd` to the staged viewport read command. Substitute the row and hour counts above and `--compression gzip` to repeat the other cases. Zstandard reduced transfer size in every case. Browser setup took longer, and only the 24-hour CH2 case showed a faster first frame on localhost. Test the target browser and network before choosing a layout.

## Full-horizon block trials

On 32 physical Linux cores, reusing weather across scenarios and changing the in-memory field layout reduced the mean time for computation and hashing by **25.8% for CH1** and **27.9% for CH2** in this sample. Each measurement covers one spatial batch with the complete forecast horizon. It excludes validation, input decoding, file writes and publication. The national timing results above remain the evidence for both runtime targets.

| Configuration | CH1, 8,192 road samples | CH2, 4,096 road samples |
|---|---:|---:|
| Original | 8.90 and 8.73 s | 29.43 and 29.74 s |
| Shared weather and revised product calculation | 7.50 and 7.34 s | 24.99 and 25.33 s |
| Also group each field by time within the native trajectory | 6.55 and 6.55 s | 21.31 and 21.37 s |

[Recorded timings and digests](evidence/block-trial.json) follow the execution order. The driver ran the three variants in table order, then reversed that order in the same process. The starting point was [5809d4b](https://github.com/ofuhrer/stradacast/tree/5809d4b). All six executions per model gave identical SHA-256 hashes for each of the 122 fields at storage precision and for the double-precision restart array. The Rust solver checks the same physical limits before storing a row. Hourly products reuse the endpoints. Wind diagnostics are calculated after selecting or interpolating the components. Custom models still receive separate simulation calls for each scenario.

After the three-way comparison, the final implementation moved scenario setup into a helper to keep the orchestration independent of model internals. A separate Linux run with the [block trial tool](../tools/block_trial.py) confirmed all 122 field digests and the restart on both models. It took 7.16 s for CH1 and 22.58 s for CH2. These confirmation runs are separate from the paired timings above.

### Sampling and reproduction

The input was the 18 December 2026 06 UTC terrain-aware experiment with preceding-cycle restarts, all members, four scenarios and maintenance actions. The sample comprises 16 contiguous strips evenly spaced in the latitude-sorted network. CH1 included 160 bridge and 69 masked samples. CH2 included 80 bridge and 33 masked samples. The trial used the projected weather for the same grid and road mapping, with the mapping checked against the restart contract. Spatial sampling limits how well these numbers describe other road and weather conditions.

From the [national plans](#reproduction), prepare the surface networks and seeds and retain weather inputs. Run the commands below from a source checkout with its own matching native extension installed. The helper uses the configured loader, checks the restart and outputs digests without publishing forecast arrays. For comparison with an older checkout, copy the helper into its tools directory.

```sh
python tools/benchmark_plan.py ch1 surface 2026-12-18 > trial/surface-ch1-run.toml
python tools/benchmark_plan.py ch2 surface 2026-12-18 > trial/surface-ch2-run.toml
python tools/block_trial.py --config trial/surface-ch1-run.toml --model ch1 \
  --init-time 2026-12-18T06:00Z --width 512 --threads 32
python tools/block_trial.py --config trial/surface-ch2-run.toml --model ch2 \
  --init-time 2026-12-18T06:00Z --width 256 --threads 32
```

### Regional Mac check

On the Apple M1 the same cycle drove 10 hours on the 10,175-sample regional network with all 11 members, four scenarios, a cold start, a 10 g/m² salt application at 09 UTC and a plough fraction of 0.8 at 14 UTC. Each forecast used six threads and Zstandard level 1. The full export and checkpoint were read back. The 139 decoded arrays including coordinates and the restart matched across all four runs.

| Measurement | Original | Revised |
|---|---:|---:|
| Road and weather products combined | 1.44 and 1.41 s | 0.71 and 0.71 s |
| Simulation including weather packing | 5.83 and 5.57 s | 5.85 and 6.03 s |
| Input decoding | 0.22 and 0.22 s | 7.80 and 4.27 s |
| Complete API run | 10.90 and 10.22 s | 17.35 and 13.95 s |

The first four Mac runs mapped previously extracted weather cells separately for each message. The revised runs were slower overall. Most of the difference came from the unchanged decoding stage. The test cannot establish why that stage varied or predict a speedup on another Mac.

To isolate input handling, four more runs reversed the order and loaded the same extracted weather into read-only memory buffers during validation. The resulting API times were 10.99 and 10.11 seconds for the revised code and 10.82 and 10.80 seconds for the original. All field, coordinate and restart hashes matched the earlier runs. With this input path the speed difference was small. The packaged persistent cell cache already shares one read-only file mapping across leads and members.

## Parallel chunk writes

The writer now compresses and hashes independent data chunks concurrently. Zarr still creates groups, coordinates and metadata. Each task owns one complete chunk, including fill padding at the end of a dimension. The writer omits all-fill chunks and falls back to Zarr assignment for partitions that share a chunk. The worker count is bounded by the execution thread limit and 32. A task failure aborts publication before the current pointer changes.

### Full-horizon Linux comparison

The [paired measurements](evidence/parallel-writer.json) used the same national sources as the earlier codec comparison. Each model ran on one Linux node with 32 physical cores allocated and shared storage. Both methods and both codecs received the same loaded batch, reversing the order on the second block. Each copy included all 122 fields, every member, all four scenarios and the full horizon.

| Two spatial blocks | Codec | Zarr assignment | Parallel writes | Time saved |
|---|---|---:|---:|---:|
| CH1, 32,768 samples | gzip | 21.63 s | 5.30 s | 75.5% |
| CH1, 32,768 samples | Zstandard | 10.97 s | 2.57 s | 76.6% |
| CH2, 16,384 samples | gzip | 60.45 s | 12.90 s | 78.7% |
| CH2, 16,384 samples | Zstandard | 17.08 s | 4.52 s | 73.5% |

The timer includes array creation, writing compressed chunks and inline hashing. It excludes source reads, simulation, restart, finalization, readback and cleanup. The trial checks the checksum listing, counts files, verifies each digest and compares every decoded field with the source. These are geographically limited write measurements. The national publication times and missed targets above still stand.

Use a fresh temporary directory with room for four simultaneous copies of the selected blocks. The trial removes them on exit.

```sh
mkdir -p trial/scratch
python tools/writer_trial.py trial/data/surface-ch1-run trial/scratch --blocks 2 --workers 32
python tools/writer_trial.py trial/data/surface-ch2-run trial/scratch --blocks 2 --workers 32
```

### Regional forecast and browser readback

Eight Apple Silicon runs used the same CH1 inputs from 18 December 2026 at 06 UTC, 10,175 road samples, ten hourly leads, 11 members, four scenarios and six execution threads. The reference used the same build with chunk workers disabled. Each combination ran twice in reverse order on the second pass. All 139 decoded arrays including coordinates and the final restart matched the previous regional check byte for byte.

| Codec | Mean reference serialization | Mean parallel serialization | Mean reference API call | Mean parallel API call |
|---|---:|---:|---:|---:|
| gzip | 4.11 s | 1.67 s | 14.86 s | 10.34 s |
| Zstandard | 2.11 s | 0.85 s | 11.66 s | 10.10 s |

Serialization includes restart writes in the regional trials. Other stages varied between calls. With two repetitions per combination, the API times give a local example and cannot establish a national speedup.

The [viewport test](../benchmarks/prototype/viewport.py) staged original parallel chunks for 10,172 samples in the regional bounding box, including 10,128 supported samples. Chrome read state and condition codes from the natural scenario for all members. The first hour, next hour and repeated first hour matched the Python frame digests with both codecs. No recompression was involved.

## Revised national runs

The [revised build](https://github.com/ofuhrer/stradacast/tree/a782ce94a4bd1dd7d4a988170d4eeb705152851b) reused weather across scenarios, reorganized the product calculation and wrote independent chunks in parallel. We also chose Zstandard level 1. These changes were tested together. The [earlier repeat](#terrain-aware-first-and-repeat-runs) used gzip level 1. The difference in end-to-end time cannot be attributed to a single change.

The [run records](evidence/optimized-national.json) cover one additional invocation per model, each on a separate Linux allocation with 64 physical AMD EPYC 7713 cores and a 98,304 MiB application budget. File-system caching was uncontrolled. Inputs and outputs were on shared storage. The clock starts immediately before invoking the CLI and ends when the current-version pointer is committed. The external timer also includes returning the benchmark report and exiting the process. Downloading inputs, preparing the terrain network, producing the preceding restart, the extra readback and cleanup are outside both timers.

| Measurement | CH1 | CH2 |
|---|---:|---:|
| Invocation to publication, s | 1,650.8 | 7,858.4 |
| External CLI wall time, s | 1,741.5 | 8,008.6 |
| Python elapsed time, s | 1,606.0 | 7,810.2 |
| Validation, s | 148.4 | 288.5 |
| Decode, s | 81.2 | 124.7 |
| Downscaling, s | 253.1 | 1,338.0 |
| Simulation, s | 515.4 | 3,359.2 |
| Road products, s | 316.5 | 1,424.4 |
| Weather products, s | 91.1 | 620.1 |
| Quality, s | 2.2 | 6.5 |
| Selection, s | 0.5 | 2.1 |
| Serialization, s | 170.9 | 582.9 |
| Final integrity pass, s | 9.0 | 14.6 |
| Other Python time, s | 17.7 | 49.0 |
| Peak resident memory | 14.13 GB | 37.65 GB |
| Spatial batches | 115 | 230 |
| Elapsed time relative to target | 2.75× | 4.37× |

Serialization accounted for the largest measured decrease, from 1,267 to 171 s for CH1 and from 7,650 to 583 s for CH2. Simulation was the slowest stage in both runs. Downscaling took 24 s longer for CH1 and 88 s longer for CH2. Even if writing the fields took no time, these runs would exceed the targets.

### Checks and reproduction

Use the terrain-aware network and the preceding restart for 18 December 2026 at 06 UTC. Keep the original full profile with hourly member output, all four scenarios, a one-minute physics step and a checkpoint. Under `[output]` select a fresh directory and `compression = "zstd"`. Keep the sample and time blocks at 16,384 and 6 for CH1, 8,192 and 24 for CH2. Run the [benchmark commands](#reproduction) with the corresponding model. Use `tools/storage_breakdown.py` on the committed directory to obtain the field subtotals. Those subtotals measure parts of a full run. They exclude the extra provenance a stand-alone export would need.

The input inventory, network, member identifiers, forecast groups, restart contract and final checkpoint digest matched the earlier repeat. Each run published 122 fields over all 1,877,618 road samples. Readback checked the checksum-list digest and the complete restart file. It also compared natural-scenario surface temperature and state for all members over 10,143 road samples in the first two hourly frames, repeated the first frame and read one complete trajectory. Both frame digests matched their earlier counterparts. The comparison did not inspect every output value. Each temporary forecast directory was released after readback. The measurement records and digests remain available.

## Column solver trials

The two [national measurements](#revised-national-runs) above predate this change. These trials compare release-mode Rust builds on an Apple M1 against [70f86e9](https://github.com/ofuhrer/stradacast/tree/70f86e997225dba977151a5834a69d22cab61408). They measure computational cost only.

### Single-column cost

The solver skips empty-store operations and [checks a proposed brine interval](guide/materials.md) against the original freezing equation. The [synthetic runs](evidence/column-trial.json) used a single worker, 256 road points, 11 members and eight hours of one-minute steps. The table reports median nanoseconds per member, road point and step over four native calls per build. We alternated the order of the two builds. The timer includes launching the worker pool and filling the output arrays. It excludes input preparation and result verification.

| Synthetic case | Earlier | Revised | Reduction |
|---|---:|---:|---:|
| Dry | 95.8 | 56.1 | 41.5% |
| Rain | 96.5 | 88.3 | 8.5% |
| Snow | 94.3 | 88.7 | 6.0% |
| Salt, water and ice | 545.4 | 312.3 | 42.7% |
| Mixed stores, precipitation and treatment | 387.2 | 232.7 | 39.9% |

Each comparison hashed all 32 output fields and the final 11 state values as float64 bytes. All digests matched between builds. A separate mixed case paired all 14 supported time steps with all four output frequencies. These 56 smaller checks used two hours, eight points and three members. They also matched. The [Rust tests](../native/processes.rs) exercise direct bisection and deliberately inaccurate hints on the same inputs.

To reproduce from a trusted local clone, build both releases with the same toolchain. The [comparison script](../tools/column_trial.py) loads a native library into the Python process. Supply only a binary you trust. The example uses an unused worktree directory and the same Python version in both checkouts.

```sh
git worktree add --detach .work/column-reference 70f86e997225dba977151a5834a69d22cab61408
(cd .work/column-reference && uv sync --locked && uv run --locked maturin develop --release --locked)
uv sync --locked
uv run --locked maturin develop --release --locked
uv run --locked python -m tools.column_trial .work/column-reference/src/stradacast/_core*.so
```

### Regional forecast cost

The [regional comparison](evidence/column-regional.json) used the 18 December 2026 06 UTC CH1 cycle, 10,175 road samples (44 masked), all 11 members, four scenarios and a ten-hour cold start forecast. It used six threads, hourly output, Zstandard compression, blocks of 2,048 samples and six times, and a restart file. The full profile included a salt application of 10 g/m² at 09 UTC and 80% ploughing at 14 UTC. The seven-field road profile had no actions, allowing scenarios with identical inputs to share trajectories in both builds. Compare versions within each row.

| Profile | Earlier simulation | Revised simulation | Earlier API | Revised API |
|---|---:|---:|---:|---:|
| Full with two actions | 7.19 s | 4.94 s | 9.96 s | 7.67 s |
| Seven road fields without actions | 3.60 s | 2.43 s | 5.08 s | 3.89 s |

Each figure is the arithmetic mean of four fresh processes. The paired runs alternated order. The API timer covers local loading of previously extracted weather, downscaling, simulation, products and publication. Readback followed timing. Within each profile the file checksum list, decoded arrays including coordinates (139 or 54), group attributes and restart digest matched in every run. The mean end-to-end reductions were 23.0% and 23.3%. This regional cycle was predominantly dry. National results depend on surface conditions, processor, parallelism, storage and profile.

### Full horizons on Linux

The [Linux comparison](evidence/column-linux.json) used 32 physical AMD EPYC 7713 cores. Compared with the [previous build](https://github.com/ofuhrer/stradacast/tree/70f86e997225dba977151a5834a69d22cab61408), the [revised solver](https://github.com/ofuhrer/stradacast/tree/0057adc9b1613ba923381033782e75b0a2ab9b05) reduced mean simulation time by **16.6% on CH1 and 15.0% on CH2**. Each model used one spatial batch in the [full-horizon block trial](#full-horizon-block-trials) with all native members, the previous cycle's restart, four scenarios, both maintenance actions and 122 fields.

| Model and sample size | Earlier simulation | Revised simulation | Earlier compute and hash | Revised compute and hash |
|---|---:|---:|---:|---:|
| CH1 · 8,192 points × 11 members × 33 h | 3.906 s | 3.259 s | 6.850 s | 6.058 s |
| CH2 · 4,096 points × 21 members × 120 h | 13.000 s | 11.047 s | 21.816 s | 19.955 s |

Both builds used the same Python code, predecoded inputs and hardware allocation. Each model ran in the order earlier, revised, revised, earlier. The table shows means of two measurements per build. The combined time includes downscaling, simulation, derived products, in-memory field hashing and assembling the final state. It excludes validation, decoding, forecast file writes and publication. Peak resident memory for the Python process across both models was 12.87 GiB.

Every field digest and restart digest matched across builds. The combined field digests and restart digests also matched the [earlier block records](evidence/block-trial.json). The observed combined reductions were 11.6% for CH1 and 8.5% for CH2. Some variation occurred outside the solver. For example, the first CH1 downscaling pass took 1.105 s and the other three took 0.871–0.874 s. These small trials cannot establish nationwide throughput. The last measured national times remain 27 min 31 s and 2 h 10 min 58 s.

## Parallel sections with ordered publication

On 32 physical AMD EPYC 7713 cores we compared one and four sections within the same road batch. Each section kept all native members, times and scenarios. Four sections used eight solver workers each. The writer assembled each chunk in road order and used the same compression worker limit in both cases. See the [worker settings](guide/usage.md#spatial-concurrency) and [individual measurements](evidence/ordered-writer.json).

| Model | Road samples | Members × hours | One section | Four sections | Mean time saved |
|---|---:|---:|---:|---:|---:|
| CH1 | 8,192 | 11 × 33 | 7.156 s | 5.641 s | 21.2% |
| CH2 | 4,096 | 21 × 120 | 18.776 s | 15.061 s | 19.8% |

These are means of two runs per setting on the same [16 strips](#full-horizon-block-trials). Each model ran with one, four, four and one section in that order. Input validation and decoding preceded the timer. Timing began with the decoded batch and ended after publishing the local version pointer. It included downscaling, integration, products, Zstandard writes, the checkpoint and checksums. The first CH1 pass spent 1.30 s in downscaling and the last spent 0.92 s. With only two runs per setting, treat the reductions as indicative. Neither model ran over the entire network in this trial.

After publication we verified each listed file and decoded all 122 fields. All field and final-state digests matched the earlier [compute and hash trial](evidence/column-linux.json). The complete file listing digest also matched between section counts for each model. Listed files, including restart data, occupied 466 MB for CH1 and 1.57 GB for CH2. The temporary publications were discarded after verification. Peak resident memory across both models was 17.75 GiB. Individual RSS entries are cumulative process peaks.

The Apple M1 used six solver workers over 10,175 samples in the same [regional case](#regional-forecast-cost). The earlier single-section code and the revised three-section code took 6.15 and 5.91 s on average for the full profile with actions, and 3.35 and 3.30 s for the road profile without actions. The timer included local loading. All eight runs matched their profile's arrays, attributes, checkpoint and file listing. The smaller differences on the Mac do not justify automatically splitting small workloads.

The timed builds preceded three changes outside the measured computation. The final implementation also reports the planned section count, assigns leftover solver workers when the division is uneven and handles empty ensemble summaries without changing warning filters. Both trials used evenly divisible budgets and member output. The Linux build used the source digests listed in the record over the parent revision. Output metadata and file listings exclude the run-specific manifest from their own checksums.

### Reproduce the publication check

Use the same surface plans and cycle as the full-horizon block trial, with hourly members, checkpointing, Zstandard compression and a 60-second step. Use spatial and temporal chunk sizes of 8,192 and 6 for CH1, 4,096 and 24 for CH2. Retain the two actions, four scenarios and compatible restart. The following commands use a temporary directory inside the configured output directory. The production pointer stays untouched.

```sh
for sections in 1 4 4 1; do
  python -m tools.block_trial --config trial/surface-ch1-run.toml --model ch1 \
    --init-time 2026-12-18T06:00Z --width 512 --threads 32 --spatial-workers "$sections" --publish
done
```

For CH2 substitute the CH2 plan, `--model ch2` and `--width 256`. The helper validates and decodes inputs on each invocation. The recorded trial reused decoded inputs within each model. Compare `digest`, `state` and `files_sha256` before interpreting elapsed times.

### Worker counts on one server

On a dual-socket, 128-core Linux node the fastest tested configuration used 128 workers and four sections for CH1, 128 workers and eight sections for CH2. At those settings publication took 37.4% and 52.7% less time respectively than at 32 workers with four sections on the same machine. These results apply to the sampled batches only.

| Worker budget | Road sections | CH1, 8,192 samples (s) | CH2, 4,096 samples (s) |
|---:|---:|---:|---:|
| 32 | 4 | 5.502 | 13.302 |
| 64 | 4 | 3.995 | 9.022 |
| 128 | 4 | 3.446 | 7.083 |
| 128 | 8 | 3.588 | 6.296 |
| 128 | 16 | 4.259 | 6.683 |
| 64 | 8 | 4.004 | 8.523 |

The [individual times and mean stage costs](evidence/ordered-scaling.json) come from [ab02766](https://github.com/ofuhrer/stradacast/tree/ab02766b5719ba306354e5e66b44a5a3b3195c2a). The driver selected one hardware thread on every physical core before importing the forecast package. All cases used the same CPU affinity and a fixed 128-core allocation. The worker budget changed within that allocation. The driver ran the rows in table order and then reversed the order. Each cell reports the mean of the two measurements. Reproduce with the preceding commands, varying both thread and section counts. Use the same section count for all batches only when reproducing a particular row.

The timer again covers one decoded batch through publication. Each of the 24 runs matched the earlier 32-core reference on stored bytes, file checksums, decoded field digests and restart values. Peak resident memory for the process was 19.76 GiB. Validation, decoding, shared storage conditions and the number of spatial batches all matter to a national forecast. See the [full-network trials](#national-runs-on-128-cores) for end-to-end timings.

## National runs on 128 cores

The [parallel implementation](https://github.com/ofuhrer/stradacast/tree/c58446bc957f7340559c7d71ea8e1860e468bc9f) published CH1 in **11 min 19 s** and CH2 in **45 min 55 s**, exceeding their targets by 79 s and 955 s respectively. That saved 58.9% and 64.9% against the [64-core Zstandard runs](#revised-national-runs). The solver, scheduling and worker count changed together. The [controlled batch trials](#worker-counts-on-one-server) separate some of these effects.

Each [recorded invocation](evidence/parallel-national.json) used one dual-socket AMD EPYC 7713 Linux server, one thread per physical core, a 98,304 MiB application memory budget and shared storage. The first invocation for each model had no deliberate warm-up. We could not control the filesystem cache. For the separate CH1 repeat, we first ran `validate` in another process on the same node. This took 145.3 s outside the forecast timer. The repeat ran its own complete validation and GRIB decoding. It took **9 min 19 s**, 41 s under the CH1 target. The main differences were startup and input validation. Differences between allocations can also affect elapsed time.

| Measurement | CH1 | CH1 after validation | CH2 |
|---|---:|---:|---:|
| Invocation to publication, s | 678.8 | 559.2 | 2,754.8 |
| External CLI time, s | 726.8 | 611.1 | 2,844.9 |
| Python elapsed, s | 633.3 | 558.0 | 2,709.8 |
| Validation, s | 107.2 | 24.7 | 284.8 |
| Decoding, s | 52.5 | 50.9 | 125.0 |
| Downscaling, s | 59.2 | 62.3 | 198.8 |
| Simulation, s | 204.3 | 204.2 | 1,306.8 |
| Road products, s | 45.7 | 47.1 | 140.2 |
| Weather products, s | 27.2 | 28.4 | 91.7 |
| Quality, s | 0.6 | 0.6 | 1.3 |
| Selection, s | 0.3 | 0.3 | 0.5 |
| Section coordination and other batch time, s | 35.9 | 38.2 | 160.2 |
| Serialization, s | 84.5 | 87.6 | 364.2 |
| Integrity, s | 7.6 | 6.3 | 16.0 |
| Other Python time, s | 8.3 | 7.6 | 20.3 |
| Peak resident memory, GB | 15.97 | 14.77 | 30.35 |
| Elapsed time relative to target | 1.13 | 0.93 | 1.53 |

The forecast timer runs from CLI invocation to publication of the current version, with one-second resolution on the commit time. The external CLI timer includes the subsequent disk survey. The warmed CH1 command returned after 10 min 11 s including the survey. The Python timer excludes interpreter startup and imports. For overlapping section work, each stage reports the mean across concurrent sections summed over batches. Coordination is the remaining batch time after subtracting those means and ordered writes. It includes scheduling and uneven completion across sections.

CH2 needs to save another 955 s to reach 30 minutes. Even removing all 410 s of validation and decoding would leave a 545 s gap at this pace. Simulation accounted for 1,307 s and serialization for 364 s. A faster input path alone cannot close the gap.

### Output checks

We compared all 77,844 CH1 and 130,483 CH2 entries in the published checksum lists with the earlier 64-core Zstandard records. Every path and digest matched, including 77,698 and 130,337 stored chunks respectively. A separate process rehashed each restart, checked the input inventory and reopened the natural scenario. It read surface temperature and state for all members at 10,143 road samples for the first two hours, repeated the first hour and checked one complete trajectory. The frame digests matched the reference. Output checks and removal of the temporary forecasts followed timing. The comparison used the writer's chunk hashes without rereading every chunk.

### Reproduce the parallel trials

Prepare the [terrain-aware network and preceding forecasts](#terrain-aware-first-and-repeat-runs) for the 18 December 2026 06 UTC cycle. Retain the original seed directories and raw GRIB files in the trial directory. Set CPU affinity to one logical thread per physical core. The [plan generator](../tools/benchmark_plan.py) selects four concurrent sections for CH1 and eight for CH2. It keeps all members, four scenarios, standard physics with one-minute steps, full hourly output, Zstandard level 1 and a restart. CH1 uses 115 batches of up to 16,384 samples, CH2 uses 230 of up to 8,192.

```sh
for model in ch1 ch2
do
  plan="trial/surface-$model-parallel.toml"
  python tools/benchmark_plan.py "$model" surface 2026-12-18 --parallel-128 > "$plan"
  stradacast benchmark --config "$plan" --model "$model" --init-time 2026-12-18T06:00Z
done
```

To reproduce the CH1 repeat, run the same command with `validate` in place of `benchmark`, then run `benchmark` in a fresh process with the same configuration. Set a fresh output path per trial. Paths are part of the configuration digest.

## When a plough pass encounters no snow

Preventive salting and winter maintenance can differ only in their plough passes when their traffic, salt schedules and incoming states match. The native executor checks each sample and member against the previous full-precision trajectory. If the snow store is exactly zero before every differing pass, multiplying that store by the ploughed fraction removes zero mass. Applying this test in chronological order preserves the same state through each pass. New precipitation enters after ploughing. This allows the next scenario to reuse both the outputs and the final state.

The check runs within one section and cycle, after the writer has consumed the preceding output. Masked samples are recomputed. If a pass falls between saved endpoints, or the incoming states differ, the executor integrates the trajectories separately. Each scenario retains its own name, variables and restart position.

### Full-horizon batch results

In the [paired Linux trials](evidence/maintenance-trial.json), the executor reused 87,717 of 90,112 CH1 trajectories and 83,800 of 86,016 CH2 trajectories for the second treatment scenario. These fractions depend on the snowfall, the treatment time and the restart. They describe one pass on 18 December 2026 at 16 UTC. A pass during widespread snow cover may save very little.

| Model | Workers | Sections | Reuse | Simulation, s | Decoded batch through publication, s |
|---|---:|---:|---|---:|---:|
| CH1 | 128 | 4 | Off | 0.930 | 3.566 |
| CH1 | 128 | 4 | On | 0.711 | 3.322 |
| CH1 | 256 | 4 | On | 0.559 | 3.254 |
| CH1 | 256 | 8 | On | 0.534 | 3.146 |
| CH2 | 128 | 8 | Off | 2.783 | 6.407 |
| CH2 | 128 | 8 | On | 2.135 | 5.784 |
| CH2 | 256 | 8 | On | 1.677 | 5.193 |
| CH2 | 256 | 16 | On | 1.650 | 5.700 |

With identical worker and section counts, reuse reduced mean simulation time by 23.6% for CH1 and 23.3% for CH2. The corresponding reductions through publication were 6.8% and 9.7%. Allowing two hardware threads per core reduced CH2 time through publication to 5.193 seconds with eight sections. Sixteen sections reduced simulation time slightly but increased total time.

These are means from two runs per setting in table order and reverse order for each model. We used the [same decoded strips and temporary publication](#parallel-sections-with-ordered-publication), full native ensembles, four scenarios, 8,192 CH1 samples and 4,096 CH2 samples. All runs used the same 128 physical AMD EPYC 7713 cores. The driver set CPU affinity to one or both hardware threads per core before each trial. For the control it passed `recycle_output=False` to `bind_scenarios` in the same build. All 122 decoded fields, restart values, file checksums and stored byte counts matched the [previous trial](evidence/ordered-writer.json) for each system. These batch timers exclude initial validation and decoding. The [national timings above](#national-runs-on-128-cores) predate this change.

### Regional comparison on Apple Silicon

On the M1, four runs per build used the [ten-hour regional forecast](#regional-forecast-cost), both actions, six workers, three sections and the full output profile. The driver alternated the order of the two builds across pairs. Mean simulation time decreased from 3.835 to 2.922 s. Mean time for the complete Python forecast decreased from 6.072 to 5.198 s. All 139 arrays including coordinates, group attributes, restart values and file checksums matched the [previous implementation](https://github.com/ofuhrer/stradacast/tree/a66b52fac2b1ad074d0ab89b7eec069ea4b65909).

## Overlapping computation with output

A [three-batch prototype](evidence/overlap-prototype.json) exercised the full CH2 forecast horizon on 24,576 road samples from 16 evenly spaced strips. The terrain, restart, actions, one-minute step and output fields followed the [128-core experiment](#national-runs-on-128-cores). All trials used both hardware threads per core on one AMD EPYC 7713 server, eight spatial sections, 8,192 samples per batch, 24 hourly endpoints per time chunk and Zstandard level 1.

| Scheduling | Solver worker limit | Compression worker limit | Mean time to publish three batches |
|---|---:|---:|---:|
| Sequential | 256 | 32 | 23.052 s |
| Sequential | 256 | 64 | 21.996 s |
| Overlap | 223 | 32 | 20.629 s |
| Overlap | 239 | 16 | 21.188 s |

The timer started with decoded inputs and included output creation, all three batches, the restart and publication. We ran the rows in order and then reversed the order in the same process. Peak resident memory reached 52.48 GiB across the eight trials. Every checksum list and restart digest matched. Independent reads of winter maintenance surface temperature and snow matched for all samples, members and times.

With 32 compression workers the overlapping prototype saved 10.5% on average. It reserved one additional worker to coordinate writes and kept at most one group in flight. The prototype waited for the preventive salting group before reusing its buffer. The packaged implementation checks the actual scenario order and waits at the point of reuse. The [configuration guide](guide/usage.md#spatial-concurrency) explains how to enable it. Overlap is off by default.

## National CH2 with overlapping writes

The [updated build](https://github.com/ofuhrer/stradacast/tree/be28871d3b7d707aabbdd3ed6434a5b72e868d30) published the complete CH2 forecast in **29 min 50 s**, about ten seconds below the 30-minute target. This is one measurement on a warmed filesystem cache. The standalone validation and the forecast together took **35 minutes** through publication. An application starting from unvalidated files should allow for the uncertainty in startup and input costs.

The [run record](evidence/overlap-national.json) covers 1,877,618 terrain-aware road samples, 21 members, 120 hourly endpoints, all four scenarios and the restart. We used a single dual-socket AMD EPYC 7713 server with 128 physical cores, 256 hardware threads and shared storage. The application memory budget was 98,304 MiB. Eight road sections shared 223 compute workers. A coordinator managed 32 compression workers. The 230 batches each contained up to 8,192 road samples with 24 hours per time chunk.

| Measurement | Seconds |
|---|---:|
| Standalone validation before timing | 309.7 |
| **Forecast invocation to publication** | **1,790.4** |
| Forecast command including the subsequent disk survey | 1,880.2 |
| Python elapsed | 1,789.7 |
| Validation within the forecast | 70.6 |
| Decoding | 91.6 |
| Downscaling | 221.0 |
| Simulation | 857.4 |
| Road products | 173.9 |
| Weather products | 93.3 |
| Quality and selection | 2.1 |
| Foreground serialization and waits | 132.0 |
| Section coordination and other batch time | 114.9 |
| Final integrity pass | 15.7 |
| Other Python time | 17.1 |

As in the [128-core comparison](#national-runs-on-128-cores), the publication timestamp has one-second resolution. The benchmark command returned after 31 min 20 s because it also surveyed disk allocation. Peak resident memory reached 63.82 GB. The 710.66 GB temporary forecast was released after verification. The driver read local GRIB files for both invocations. The timed command checked them again and decoded the 7,690 native cells used by the roads. No predecoded cell bundle was used.

All 130,483 checksum entries matched the earlier Zstandard runs, including 130,337 chunks. A separate process rehashed the restart, compared the input and output inventories and read the same two map frames and full point trajectory. The 35.0% reduction from 45 min 55 s includes the combined effects of cache conditions, hardware threading, reuse of unchanged maintenance trajectories, fewer GRIB reads and overlapping writes. The margin is small and road snow cover affects the reuse rate.

### Reproduce the CH2 repeat

Prepare the original terrain-aware CH2 network, preceding restart and local GRIB files in the trial directory. Give the process access to both threads of all 128 cores. Run the two commands as separate processes on the same server. The forecast clock starts immediately before the benchmark command and ends when the new version becomes current.

```sh
plan=trial/surface-ch2-overlap.toml
python tools/benchmark_plan.py ch2 surface 2026-12-18 --overlap-256 > "$plan"
stradacast validate --config "$plan" --model ch2 --init-time 2026-12-18T06:00Z
stradacast benchmark --config "$plan" --model ch2 --init-time 2026-12-18T06:00Z
```

The plan reproduces the measured settings with a new output path. Its configuration digest therefore differs from the recorded one.
