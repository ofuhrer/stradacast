# Sevelen–Vaduz pilot

Use [rhine.toml](../examples/rhine.toml). The pilot used 17 December 2026 12 UTC, +1 and +2 hours. The full ensembles were run independently with four scenarios, 60 s solver steps, 15-minute output, member data, statistics, diagnostics and a joint reduction. The directory loader used the OGD files in the [audit](decisions/002-forcing.md). The short horizon tests the pipeline only. No treatment was scheduled, so preventive and maintenance cases have no applied salt or ploughing.

Source: Federal Office of Topography swisstopo, swissTLM3D 2026-02, swissBOUNDARIES3D 2026-01, swissALTI3D and swissSURFACE3D Raster. The road filter uses hard surfaced road classes and vehicle-accessible 2 m paths, omits explicitly non-drivable features and excludes unknown pavement from the paved count. The [national inventory](evidence/network.json) used `uv run python tools/national.py .work/geo` on this edition. It covers 112,482.8 km of source centreline. Each source feature starts a new 100 m interval and retains its shorter tail. The 1,877,618 samples include 15,342 unsupported samples. At the pilot schema's 391 bytes per site-member-hour for meteorology plus four conditional road outputs without diagnostics, payloads alone would be 266.50 GB and 1,850.05 GB. Those figures exclude metadata, checkpoints and compression. No measured national runtime follows from this sizing.

The smaller rectangle includes 52 clipped features totalling 4,160.980575 m. The 74 sample weights conserve that length to better than 1 µm. Municipal polygon joins yield 64 Swiss and 10 Liechtenstein sample points. Two Swiss and one Liechtenstein samples represent bridges. One covered Swiss sample is masked. No missing pixels occurred on the sampled rays. Sample sky-view factors ranged from 0.124 to 0.983. These are finite-range estimates using 24 azimuths, terrain to 3 km and surface obstacles to 200 m. More distant Alpine screening remains unresolved. Two CH1 cells and one CH2 cell contributed forcing. A separate one-hour CH2 control used 80 pressure, temperature and humidity levels and 81 interfaces.

Chrome independently opened GeoParquet and the natural-scenario Zarr groups. It verified IDs, means, the cold-and-wet fraction, 584 supported sample-times and eight masked sample-times per model. See [browser results](evidence/browser-pilot.json) and [test runner](../benchmarks/prototype/production.py). The synthetic [disjoint and overlapping cases](../tests/test_products.py) separately verify nontrivial joint probabilities. This small rectangle does not substitute for the larger R or national N workloads.

## Regional workload R

The timing tables below use revision `8d0ad1e`. The browser and synthetic horizon checks were rerun with [forcing version 2](decisions/002-forcing.md).

The bounding box in examples/regional.toml encloses the LV95 test rectangle after conversion to WGS84. It includes small margins. Preparation on Apple Silicon took 374.27 s with 525,320,192 bytes peak process RSS, reusing the vector cache and obtaining raster inputs as needed. The 6,791 clipped features contributed 623,189.79 m and 10,175 samples. These included 258 bridge, 33 covered and 11 tunnel samples. The latter two groups were masked. Terrain rays were incomplete at 313 sites and local surface rays at 14. Retain these quality fields near the border.

Two hours from 17 December 2026 at 12 UTC, all members, four scenarios, hourly output, no treatment actions, standard cold start and local cached files. Elapsed time is the CLI benchmark's internal timer through publication, excluding Python startup and the subsequent allocated-byte scan. Values below are single trials with different spatial and temporal layouts. They cannot isolate threading speedup.

| Model | Threads | Spatial × time block | Seconds | Peak RSS MB | Allocated MB |
|---|---:|---:|---:|---:|---:|
| CH1 | 6 | 512 × 2 | 11.74 | 295.2 | 70.6 |
| CH1 | 1 | 1024 × 1 | 21.26 | 310.0 | 70.2 |
| CH2 | 6 | 512 × 2 | 12.57 | 391.9 | 128.2 |
| CH2 | 1 | 1024 × 1 | 19.32 | 373.2 | 127.8 |

[CH1 results](evidence/ch1-regional.json) and [CH2 results](evidence/ch2-regional.json) include digests. Save the benchmark JSON for each layout, then run `python tools/compare_runs.py first.json second.json`. All 129 arrays per model had equal values, including NaN locations, and restart SHA-256 digests matched. The maximum positive direct beam adjustments were 1.180 and 1.344 W/m². Adding this field changes the projected four-scenario member payload from 391 to 395 bytes per sample-member-hour, roughly 269 GB for CH1 or 1.87 TB for CH2. These tests preceded the memory spill optimization. Neither horizon nor national acceptance has been demonstrated.

## Full-horizon synthetic checks

Run `python -m tools.horizons` at the repository root in the project environment. A one-point GRIB fixture on a 16-cell synthetic grid exercises all native leads, four scenarios and local loading. The first two hours use the tutorial fixture. Subsequent air temperatures and cumulative radiation means hold at their second-hour values. Precipitation totals continue accumulating. Member identity and output coverage are under test. The weather patterns are artificial.

[Recorded results](evidence/horizons.jsonl) include 6,538 CH1 messages for 33 hourly endpoints and 45,364 CH2 messages for 120 endpoints. Each test compares a four-thread ensemble with a separate single-thread control. All 110 exported weather and scenario variables for member zero agreed exactly for both systems. The synthetic test does not assess real weather accuracy or national timing.

## Instrumented regional replay

After the integrity and resource planning changes, the same region prepared from the local cache in 40.301 s. Both six-thread runs used 512 points per batch. All 10,175 samples were retained and both checkpoint hashes were identical to the first runs. Testing shared the Mac with other processes. The stage timers are disjoint. The remainder includes diagnosis, array construction, checkpoint handling, checksum computation, manifest publication and other overhead. The [machine-readable record](evidence/stages.json) includes bytes, memory and effective settings.

| Elapsed seconds | Validation and hashes | GRIB decode | Downscaling | Simulation | Selection | Zarr writes | Remainder | Total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CH1 | 3.367 | 1.083 | 0.214 | 1.626 | 0.026 | 3.812 | 3.099 | 13.226 |
| CH2 | 2.862 | 0.947 | 0.277 | 3.190 | 0.028 | 4.989 | 3.705 | 15.997 |

These were member-only replays. No remote acquisition or summary reductions ran in this trial. Zarr writes alone took longer than physical integration for both systems. These relative costs need retesting on longer trajectories and a larger network.

## Graubünden road selection

Run `python tools/selection.py .work/geo` using the cached 2026-02 road network and 2026-01 administrative boundaries. Combining GR with the four road classes in the [selection record](evidence/selection.json) and a minimum sample elevation of 1,000 m returned 984 samples on 413 distinct roads. Of these, 835 samples supported forecasts. Filtering again to 25 source IDs reproduced all 60 corresponding rows, including portal flags. The 74.81 km total is weighted by selected intervals. Elevation filtering uses their midpoints. No terrain rays or weather inputs are required to reproduce this selection.

## Crossings at different heights

The [crossing audit](evidence/crossings.json) checks the regional network and two 2 h member runs from source revision `b75a1fc`. Reproduce with `python tools/crossings.py "$NETWORK_VERSION" "$CH1_RUN" "$CH2_RUN"` using immutable paths. These checks assume the pilot geometry, unique clipped road IDs, standard materials and four exported member scenarios. Source geometry and elevations come from swisstopo. Weather comes from MeteoSwiss.

Of 62 pairs of intersecting road interiors, 28 included a bridge, 32 a covered structure and two a tunnel. Use the interval containing the crossing according to distance along each road. Merely choosing the closest sample centre can pick a short neighbouring interval. In all 28 bridge cases the deck sample was higher and had a different sky-view factor. The median elevation difference was 6.99 m and the range was 4.60–10.11 m. These are differences between sample centres up to 46.93 m from an intersection. They do not measure engineering clearance at the crossing itself.

Both systems retained all 44 unsupported samples with explicit tunnel or covered reasons. Across the four scenarios, 3,872 CH1 and 7,392 CH2 masked sample-member-hours carried state 0 and unavailable surface temperatures. Every supported sample-member-hour had a finite surface temperature and a known state. This checks geometry and masking independently of skill.

## Road selections on Apple Silicon

The [Mac measurements](evidence/mac-subsets.json) used the same first ten hours of the 18 December 2026 06 UTC CH1 ensemble for three selections, on a 16 GiB M1 with six solver threads. All 11 members and four scenarios were run with column-2, cold initialization, hourly output and no treatment events. Road samples used 100 m maximum intervals. The table includes masked samples in the counts and excludes checkpoint output. The source was swissTLM3D 2026-02 with open sky. The timing excludes terrain and local obstacle shadows.

| Selection | Sampled km | Samples | Masked | Native cells | Forecast s | Output MB | Peak RSS GiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| High roads in GR | 74.8 | 984 | 149 | 128 | 3.06 | 2.98 | 0.71 |
| Motorways | 3,196.4 | 35,194 | 4,066 | 1,956 | 34.54 | 67.57 | 2.02 |
| Motorways and expressways | 3,735.2 | 41,424 | 5,817 | 2,432 | 40.03 | 78.74 | 2.22 |

Lengths sum the selected interval weights, including distinct carriageways. The GR filter keeps motorway, expressway, 8 m and 10 m classes at sampled elevations of 1,000–5,000 m. For each selection the network was prepared twice with cached vectors. Its version matched on repeat. Each selection used a fresh Python process. Peak memory covers preparation, forecast and readback. Times are single API calls including validation and serialization. The runs used a local loader with a pre-extracted national ICON cell set, per-asset hashes and the original grid constants. They exclude network transfers and preprocessing of the source files. Bytes sum file lengths in each forecast directory. The recorded reader times cover access to a first 512-row slice and one point trajectory in an already opened group.

Use [motorways.toml](../examples/motorways.toml) to run the same road selection and product with the built-in OGD cell cache. Run prepare, then validate with the desired model and cycle before timing a forecast. The OGD cache format and initial acquisition times differ from this staged input experiment. Add `"Autostrasse"` to `geography.categories` for the third selection. Prepare again after changing geography.

## Full regional CH1 horizon with real forecasts

[CH1 result](evidence/region-ch1.json) for 18 December 2026 at 06 UTC, using revision 82e9fcd and the surface-exposure network from [regional.toml](../examples/regional.toml). The local directory had 1,189 OGD files totalling 15.006 GB. The standard cold-start run used all 11 members, four scenarios without treatment actions and every hourly endpoint from +1 through +33. Output used the full member profile, 1,024 rows and 24 times per block with a checkpoint. Linux x86-64, eight physical cores, 24 GiB planning budget and shared filesystem. Ensemble elapsed time was 403.57 s in the API. Timing includes input validation and publication. Acquisition, geography and inspection are separate. Process peak RSS in the control section is cumulative after the ensemble.

The separate control matched member zero in all 110 dynamic variables and agreed on all 12 quality fields. Maximum final control state difference was zero. All 44 masked samples had unknown state and missing surface temperature throughout. All 10,131 supported samples had defined state and finite temperature. This checks trajectory alignment on one cycle. It cannot verify observed road conditions.

The [storage breakdown](evidence/region-ch1-storage.json) counts 461.17 MB of files. The seven road fields and their coordinates occupied 57.70 MB, quality 0.08 MB, additional road variables 219.94 MB, weather 143.52 MB, checkpoint 39.40 MB and provenance 0.53 MB. These are components of the original run. A separate, smaller export can have different metadata sizes.

## Full regional CH2 horizon with real forecasts

The [CH2 run](evidence/region-ch2.json) used the same 18 December 2026 06 UTC initialization, 10,175 road samples, revision, machine class, physics, scenarios and output settings as the regional CH1 test. CH2 ran independently using its own 4,321 source assets and 41 native cells, from +1 through +120 hours with all 21 members. It did not borrow the shorter product's early hours. A separate control run matched the full run's member zero on all 110 dynamic variables and the 12 common quality fields. Its final model state matched exactly. All 44 masked samples remained unknown and all other surface temperatures were finite.

Wall time inside the ensemble API was 1,796.75 s. Decoding accounted for 653.37 s, downscaling 8.97 s, simulation 113.69 s and Zarr serialization 44.12 s. The remainder includes validation and hashing, product construction, checkpoint handling, integrity checks and publication. This trial scanned full GRIB assets on a shared filesystem. No network acquisition time is included. The control ran in the same process and took 559.63 s.

The [storage breakdown](evidence/region-ch2-storage.json) counts 3,327.81 MB of files. The seven road variables and coordinates used 592.26 MB, quality 0.08 MB, other road variables 1,688.65 MB, weather 970.17 MB, restart 75.21 MB and provenance 1.44 MB. None of these timings or sizes extrapolate directly to a national run.

## Selecting road fields before classification

The [paired Mac trial](evidence/road-products.json) used the 10,175-sample terrain-aware CH1 case, 18 December 2026 at 06 UTC, with the first ten hours, four scenarios and 11 members. Each of five spatial batches passed the same raw simulation result to both implementations per scenario. The order alternated across batches and scenarios. The timer includes constructing and masking road products. Equality checks ran outside the timer. The earlier code computed every road diagnostic and filtered them later. The current implementation prepares only requested fields and any inputs needed for joint events.

| Export | Before, s | After, s | Matched fields including quality |
|---|---:|---:|---:|
| State and conditions | 1.696 | 0.247 | 20 |
| Seven road fields | 1.688 | 0.442 | 40 |
| Full standard | 1.715 | 1.020 | 122 |

All selected road arrays were identical before storage rounding. Separate compute-only runs with the earlier and current implementation produced identical field hashes in storage precision. These measurements apply to the road product stage in this single case. They do not measure end-to-end speedup.

## Masking native road samples

The native solver checks that every emitted value is finite. On the forecast path, the executor can use that guarantee and mask unsupported rows directly in each new scenario buffer. Releasing the scenario’s output views before starting the next scenario also reduces peak memory. Direct callers of `classify` and custom models keep the full missing-value checks and control of their input buffers. The restart is separate from the masked fields.

The [paired Mac runs](evidence/road-masking.json) used the same 10,175-sample regional CH1 case with 44 masked samples. Each run covered ten hourly endpoints, 11 members and four scenarios from 18 December 2026 at 06 UTC. We used six threads, 2,048-sample batches, six-hour time chunks, Zstandard and a checkpoint. Each profile ran in four fresh processes, first the [previous implementation](https://github.com/ofuhrer/stradacast/tree/ce0bbd8ff8b21ac10f82ed623e8ef6f1c075737d) then the revised one, then the same pair in reverse order. Peak memory is the process high-water mark through publication in decimal MB.

| Export | Road products before, s | Road products after, s | Mean time saved in this stage | Peak MB before | Peak MB after |
|---|---:|---:|---:|---:|---:|
| Full | 0.487, 0.489 | 0.284, 0.286 | 41.6% | 564, 620 | 505, 503 |
| Seven road fields | 0.238, 0.241 | 0.142, 0.141 | 41.0% | 500, 502 | 439, 439 |
| State and conditions | 0.159, 0.159 | 0.104, 0.113 | 31.5% | 493, 494 | 435, 435 |

Readback verified every entry in each checksum list. The lists, all stored data and coordinate arrays (139, 54 and 34 respectively), and restart digests matched within each profile. All 12 runs shared one restart digest.

The complete forecast timings were mixed. The full runs took 8.46 and 8.42 s before the change and 8.18 and 13.18 s after it. Decoding in the slowest run took 5.25 s compared with 0.22 to 0.25 s in the other three. The [national timings](national.md#revised-national-runs) predate this change. The regional measurements establish a reduction in the road product stage only.

## Sharing identical scenarios

With no treatment and a cold start, the three scenarios with traffic have the same native inputs. Salt alone usually leaves two matching scenarios. A prior treatment can make the incoming states different even when the new schedule is empty. The executor checks every spatial batch and cycle, including spin-up. The build tested here shared a native calculation across consecutive scenarios with the same traffic setting, identical step-by-step actions and identical incoming states. The [current model](guide/usage.md) also checks whether ploughing would remove any snow at each affected road sample and member. The scenario names, member arrays, summaries, joint events and checkpoint positions remain separate. Custom models always receive one call per scenario.

The [16 Mac runs](evidence/scenario-sharing.json) use the same regional setup and reversed order as the preceding test. We compared [da0fe9f](https://github.com/ofuhrer/stradacast/tree/da0fe9fe4ab202075da8e7121664220b6466acc2) with scenario sharing. The salt action adds 10 g/m² at 09 UTC on 18 December 2026. The plough action removes 80% of snow at 14 UTC. The time columns below show the simulation stage in seconds for both repetitions.

| Export | Actions | Integrations per batch after sharing | Before, s | After, s | Change in mean time |
|---|---|---:|---:|---:|---:|
| Full | None | 2 | 6.116, 5.902 | 3.086, 3.164 | −48.0% |
| Full | Salt | 3 | 5.577, 5.775 | 4.281, 4.415 | −23.4% |
| Full | Salt and plough | 4 | 6.002, 6.132 | 6.218, 6.141 | +1.9% |
| Seven road fields | None | 2 | 6.673, 6.742 | 3.263, 3.610 | −48.8% |

All cases began with four separate integrations in the reference build. The joint salt and plough case had no sharing opportunity. Both revised simulation times in that case exceeded both baseline times. Two repetitions are insufficient to distinguish overhead from run-to-run variation. The national benchmark also includes both actions, so the no-action savings cannot be applied to it.

Within each case, the complete checksum listings, restart digests, group attributes and decoded arrays matched. The full runs included 139 arrays counting coordinates and the seven-field runs included 54. The latter took 8.23 and 8.25 s through the forecast API before sharing, 4.70 and 5.13 s after. Input decoding varied substantially in the full runs. The recorded stage times include that variation.

The trials used Zstandard. In a separate gzip test, two runs with identical decoded values had different timestamp bytes in coordinate headers. The writer now clears those timestamps for plain gzip headers before storing and hashing each chunk. [Regression tests](../tests/test_chunk_writer.py) cover timestamp normalization. [End-to-end checks](../tests/test_workflow.py) compare shared and independent calculations, including member selection, summaries, events, spin-up and treated restarts.
