# Installed package walkthrough

This walkthrough uses **2.2.0**. Balanced v2 is the reference with 16 equally weighted physical draws per weather member and adaptive snow integration. The example creates synthetic data and requires no network access after installation. It tests the software only. See [the scientific description](science.md) for assumptions and limits.

## First run from an empty folder

Use a virtual environment with CPython 3.12 and the wheel for your platform. A source archive also works with the Rust toolchain and a system linker. There is no need to install the workflow, viewer or observation software.

```sh
python -m pip install /path/to/stradacast-2.2.0-*.whl
stradacast --version
stradacast demo valley
```

The command prepares one open-sky point, validates weather, runs the solver, verifies the stored arrays and reopens a named series. The response includes a run ID and versioned paths. Each invocation makes a new run. Pin the returned path with `Result(Path(...))` to follow a particular run after another process updates CURRENT.

Check the example independently in another Python process. The reference numbers are frozen development results from the synthetic input. A tolerance of 0.00001 °C allows for storage precision. Each mean uses 176 trajectories.

```python
from datetime import UTC, datetime, timedelta
import numpy as np
from stradacast import Result

t = datetime(2026, 1, 1, tzinfo=UTC)
run = Result.latest("valley/runs")
meta = run.verify()
assert meta["provenance"]["engine"] == "column-3/balanced-2/adaptive-snow-2"
series = run.series(
    "valley/network",
    ["valley"],
    ["pavement_temperature_mean"],
    group="representative/summaries",
    start=t,
    end=t + timedelta(hours=2),
)
expected = [
    -0.42964134,
    -0.26653087,
    -0.17686769,
    -0.11204567,
    -0.05286407,
    0.00705905,
    0.06694207,
    0.12514947,
]
assert series.supported.item() and (series.pavement_temperature_count == 176).all()
np.testing.assert_allclose(series.pavement_temperature_mean[0], expected, atol=1e-5)
raw = run.series("valley/network", ["valley"], ["pavement_temperature"])
np.testing.assert_allclose(
    raw.pavement_temperature.mean(("member", "physical")),
    series.pavement_temperature_mean,
    atol=1e-6,
)
```

The window includes both endpoints. Pass timezone-aware datetimes. The first valid time is 00:15 UTC. A sample ID identifies a point on the pinned network. The reader checks the geometry manifest and reads the ID column before selecting rows. For repeated high-volume requests cache a verified row mapping and use [Result.window](data.md). The labelled result retains sample order, quality flags, units, the run identity and available denominator and coverage variables. Check support before interpreting state or condition codes. State zero is unknown.

Use this same run to try [optional temperature calibration](calibration.md).

## Change the weather and inspect the work

```python
from datetime import UTC, datetime, timedelta
from stradacast import example, example_weather

t = datetime(2026, 1, 1, tzinfo=UTC)
job = example("experiment")
print(job.plan("ch1", t))
network = job.prepare()
weather = example_weather()
weather["T_2M"].values[:] += 1.0
print(job.validate("ch1", t, weather=weather)["disk"])
first = job.run("ch1", t, weather=weather)
first.verify()
print(first.series(network, ["valley"], ["pavement_temperature", "water"]))
```

`plan` resolves the design, member selection, time step of the output, effective variables, groups, summaries, reductions, viewer compatibility, checkpoint and trajectory-hours per sample. The latter estimates work and excludes preparation and publication. With an implicit epoch inherited from a checkpoint, the offline preview leaves the epoch empty. The equivalent CLI is `stradacast plan --config job.toml --model ch1 --init-time 2026-01-01T00:00Z`.

`validate` requires prepared roads, resolves the actual restart contract and estimates resources. With file or public weather it may fetch inputs and index messages before decoding. An in-memory dataset is validated and normalized up front. Allow memory for this additional copy outside the streaming budget. Each call consumes the supplied dataset independently. Pass it again to `run`. Retain the exact input file or generating code and record the manifest's normalized input digest.

## Continue a checkpoint

```python
later = t + timedelta(hours=2)
continuation = example("experiment", restart=first.path)
second = continuation.run("ch1", later, weather=example_weather(cycle=later))
assert (
    second.verify()["initialization"]["restart_sha256"]
    == first.metadata["state_digest"]
)
```

This forks a new weather cycle from the previous final state. Positive leads alone hold the first instantaneous prediction at the left boundary. To split one continuous series exactly, include the shared instantaneous endpoint at the new cycle, with missing interval fields at that first instant. Otherwise changing the first forcing value can change the resumed trajectory. Preserve the complete ordered sample list, static cell grid, mapping, member layout and design. Labelled input uses its own grid identity. Start fresh when changing from GRIB. See [continuous analysis](history.md) for deterministic history shared across forecast systems.

## Supply your own hourly dataset

Use `Forecast.from_config(...)` or `Forecast(Config.model_validate(...))` to prepare your points. The installed `example` sets the synthetic flag. For other inputs configure your own job with that flag off. Supply an xarray Dataset to the weather argument. The system argument selects the member layout and horizon. Provider validation remains the caller's responsibility. Standard two-dimensional forcing supports one cycle at a time, including control-only runs. A custom loader, advanced profiles and multi-cycle spinup require the original file interface.

| Axis or field | Contract |
|---|---|
| sample | Complete ordered string IDs from samples.parquet. Keep unsupported rows. The source_cell coordinate gives one integer cell label per sample. |
| cell | Distinct nonnegative integer labels matching the mapping. A single weather series can serve several points. |
| member | Ordered integers 0 through 10 for CH1 or 0 through 20 for CH2, or just 0 with control enabled. |
| time | Consecutive hourly datetime64 UTC endpoints, with timezone attribute UTC. Include leads 1 through the configured horizon and optionally the initial boundary. |
| CLAT, CLON, HSURF, FR_LAND | One value per cell. Units degrees_north, degrees_east, m, 1. Support static. Road elevation and radiation corrections are applied by the model. |
| T_2M, TD_2M, T_G, PS, CLCT, VIS, SNOWLMT | Cell × member × time. Support instant. Temperatures in K, pressure in Pa, cloud cover in %, distances in m. |
| U_10M, V_10M, VMAX_10M | Units m s-1. Components have instant support and gust has hourly maximum support. |
| ASOD_S, ASWDIR_S, ASWDIFD_S, ATHD_S | Units W m-2. Support hourly mean. Incoming shortwave must equal direct plus diffuse. |
| TOT_PREC, RAIN_GSP, SNOW_GSP, GRAU_GSP | Units mm. Support hourly amount. Supply preceding-hour water equivalents. Difference cumulative values first. Total must cover all phases. |

Field attributes are named `units` and `support`. Dynamic fields accept any order of the three named axes. Use finite values for all required fields except the explicit empty interval at the initial boundary. Keep temperatures in kelvin at this input interface. Published temperatures are in °C.

For a **small** standard forecast, convert the complete selected block from the [file workflow](usage.md) instead of constructing the fields by hand.

```python
from stradacast import labelled_weather

# fc is a prepared cold-start Forecast and t is its issue time.
n = fc.validate("ch1", t)["samples"]
((offset, points, native, cells),) = fc.forcing_blocks("ch1", t, block_points=n)
editable = labelled_weather(native, points, cells)
replay = fc.run("ch1", t, weather=editable)
```

The converter retains two packing diagnostics, unresolved and direct_adjustment. Drop those two variables when replacing precipitation or radiation so they can be generated for the new fields. For sliced experiments use `fc.driver(epoch, first_row=offset)` with the original absolute starting row on each contiguous supported block. The lower-level driver accepts normalized cell weather, prepared points and mapping directly. Do not renumber a slice as a new full network if you need identical stochastic draws.

## Reproducibility boundary

Record the distribution file checksum, dependency lock, plan, input assets, network, manifest and checkpoint together. The versioned provenance object identifies the installed Python and native code by SHA-256. Compilers, platforms or Python source changes can change this hash. It is separate from the restart contract. New readers accept older schema-2 publications with no provenance extension. Use an original installation for historical release reproduction. A local build identity cannot certify a publisher or guarantee scientific skill.
