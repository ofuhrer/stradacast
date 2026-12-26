# Programmatic components

## Run and read a single forecast

From the project root first generate the offline stream with `python examples/synthetic.py`. Put the following in a Python script. Preparing creates an immutable geographic version. Retain that path to interpret the forecast after a different network becomes current.

```python
from datetime import UTC, datetime

import geopandas as gp

from stradacast import Forecast

cycle = datetime(2026, 1, 1, tzinfo=UTC)
job = Forecast.from_config("examples/offline.toml", execution={"threads": 1})
network = job.prepare()
plan = job.validate("ch1", cycle)
print(plan["samples"], plan["disk"]["checkpoint_bytes"])
result = job.run("ch1", cycle)
assert result.metadata["network_version"] == network.name
sites = gp.read_parquet(network / "samples.parquet")
with result.open("representative/members") as data:
    series = data.surface_temperature.isel(sample=0).load()
    print(sites.iloc[0].sample_id, series.sizes)
```

Use `Forecast.from_config` for TOML composition. For a Python-only deployment construct `stradacast.config.Config` with typed settings or `Config.model_validate(mapping)` and pass it to `Forecast`. Resolve relative paths yourself for Python-only dictionaries. Use one explicit model and timezone-aware initialization instant per invocation. Plan and validate perform different checks. Planning resolves execution semantics without fetching data. Validation opens the prepared network and inventory, maps samples and checks restart, memory and local storage. It may download the requested cycle. Actual normalization and full field checks occur during execution.

## Working with individual stages

The following continuation runs the first sample batch from a cold start. This explicit driver reproduces the default ensemble for the supported tutorial point. A custom client must apply the support mask when using raw solver variables. Use Forecast.run for spin-up, checkpoint compatibility, automatic batching and atomic publication.

```python
import numpy as np

from stradacast import BalancedV2
from stradacast.forcing import inputs, normalized
from stradacast.geography import grid_map

cfg = job.config
request = cfg.plan("ch1", cycle)
points = sites.iloc[:256].reset_index(drop=True)
with inputs(request, cfg.weather) as inventory:
    cells = grid_map(points, inventory, cfg.cache)
    native = normalized(request, inventory, np.unique(cells))
driver = BalancedV2(epoch=cycle)
road = driver.forecast(native, points, cells, minutes=cfg.output.interval_minutes)
np.testing.assert_array_equal(
    road.surface_temperature[0].values.astype("f4"), series.values
)
```

Inventory keys identify field, lead and native member. Grid metadata is shared. Keep all reads inside the input context when using temporary caching. A native dataset uses cell, member and hour. A localized dataset uses sample, member and hour with additional five-minute exposure slots. Balanced returns sample, physical, member and time. The lower-level ColumnModel returns sample, member and time plus a separate double precision continuation array. The final state uses the field order in `stradacast.physics.STATE`. In-memory solver mass uses kg/m². Classification converts exported salt quantities to g/m², computes conditions and masks unsupported sites. Never initialize a new run from rounded member output.

## Extension boundaries

- Pass `loader=` to Forecast with an implementation of Loader. Return a validated GRIB inventory for the entire request. The built-in plugins share `stradacast.grib.index`. Keep file locations valid until all native fields have been decoded.
- Set `execution.ensemble = "single"` and pass `model=` with an implementation of Model. Maintain the ordered sample and member coordinates, state shape, required variables, units and time support. Change the model version when equations change. The current orchestrator accepts interchangeable kernels that share the column state contract.
- At the component level, MemberPolicy defines distribution metadata, event fractions and continuous statistics. It operates on the complete native member dimension before export selection. The built-in workflow always uses EqualMembers. No learned weights or fitted calibration are loaded.

## Interface reference

```{automethod} stradacast.config.Config.load
```

```{automethod} stradacast.config.Config.plan
```

```{autofunction} stradacast.exposure.prepare
```

```{autofunction} stradacast.geography.prepare_samples
```

```{autofunction} stradacast.geography.grid_map
```

```{autoclass} stradacast.forcing.Loader
:members: load
:undoc-members:
```

```{autofunction} stradacast.forcing.inputs
```

```{autofunction} stradacast.forcing.normalized
```

```{autofunction} stradacast.downscaling.downscale
```

```{autoclass} stradacast.physics.Model
:members: simulate
:undoc-members:
```

```{autofunction} stradacast.products.classify
```

```{autofunction} stradacast.products.select
```

```{autoclass} stradacast.products.MemberPolicy
:members: description, fraction, statistics
:undoc-members:
```

```{autofunction} stradacast.products.event_products
```

## Experimental exposure along a road interval

A road midpoint can be shaded even when much of the interval has direct sun. The Python component below runs a separate column at each exposure position. Its input is a small batch of supported road intervals and their original 3D lines in LV95. Use a road configuration with surface raster access. The single-point offline example above has no road intervals.

```python
from stradacast.experimental import interval_forecast, interval_horizons
from stradacast.geography import select_roads

# cfg, request and sites come from the same prepared road run.
points = sites.loc[sites.supported].iloc[:16].reset_index(drop=True)
roads = select_roads(cfg.geography, cfg.cache)
horizons = interval_horizons(points, roads, cfg.cache, positions=21)
with inputs(request, cfg.weather) as inventory:
    cells = grid_map(points, inventory, cfg.cache)
    native = normalized(request, inventory, np.unique(cells))

trial = interval_forecast(
    native,
    points,
    cells,
    horizons,
    physics=cfg.physics.model_copy(update={"cold_profile": "damped"}),
)
print(trial.temperature_mean, trial.subzero_fraction)
```

Use an odd number of equally weighted positions including both endpoints and the midpoint. The position coordinate is distance along the interval divided by interval length. Keep the original 3D line when clipping. The horizon table includes source digests and rejects incomplete coverage. Save the table with its network version and input inventory for reproducibility. For externally prepared tables supply the same sample order, position fractions, azimuths from 0 to 345 degrees in 15 degree steps and `units="degree"`.

The cold-start experiment varies direct shadows and sky view while holding weather, midpoint elevation, traffic class and material fixed. Keep batches small. Each position costs another model integration. This component returns an in-memory dataset and does not write a forecast or checkpoint.

- `pavement_temperature` retains the sample, original ICON member, time and position axes. Select the centre position to inspect the matching midpoint run.
- `temperature_mean` and `subzero_fraction` reduce both member and position with equal weights. The latter is the fraction below 0 °C under a uniform discrete location assumption. It does not predict ice or represent a calibrated probability for a known spot.
- `weather_variance` is the population variance of the member means over positions. `exposure_variance` is the mean within-member variance over positions. Their sum gives the total variance. Multiple positions share the same weather member and cannot be counted as independent forecasts.

### Thermal sensitivity

Pass `thermal_sensitivity=True` to `interval_forecast` above to run four columns per position. Two additional coordinates identify the assumptions.

- `profile` includes the configured cold profile and `"air"`. The latter starts the entire dry column and skin at the first local air temperature. It tests how much the forecast depends on the initial ground temperature.
- `mixing_speed` takes values 0 and 3 m/s. At each forcing knot the second alternative uses the square root of wind speed squared plus 9 m²/s² in the column exchange calculation. This imposed stirring affects both sensible heat and vapour transfer. The scale is a sensitivity assumption. It represents neither a measured wind nor a particular traffic level.

For the example above, `trial.pavement_temperature.sel(profile="damped", mixing_speed=0)` recovers the original experiment when the option is enabled. Keep traffic scenarios separate. To inspect the effect of either assumption, compare slices at identical member, time and position.

The summary uses equal discrete weights over members, profiles, mixing speeds and positions. Variance is partitioned in that order. Weather variance measures differences between member means. Within each member, profile variance compares averages over stirring and exposure. Mixing variance compares position averages within each member and profile. Exposure variance measures the remaining differences between positions. The four variance fields sum to total population variance in K². Changing the order can move interaction effects between components.

The resulting subzero fraction describes sensitivity under those weights. It is uncalibrated. These additional trajectories do not increase the weather ensemble size. They may narrow or widen the distribution. The option is off by default and applies only to the experimental Python function.

### Previous-day thermal background

A pavement can retain heat below the surface when air temperature changes rapidly. To explore that memory, prepare a second normalized ICON dataset named `previous` for the same model, grid, selected cells and ordered members. Set its cycle exactly 24 hours before the target in UTC. Include every hourly lead through +24. Longer forecasts are truncated at the target issue time. Both ensemble and control-only runs are supported.

Pass `prior_day=previous` and `background="daily"` to the example above, keeping `cold_profile="damped"`. The result includes `prior_air_mean` in °C by sample and the `prior_cycle` attribute. The calculation averages the prior forecast's local air temperatures over members and leads +1 through +24. It excludes the repeated initial value at lead zero. This proxy replaces the instantaneous air background for the three deeper layers, using the original material-dependent attenuation. The skin and top layer retain the new run's initial temperature. With thermal sensitivity enabled, both the ground-based and air-based starts use that same daily background. The road starts dry. No previous member is paired to a current member.

Use `background="both"` with the same inputs to compare the instantaneous and daily assumptions. The temperature array gains a `background` coordinate with values `"instant"` and `"daily"`. The summaries weight them equally. The variance partition now includes `background_variance` immediately after weather variance. This doubles the column integrations and provides an uncalibrated sensitivity distribution. For the existing behavior, omit both arguments. The component does not acquire earlier forecasts automatically.

```{automethod} stradacast.physics.ColumnModel.initial_state
```

```{autofunction} stradacast.experimental.interval_horizons
```

```{autofunction} stradacast.experimental.interval_forecast
```

## Partial shade in Balanced

Use `PartialShade` for a small batch when a road interval has several distinct sight lines to the sun. It keeps the 16 Balanced v1 physical draws per weather member. Each draw advances one pavement column under a weighted radiation field. Use `interval_forecast` above if you need a separate temperature at each position.

The example uses the supported points, original centrelines, normalized weather and cell mapping from the interval example. Choose an epoch no later than your first weather block.

```python
from datetime import datetime
from stradacast.experimental import PartialShade, interval_horizons

rays = interval_horizons(points, roads, cfg.cache, positions=5)
epoch = datetime.fromisoformat(native.attrs["cycle"])
driver = PartialShade(epoch, horizons=rays)
trial = driver.forecast(native, points, cells)
print(trial.pavement_temperature.mean(("physical", "member")))
```

For a continuous analysis, call `driver.advance` with deterministic hourly forcing. Pass the returned state to the next adjacent call or fork an ensemble with `driver.forecast(..., state=state)`. Preserve the epoch, point order, draw order and horizon geometry. The experimental checkpoint has a distinct identity. The standard `AnalysisState` directory only supports regular Balanced. The CLI and configuration defaults are unchanged.

The horizon array has dimensions `(sample, position, azimuth)`, matching sample identifiers in order. Use positions 0, 0.25, 0.5, 0.75 and 1. Angles are in degrees above the horizontal, with azimuth clockwise from LV95 grid north. Supply 24 directions at 15° spacing or 360 directions at 1° spacing. Set the array's `units` attribute to `"degree"`. Periodic linear interpolation of coarse directions cannot resolve narrow obstructions. For a different sky-view footprint, supply a second array with the same sample order as `sky_horizons=`.

At each heading, rank angles from lowest to highest. Calculate visibility at minute midpoints, weight by horizontal solar potential and integrate into five-minute slots. The brighter half combines the two lowest horizons and the median with weights 0.4, 0.4 and 0.2. The darker half uses the two highest horizons and the median with the same weights. An individual slot can exceed the hourly mean. The hourly mean transmission stays between zero and one.

Half the draws also redirect a fraction of diffuse light towards the sun and adjust sky view for diffuse, reflected and longwave fluxes. The fraction is direct horizontal irradiance divided by top-of-atmosphere horizontal irradiance, bounded to [0, 1] and zero without incoming sunlight. The other half retain Balanced's diffuse and longwave treatment. These hypotheses need independent evaluation. In particular, uncertain surrounding geometry can affect bridge contrasts at night.
