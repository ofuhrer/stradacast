# Reading a forecast

Open the directory named in CURRENT once and pin that version. Read manifest.json for the cycle, model, member lists, configuration, variable schemas, provenance, restart contract and checksum index. Private local paths can appear in run manifests. Review them before sharing any outputs. Use the versioned network named by network_version, even if a newer network exists.

See [optional road temperatures](observations.md) for the observation group, initialization heat, ungauged estimate and terminal restart rule.

## Spatial and temporal axes

Use the zero-based sample coordinate to address the corresponding row of samples.parquet. Join to roads.parquet by road ID and use the source offset and along-line distance where geometry has been clipped. Store sample IDs with the network version. Distances, elevation and length weights are metres. GeoParquet geometry uses LV95 (EPSG:2056). Longitude and latitude use WGS84 degrees. Bearings and horizon azimuths start at north and increase clockwise. Sky view is a fraction. Inspect terrain and local incompleteness flags before interpreting shade.

Each group is a standalone Zarr v3 array group. Read the codec from each array’s metadata. Forecasts use gzip level 1 by default and support Zstandard level 1. Weather is shared. Road groups are named for the scenario. Balanced road arrays use sample, physical, member, time. The physical coordinate gives the 16 design labels in manifest order. Weather and single-configuration arrays use sample, member, time. The member coordinate always gives native ICON IDs. The manifest records physical_draws and road_trajectories before export filtering. Summaries use sample and time with a class axis for state probabilities. Time is UTC seconds since the Unix epoch. Output covers the preceding interval or its end instant as indicated by the variable. Group quality contains support and mapping uncertainty flags and road elevation minus model elevation in metres. Unsupported tunnels and covered roads retain sample rows. Mask them before interpreting zeros or bit fields.

The writer compresses complete spatial blocks in parallel, with at most 32 workers and no more than the configured execution thread budget. It pads the final partial block to the declared chunk shape. A missing chunk represents the array fill value, which is NaN for floating point fields and zero for integer fields. Always use the quality flags when interpreting codes. A failed write leaves the previous publication available.

## Member fields

| Names | Meaning and units |
|---|---|
| air_temperature, ground_temperature, dew_point, wet_bulb | Local temperatures in °C |
| pressure, specific_humidity, relative_humidity, cloud_cover | Pa, kg/kg, %, % |
| wind_u, wind_v, wind_speed, crosswind | Eastward, northward, speed and unsigned component across the road in m/s |
| wind_direction, gust, visibility | Meteorological degrees from north, native hourly maximum in m/s repeated across subintervals, metres |
| precipitation, rain, solid, unresolved, precipitation_residual | Interval mm water equivalent. Rain plus solid partitions total. Unresolved mass already contributes to that split. The residual is the signed raw discrepancy. |
| phase | 0 dry, 1 liquid, 2 solid, 3 mixed, 4 unresolved fraction present |
| snowfall_limit, snowfall_limit_flag | Metres above sea level or NaN. 0 resolved, 1 likely below terrain, 2 unresolved, 3 no crossing above the lowest model level. A missing height does not establish phase at a road. |
| direct, diffuse, reflected, longwave | Incident interval-mean local fluxes in W/m² |
| direct_adjustment | Change to unshaded direct radiation needed to obtain a feasible split in W/m². Repeated over the hour. |
| sun | 0 darkness, 1 screened, 2 sunlight at the last five-minute midpoint |
| surface_temperature, pavement_temperature, temperature_l2, temperature_l3, temperature_l4 | Exposed skin and four pavement layer temperatures in °C |
| water, retained_water, free_water, ice, frost, snow | mm water equivalent. Retained plus free water equals the liquid film. |
| snow_depth, snow_density, snow_age | cm, kg/m³, s |
| salt, salt_fraction, freezing_temperature | g/m², brine mass percent, °C. Solution properties are undefined without liquid. |
| state, conditions, process | Display code and two unsigned bit fields |

Weather code 255 denotes an unsupported site. NaN represents missing or undefined continuous values, including direction in calm air. The numeric snowfall limit and flag use the nearer native endpoint at intermediate times. Shorter precipitation intervals evenly subdivide hourly mass. Visibility and other continuous instantaneous variables are interpolated. Do not infer extra temporal resolution for gusts.

## States and events

State codes in order from 0 through 9 are unknown, dry, damp, wet, standing water, snow, slush, frost, ice and mixed snow and ice. Highest applicable code wins. Conditions bits 0 through 6 mark liquid at least 0.01, 0.1 and 1 mm, frost at least 0.01 mm, ice at least 0.01 mm, snow at least 0.1 mm and simultaneous snow and wetness. Process bits 0 through 3 mark refreezing, deposition, freezing rain contact and snow accumulation within the output interval. These are model diagnostics. Thresholds and process definitions are experimental.

Balanced road summaries and events weight all physical and weather combinations equally. A mixed event pairs each road trajectory with its corresponding unperturbed weather member. Weather summaries use the original weather ensemble. Counts are unsigned 16-bit values in schema 2 and can reach 336 on CH2. Member selection applies only to exports. Summaries use equal member weights including the control, population standard deviation and linearly interpolated quantiles. Directions have no arithmetic mean. Coverage codes 0, 1 and 2 denote no valid member, partial and complete. Counts give denominators. Probabilities are raw fractions over valid trajectories. No valid member yields NaN. State probability excludes unknown. Ties for most likely state select the larger class code. Each scenario's events group gives joint fractions and counts for named predicates. Classify from solver precision before rounding to float32. Recomputing a threshold from exported members very near the boundary may differ.

## Optional diagnostics

With diagnostics enabled, net_flux, net_radiation, sensible_heat, latent_heat, precipitation_heat, traffic_heat and deck_heat are interval-mean W/m² with positive input to the column. Precipitation_input, vapour_transfer, runoff, spray, ploughed and melt_net (lowercase keys) are amounts in mm water equivalent. Salt_added and salt_removed use g/m². Energy_error is in J/m² and water_error and salt_error in kg/m². These report numerical balances, separate from forecast errors against observations.

Additional diagnostic fields include interval means in W/m² for traffic_bare, traffic_snow, traffic_ice and traffic_untapped. Interval totals in mm water equivalent include solid_export, snow_to_ice, skin_melt, evaporation, snow_sublimation, ice_sublimation, frost_sublimation, condensation, frost_deposition, warm_snow_input, contact_melt, contact_freeze and mobile_evaporation. The contact and mobile components are already included in the budgets. Count solid_export as a mass loss independently of ploughed.

## Interpreting metadata

Member arrays carry units and sampling support, with [CF standard names](https://cfconventions.org/Data/cf-standard-names/current/build/cf-standard-name-table.html) for matching quantities. Precipitation_intensity (lowercase key) is the mean rate in mm/h. The manifest records the first and last output times, interval, spatial bounds, grid mapping and initialization history. The quality group gives source_cell (zero based), coverage_reason, missing_bearing, deck status and layer_depth in metres below the pavement top at each layer centre. Read the field list on layer_depth to distinguish the first pavement volume from the exposed skin.

Diagnostic weather fields include native_air_temperature and native_ground_temperature in °C at the mapped cell before height adjustment, local_lapse_rate in K/m and temperature_correction in K. Hour one holds the +1 h instantaneous forecast. Subsequent subhourly values are interpolated. Native fields refer to the source location on this time axis.

Each summary references its denominator and coverage arrays. Named events also include the predicates, units and temporal support used to calculate them. Coverage is specific to each variable. A missing wind bearing, for example, can make crosswind unavailable even when the other weather fields are complete.

## Coverage flags and provenance

Each flag array in quality uses 0 for false and 1 for true. Read supported before interpreting any field. For coverage_reason use 0 for supported, 1 for a tunnel and 2 for a covered section. Mapping_uncertain marks an absolute altitude difference over 300 m or an ICON land fraction below 0.5. Terrain_incomplete and local_incomplete indicate missing or omitted horizon coverage. Missing_bearing means crosswind is undefined. Near_portal identifies an exposed interval next to a tunnel endpoint. Assumed_construction marks the use of a material assumption and deck_profile marks an active finite deck. All keys use lowercase.

Preserve the run manifest, SHA256SUMS, matching network version and its network.json for audit. Use source_cell only with the exact grid identity in the run. Carry the recorded upstream attribution through to downstream views and preserve the source and version of any separately supplied geometry. Attribute the meteorological source to MeteoSwiss and the Swiss topographic products to the Federal Office of Topography swisstopo. Review each input provider's applicable terms for the intended redistribution. The project's software licence covers the source code.

### Rotating forecast provenance

For CH2 with `rotating-4-v1`, provenance schema 2 adds `sampling`, `draws_per_member` and `weather_by_draw`. For each of the 16 entries in `physical_draws`, the corresponding list contains the simulated weather IDs in ascending order. The sum of the list lengths is `road_trajectories` (84). Road and mixed events use these paths. Weather-only summaries use the 21 weather members. Always read the valid count for the particular field. Schema 1 retains the Cartesian layout. Readers missing schema 2 support must reject rotated forecasts. Recompute from the same analysis with full sampling to obtain the unsampled combinations.

## Choosing products

Set `output.profile` in TOML. These are defaults. Explicit settings, including inherited settings in a composed file, take precedence.

| Profile | Default contents |
|---|---|
| road or members | All road members for the core field list |
| compact | Mean pavement temperature and two event probabilities, no checkpoint |
| probabilistic | Compact events, temperatures with median, standard deviation and six quantiles from 5% to 95%, state and condition probabilities, no checkpoint |
| research | Members and summaries for road fields, frost, selected weather and native temperature comparators |
| full | Members for all standard road and weather fields |
| diagnostic | Member fields including process budgets, numerical residuals and weather diagnostics |

The compact events are `subzero` (pavement temperature strictly below 0 °C) and `wet_subzero` (also at least 0.1 mm of liquid water). Neither is an observation of ice. The compact payload is 21 bytes per sample and time before compression. `Forecast.validate` reports `disk.estimated_uncompressed_product_bytes` for the requested time-varying data variables. Allow additional space for coordinates, quality flags, geometry, metadata, checkpoints, staging and inputs. A member subset affects stored members only.

A map client can filter the geometry table to a bounding box and reuse its zero-based sample positions. Read only the necessary fields and time steps. For example, given a compact result:

```python
tile = result.window(
    "representative/events",
    ["subzero", "subzero_count"],
    samples=[0, 4, 6],
    times=slice(0, 3),
)
```

The result is an in-memory xarray dataset. Disk reads include whole intersecting chunks. Preserve sample order across joins and cache by run ID. For sparse access tune block_points and block_times. Use `open` for lazy bulk analysis.
