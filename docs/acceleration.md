# Balanced acceleration trials

**The tuned runs reduced national publication time by 46% for CH1 and 44% for CH2. Both missed the targets.** These are single open-sky trials on one 128-core Linux server with two AMD EPYC 7713 processors. The measurements cover the full 18 December 2026 06 UTC forecast on 1,877,618 ordered road samples. Both use a damped cold start, a fixed 1 January 2026 draw epoch, all 16 physical draws, all native members and hourly member output. Road spacing is nominally 100 m. No geographic subsampling, statistical substitution, physics changes or coarser timesteps were used.

| System | Hours × paths | 2.0 publication | Candidate | Speedup | Target | Remaining factor | Candidate peak RSS | Stored |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CH1 | 33 × 176 | 48 min 43 s | 26 min 32 s | 1.84× | 10 min | 2.65× | 25.31 GiB | 116.22 GB |
| CH2 | 120 × 336 | 8 h 45 min 41 s | 4 h 56 min 4 s | 1.78× | 30 min | 9.87× | 20.69 GiB | 855.77 GB |

The [historical 2.0 publication trials](national.md#full-hourly-road-member-output) used 128 worker slots and four spatial sections. The candidate used both hardware threads per core, eight sections, 223 compute slots, 32 compression slots and one coordinator. This is the combined effect of software and execution settings. The 96 GiB working budget, 16 GiB forcing allowance, block sizes, selected native cells, eight road fields, quality arrays and Zstandard compression stayed fixed. Neither trial wrote a restart file. Peak RSS increased from 21.41 GiB for CH1 and 20.15 GiB for CH2.

Publication runs from Forecast.run through validation of staged inputs, decoding, computation and writing. Shared storage and cache state can affect these times. There is no network download in this measurement. The first viewport and the full integrity check are separate. The input cycle and exposure assumptions limit generalization to other seasons, terrain-aware runs, analysis restarts or other hardware.

Both candidate publications passed a complete integrity read. This added 5 min 56 s for CH1 and 2 h 18 min for CH2. A separate first-hour pavement-temperature read across all paths for 1,000 samples took 4.45 s and 8.13 s respectively. The sizes include metadata. Total byte counts differed from the historical runs by one byte for CH1 and zero for CH2. File size is not an equivalence test.

The [measurement records](evidence/acceleration.json) include wall times, memory, stage estimates and paired digests. National runs and paired windows used source `dc8a901`. The final implementation differs from the timed code only in type annotations and naming the same prefetch threshold. No scientific skill comparison was attempted with these engineering runs.

### Matched windows against v2.0.0

| System | Rows per window | Release, 111 / 4 | Candidate, 111 / 4 | Candidate, 223 / 4 | Candidate, 223 / 8 |
|---|---:|---:|---:|---:|---:|
| CH1 | 6,481 | 40.41 s | 27.45 s (1.47×) | 21.24 s (1.90×) | 20.99 s (1.92×) |
| CH2 | 934 | 57.79 s | 39.73 s (1.45×) | 33.81 s (1.71×) | 33.31 s (1.74×) |

Each cell sums four disjoint full-horizon windows. Headings give compute threads and spatial sections. At equal settings the code alone reduced elapsed time by 32% and 31%. The tests used the same decoded input for each pair. CH1 ran in separate allocations on the same processor type and CH2 within one allocation. All 20 field digests and all double-precision terminal state digests matched at every position. Full publication integrity checks test readability and stored checksums. They do not compare every national row against the previous release.

### Where time remains

| Stage estimate | CH1 release | CH1 candidate | CH2 release | CH2 candidate |
|---|---:|---:|---:|---:|
| Simulation | 2,488 s | 1,190 s | 27,868 s | 13,933 s |
| Section wait | 164 s | 140 s | 2,509 s | 2,609 s |
| Downscaling | 86 s | 75 s | 474 s | 590 s |
| Decode | 39 s | 39 s | 91 s | 90 s |

Simulation includes draw preparation. The section timings are averages over concurrent sections summed over batches. Output overlaps computation. Section wait includes uneven work and synchronization. These are wall-time estimates and cannot be summed as CPU usage. Even eliminating all other stages would leave simulation alone above both targets. CH2 section wait also exceeds its entire time budget.

A shared worker pool improved the sum for the four CH2 windows to 29.88 s but slowed two of them. It also raised the CH1 sum to 22.00 s. The candidate retains independent pools. A useful next experiment would balance snow-heavy trajectories within a block while preserving each road's original row number, then measure across multiple cycles before changing the scheduler.

## What changed

- One solver still integrates all scenarios. For an untreated, salt-free column with a 60 s nominal step it can skip scheduling and salt calculations. Snow still triggers 5 s substeps. A melt that finishes inside a minute still leaves a partial step. Other configurations take the general path.
- The solver reuses constants such as the neutral transfer coefficient, skips empty stores and computes snow density once per step. It checks the full diagnostic budget before copying the requested fields. The restart retains all 11 state values at double precision.
- Within one block, draws share repeated radiation, longwave and wind calculations. Each spatial section keeps its own Rust worker pool through the draws. For a section with at least eight workers and 32,768 road × member × input-time values, the batch path reserves one worker to prepare the next draw. No forcing or worker cache persists between requests.

## Checks and reproduction

Build the release and the candidate in separate checkouts with the same compiler, flags, CPU and Python environment. Keep both builds in release mode. For example, from the candidate checkout with a local v2.0.0 tag, use a new sibling path.

```sh
git worktree add --detach ../balanced-reference v2.0.0
(cd ../balanced-reference && uv sync --locked)
uv sync --locked
base=$(cd ../balanced-reference && .venv/bin/python -c 'from stradacast import _core; print(_core.__file__)')
.venv/bin/python tools/compare_solver.py "$base" --threads 4 --repeats 5
```

The [solver comparison](../tools/compare_solver.py) alternates library order and reports median native wall times. For dry, rain, ice, snow, mixed and maintenance cases it compares the bits of all 49 outputs and 11 final values. It also splits each case in half, restarts in both directions between versions and checks 15-minute output against an uninterrupted release run. This covers both 60 s and 25 s nominal steps. The extension must be trusted and compatible with the running Python. The checks apply on the same platform. They do not establish identical results between CPU architectures.

For the national trials, use the [release configuration](../examples/scale.toml) and [SMT configuration](../examples/scale-smt.toml) with the same prepared road network and local GRIB files. The issue, network version and preparation assumptions are in the [2.0 trial record](national.md#balanced-20-measurements). A current open-data download may cover different dates. Start with a small region if you do not have the archived inputs or sufficient disk space.

Run the candidate's [block tool](../tools/block_trial.py) once with each checkout's interpreter. The four windows start at 0%, 20%, 50% and 90% of the ordered rows, rounded down. Arbitrarily renumbering rows would change the perturbation streams. The illustrative command assumes the release checkout shares access to the candidate's input paths. Run it from the candidate checkout with no PYTHONPATH overrides.

```sh
for python in ../balanced-reference/.venv/bin/python .venv/bin/python
do
  "$python" tools/block_trial.py --config examples/scale.toml \
    --model ch1 --init-time 2026-12-18T06:00Z --width 6481 \
    --offsets 0 375523 938809 1689856 --threads 111 --spatial-workers 4
done
```

Repeat for CH2 with width 934 and for the candidate with 223 compute threads and four or eight sections. Compare the output digest and state digest for every offset before timing comparisons. The tool validates and decodes once per invocation. The timed region covers mapping the decoded weather to the rows, simulation, products and hashing the 8 hourly road arrays and 12 quality arrays at storage precision. The final state hash is separate. For full publication, use the full thread count from the configuration.

```sh
cfg=examples/scale-smt.toml
for model in ch1 ch2
do
  .venv/bin/stradacast validate --config "$cfg" --model "$model" --init-time 2026-12-18T06:00Z
  .venv/bin/stradacast forecast --config "$cfg" --model "$model" --init-time 2026-12-18T06:00Z
  .venv/bin/stradacast inspect --config "$cfg" --verify
done
```

These commands retain both publications. Plan for both outputs, the staged inputs and temporary storage. Measure the forecast separately from the final read. Keep the original configuration on smaller machines unless local measurements support changing it.
