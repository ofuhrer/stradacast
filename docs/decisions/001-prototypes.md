# Numerical core and dynamic storage

17 December 2026 · Accepted for implementation · ARCH-01, ARCH-03, PERF-03

Measured on an eight-core arm64 Mac with 16 GB RAM. See [workload definitions](../../benchmarks/WORKLOADS.md), [solver data](../../benchmarks/prototype/results/solver.json) and [browser data](../../benchmarks/prototype/results/browser.json). From the repository root, with uv, Cargo, npm and Chrome installed, run

```sh
mkdir -p .work
cd benchmarks/prototype
uv sync --frozen --python 3.12
cargo build --release --locked
uv run --frozen python numerics.py
npm ci
npm run bundle
uv run --frozen python browser.py
```

## Use Rust with PyO3 behind the Python API

| Engine | 1 / 4 / 8 threads, million updates/s | First call at 8, ms | Process peak at 8, MiB | Empty dispatch at 8, µs |
|---|---:|---:|---:|---:|
| Numba | 75.9 / 276.4 / 372.8 | 487 | 128 | 55.8 |
| Rust | 72.4 / 259.1 / 397.9 | 15 | 34 | 4.4 |

Each process timed the first call separately and took the median of seven subsequent calls. The first call includes Numba JIT. The Rust shared library took 6.8 s to build in the initial release build. The prototype uses ctypes, so remeasure the final PyO3 interface. Nine final fields matched exactly, including split runs. Residual maxima were 1.26 × 10⁻⁸ J/m² and 2.0 × 10⁻¹⁴ kg/m².

Warm throughput alone gives a mixed verdict. Rust wins on process memory, time to first result and packing small jobs into a threaded service. Maintaining a second toolchain and native wheels is the tradeoff. Implement one production solver. A batch takes independent contiguous columns, time-ordered forcing, parameters and previous states and returns updated states and diagnostics. A future accelerator can implement that same contract without owning I/O or ensemble semantics.

At 850,000 points, four scenarios and one minute steps, 74.052 and 514.08 billion updates imply about 186 and 1,292 seconds at the measured eight-thread Rust rate, or 199 and 1,379 for Numba. These are arithmetic projections of the simplified kernel on this Mac. Full forcing, richer physics and I/O are absent. Revisit threading, vectorization and timestep after the Linux benchmark.

## Use Zarr v3 for forecasts and GeoParquet for static geometry

Chrome 159, three fresh contexts per cold query, medians below. Times exclude the common geometry load. The map reads 128 consecutive samples spanning two partitions at hour 6. The next hour reuses those partitions. The point reads 48 hours across 12 partitions. Each partition stores four hours × 256 sites, all requested members and two interleaved floats. Summary contains the two means. Parquet uses Snappy, Zarr uses gzip level 1. The comparison measures these viable browser stacks together with their codecs. It does not isolate a format effect.

| Data | Write s | MB | Map / repeat / next ms | Point ms | Map / point bytes | Cold HTTP requests map / point | Point heap growth MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Members Parquet | .194 | 11.84 | 5.8 / 2.5 / 2.3 | 19.0 | 179001 / 871716 | 2 / 12 | 8.21 |
| Members Zarr | .350 | 7.88 | 11.3 / 3.5 / 3.9 | 17.3 | 118766 / 580212 | 3 / 13 | 6.80 |
| Summary Parquet | .061 | 1.23 | 2.8 / 1.5 / 1.2 | 10.1 | 13387 / 81559 | 2 / 12 | 1.21 |
| Summary Zarr | .101 | .69 | 10.6 / 2.5 / 2.9 | 18.2 | 8459 / 48132 | 3 / 13 | .79 |

Resource Timing reports transfer sizes including estimated response overhead. Sampled JavaScript heap growth excludes some native buffers. Warm requests transferred zero bytes. Both stacks joined all geometry IDs and reproduced the ordered float32 SHA-256 and fraction of member-hours with temperature ≤ 0 °C and film > 0.05 mm at sample 291 (239/1008). A single point still overfetches 256 sites.

Parquet was faster to write and gave faster map reads. Zarr reduced member bytes by a third, supported direct static reads, and maps to independently addressable labelled arrays. Choose Zarr given the full-member requirement and national output scale. Keep geometry in GeoParquet. Test independent variable selection, metadata consolidation, sharding, compression throughput and small point queries again on the production schema. Revisit this choice if the file count or compression cost prevents national acceptance. Neither prototype required a query service.
