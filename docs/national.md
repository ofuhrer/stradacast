# National forecast trials

These engineering trials measure the cost of publishing forecasts. They contain no comparison with observations. An open-sky run omits terrain and building shadows and cannot establish performance or skill for the terrain-aware configuration.

## Initial open-sky trial

[CH1 evidence](evidence/open-ch1.json) covers all 1,877,618 road samples and 33 hourly forecasts from 18 December 2026 at 06 UTC. It includes all 11 members, four scenarios and 15,342 masked tunnel or covered samples. Each of the 122 arrays holds values along the road network. The static network is separate. Atmospheric variables shared across scenarios appear once.

| CH1 storage component | File lengths, decimal GB |
|---|---:|
| Seven road fields with group coordinates and metadata | 20.350 |
| Shared quality data | 0.013 |
| Other road variables | 53.154 |
| Weather | 26.066 |
| Final restart | 7.270 |
| Manifest and checksums | 0.009 |
| **Full output directory** | **106.862** |

The seven-field groups plus quality total 20.36 GB. This is a subtotal of the full run. A separate road-only publication also has its own manifest and checksum list. Surface temperature alone accounts for 9.86 GB and water for 5.58 GB. Across all scenarios, the state and condition arrays occupy 368 and 378 MB. See [storage choices](storage.md) for input costs, optional restarts and the regional comparison.

### Timing and readback

The full trial took **6,975 seconds** from invocation to publication of the local CURRENT pointer. This exceeds the CH1 target of 600 seconds. The timestamps have one-second resolution. External CLI time including the post-publication disk allocation survey was 7,073 seconds. The Python clock recorded 6,898 seconds after imports. Maximum resident memory was 13.81 GB.

| Python stage | Seconds |
|---|---:|
| Validation including matching restart | 257.8 |
| Decoding | 71.5 |
| Downscaling | 289.5 |
| Simulation | 1,023.2 |
| Selection, no ensemble reductions requested | 0.6 |
| Serialization | 1,334.0 |
| Remaining API time including finalization and checksums | 3,921.7 |

The initial build did not have a separate timer for final checksums. The last row is a subtraction and includes other uninstrumented work. Simulation alone exceeded the target. The [new writer](storage.md#checking-compressed-output) hashes aligned compressed chunks during serialization. Timings across these versions include different work in this stage.

A separate Python process verified the input inventory, restart compatibility, output schema, member ordering and checksum-list digest. Selecting by sample coordinates in the Rhine valley took 4.97 seconds for 10,143 samples, including 44 masked. This selection uses sample midpoints in the national network. A separately prepared regional network can differ at the boundary. Opening the arrays and checking coordinates took 0.17 seconds. Reading natural-scenario surface temperature and state for all members touched 11 spatial chunks and took 0.182, 0.100 and 0.099 seconds for the first, next and repeated first frame. The repeated values were identical and a single supported point's complete time series took 0.097 seconds. These are server-side reads on shared storage. Browser and network costs are separate.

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

## Coverage of terrain and local obstructions

The [prepared surface network](evidence/portable-terrain.json) has 1,862,276 supported samples and 15,342 masked samples. Among supported samples, 124,470 have at least one missing terrain value and 6,038 have at least one missing local surface value. The union is 126,914 (6.81%). The categories overlap. Read `quality/terrain_incomplete` and `quality/local_incomplete` alongside the forecast. A missing ray sample neither masks the entire road nor proves the horizon is unobstructed. The algorithm uses the maximum available positive angle in each of 24 sectors, with zero where no positive angle is available.

The median sky-view factor for supported samples was 0.800. At 26,919 locations (1.45%) it was below 0.05. To investigate, the [raster consistency check](evidence/sky-check.json) sampled 128 supported rows from each side of this exploratory threshold, using pandas `sample` with random state 184. It compared the two source rasters at the road coordinates with the elevation from the road vector. The ground elevation agreed within 3 m for 127 of the 128 low-sky locations. The surface raster was over 10 m higher than the road at 119 of them, compared with 5 in the comparison sample.

A surface far above the road is consistent with overhanging vegetation or other structures. This test does not identify individual obstructions. A static surface treated as opaque may overstate shading under a sparse or seasonally changing canopy. The comparison is a check on input geometry and cannot validate the radiation or road temperature forecasts.
