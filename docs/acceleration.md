# Balanced acceleration trials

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

Run the candidate's [block tool](../tools/block_trial.py) once with each checkout's interpreter. The four windows start at 0%, 20%, 50% and 90% of the ordered rows, rounded down. Arbitrarily renumbering rows would change the perturbation streams. The illustrative command assumes the release checkout shares access to the candidate's input paths.

```sh
for python in ../balanced-reference/.venv/bin/python .venv/bin/python
do
  "$python" tools/block_trial.py --config examples/scale.toml \
    --model ch1 --init-time 2026-12-18T06:00Z --width 6481 \
    --offsets 0 375523 938809 1689856 --threads 111 --spatial-workers 4
done
```

Repeat for CH2 with width 934 and for the candidate with 223 compute threads. Compare the output digest and state digest for every offset before timing comparisons. The tool validates and decodes once per invocation. The timed region covers mapping the decoded weather to the rows, simulation, products and hashing the 8 hourly road arrays and 12 quality arrays at storage precision. The final state hash is separate. For full publication, use the full thread count from the configuration.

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
