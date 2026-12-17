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

[Recorded results](evidence/horizons.jsonl) include 6,538 CH1 messages for 33 hourly endpoints and 45,364 CH2 messages for 120 endpoints. Each test compares a four-thread ensemble with a separate single-thread control. All 110 exported weather and scenario variables for member zero agreed exactly for both systems. Full-horizon live data availability, real weather accuracy and national timing remain untested.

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
