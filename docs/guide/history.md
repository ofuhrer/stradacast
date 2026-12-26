# Continuous initialization

Advance a single deterministic meteorological history every hour. Keep the 16 physical road states distinct. When a forecast becomes available, fork each state to all its weather members. Both systems can start from the same directory at a common issue time.

Run the fully synthetic example from the source root.

```sh
uv run --locked python -m examples.continuous
```

The example writes three hourly checkpoints, reloads each one and starts forecasts only at hours one and three. It creates temporary local files and uses no observations. The times demonstrate an interruption in delivery. Supply actual model cycles in production. The package contains no scheduling, analysis archive access, polling or gap filling.

## Producing a checkpoint

Use the [driver input contract](science.md) with a single deterministic member. The external adapter owns field availability, timestamp checks and normalization. For one supported block, starting at the persistent UTC epoch and ending at valid:

```python
from stradacast import AnalysisState, BalancedV2

driver = BalancedV2(epoch)
state = driver.advance(weather, points, cells)
saved = AnalysisState.write(path, driver, points, valid, [(0, state)])
```

Use a fresh path for every valid time. The writer checks the time, ordered sample identities, physical design and state digest. It publishes the directory only when the state is complete. To advance one more interval from the saved state with a different batch size:

```python
def updates():
    for local, prior in saved.blocks(points, valid, block_points=128):
        start = local.first_row
        stop = start + len(prior)
        block = points.iloc[start:stop]
        yield start, local.advance(next_weather, block, next_cells[start:stop], prior)


later = AnalysisState.write(next_path, driver, points, next_valid, updates())
```

Pass the complete ordered network to write and blocks, including unsupported rows. Submit only contiguous supported runs, in ascending order and with absolute row offsets. Masked rows still occupy positions in the random stream. Keep the epoch fixed. The last meteorological endpoint in one input is the first endpoint in the next. Check actual UTC coverage before constructing the normalized dataset. Stop at a missing analysis hour and backfill from the last good checkpoint before continuing.

## Starting forecasts

Within each Balanced version both forecast clocks share a five-second deterministic analysis.
Reading a checkpoint restores its ensemble version and selects the adaptive forecast clock.
For a v1 checkpoint use `ensemble = "balanced"` in the plan. For a new v2 history
start from the original weather and write to a separate directory. Forecasts reject
checkpoints from another ensemble version.
Use `dataclasses.replace(driver, adaptive_snow=False)` for fixed-step
forecasts from the same analysis. The execution plan controls forecast
spin-up and restart separately. See [snow integration](science.md#adaptive-snow-integration).

```toml
[execution]
initialization = "analysis"
analysis = "state/20260101T0600Z"
```

Point Forecast or the CLI at the same prepared geography and request an issue at exactly the checkpoint time. The saved epoch is inherited. A conflicting explicit epoch fails validation. Retain source and availability records alongside each immutable directory. Log delayed analyses, late forecasts and reruns outside StradaCast. A missing forecast leaves the history unchanged. A late forecast may read its own historical checkpoint without rolling back newer states. Never feed verification observations into these states.

The forecast writer can separately save all trajectory endpoints for restart within the same system. A full member restart has a different shape and compatibility policy. It cannot replace a deterministic analysis checkpoint. Use a new lineage when changing the road order, geometry, solver or physical design.

For [optional road temperatures](observations.md), retain the previous hourly checkpoint as well. A physically updated forecast cannot be restarted.

## Python reference

```{autoclass} stradacast.AnalysisState
:members: write, blocks
```

```{autoclass} stradacast.BalancedV2
:members: history, advance, checkpoint, forecast
:inherited-members:
```

```{autoclass} stradacast.Balanced
:members: history, advance, checkpoint, forecast
:inherited-members:
```

```{autoclass} stradacast.RoadDriver
:members: history, advance, checkpoint, forecast
:inherited-members:
```
