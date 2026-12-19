# Independent model comparisons

The [archived ensemble comparison](#archived-icon-ensemble-comparison) uses published ICON forecasts. The controlled cases below isolate individual physical processes.

## Six-hour synthetic trajectories

The [experiment](evidence/comparator.csv) uses constant synthetic hourly weather, 60 s integration, an open horizontal site at 47° N 8° E, midnight UTC on 1 January 2026, no solar radiation and wind 2 m/s. Initial pavement is nominally dry. Compare natural StradaCast, a fixed-capacity slab (120 kJ m⁻² K⁻¹, 12 W m⁻² K⁻¹ sensible conductance, 0.95 emissivity) and [FMI RoadSurf](https://github.com/fmidev/RoadSurf/tree/9920437ce82653d495a7ff6b7fd5c6d9a0544a91). Slab and StradaCast start at air temperature throughout. RoadSurf initializes its own 15-layer profile, uses its climatological base, its own storage and wear rules, and zero output depth. Its coupling, observation forcing, relaxation and frictional traffic heat are disabled. Input surface observations are all missing. Weather details are in [compare.py](../verification/roadsurf/compare.py). No fitting or observational scoring was performed.

| Case | Air °C | Rate mm/h | Slab °C | Exposed StradaCast °C | RoadSurf °C | Mean absolute hourly difference between road models, K |
|---|---:|---:|---:|---:|---:|---:|
| Dry cooling | 6 | 0 | 1.96 | 2.53 | 2.69 | 0.25 |
| Rain | 4 | 1 | 3.21 | 3.41 | 3.15 | 0.31 |
| Liquid on cold surface | −4 | 0.4 | −5.53 | −3.77 | −4.77 | 0.95 |
| Snow | −5 | 1 | −6.29 | −6.49 | −5.69 | 0.70 |

Temperatures in the middle three columns are hour six. Snow insulates the pavement, which reaches −5.43 °C in StradaCast. RoadSurf reports 2.06 mm water equivalent of snow and 1.29 mm of primary ice, while StradaCast retains 6.00 mm as snow. RoadSurf has separate storage, compaction and wear treatments. Its secondary ice is reported separately in the CSV. Avoid summing these fields or interpreting the spread as an observed error. The model differences warrant investigation with pavement sensors, snow cover and treatment metadata. An initial driver unit mismatch in the wet-bulb argument was corrected before producing the CSV. An input check now bounds wet bulb between dew point and air temperature within 0.2 K.

## Reproduce

Use the pinned upstream source unpacked in a dedicated directory. Its code and MIT notice remain upstream. With gfortran (tested 16.2.0) and the project environment installed, run

```sh
uv run python verification/roadsurf/build.py .work/fmi
uv run python verification/roadsurf/compare.py .work/fmi/build/compare .work/comparator.csv
```

The build reads default parameter values from the upstream example header and checks them against Fortran type definitions. The independent driver calls the Fortran example routine directly. Model-to-model agreement cannot validate either model.

## Archived ICON ensemble comparison

Across 2,330 high-elevation road samples, the mean absolute difference between RoadSurf and StradaCast was **0.725 K for CH1 and 0.620 K for CH2**. When StradaCast started its four layers at the local ICON air temperature, these gaps fell to 0.414 K and 0.355 K. The effect was smaller and inconsistent in the Rhine valley. This shows how the models’ starting profiles affect a short comparison. A smaller difference between two simulations does not establish better forecasts.

### Scope and results

We replayed MeteoSwiss ICON-CH1-EPS and ICON-CH2-EPS from 17 December 2026 at 12 UTC. Both experiments use the [sensitivity study](sensitivity.md) networks, hours +1 and +2, all members, the natural scenario and the column-2 model in 0.1.0rc1. The hourly temperature for each sample is the arithmetic mean of all 11 or 21 members. We take the absolute difference between two such means and average over sample-hours with equal weights. Each column reports kelvin. The air start changes StradaCast alone.

| Area and model | RoadSurf vs ground start | RoadSurf vs air start | Slab vs ground start | Slab vs air start |
|---|---:|---:|---:|---:|
| Rhine valley CH1 | 0.367 | 0.374 | 0.483 | 0.324 |
| Rhine valley CH2 | 0.420 | 0.390 | 0.389 | 0.296 |
| High roads CH1 | 0.725 | 0.414 | 1.243 | 0.918 |
| High roads CH2 | 0.620 | 0.355 | 1.050 | 0.810 |

The valley comparison retained 9,873 open road samples and excluded 258 bridges and 44 unsupported samples. The high roads comparison retained 2,330 open road samples and excluded 236 bridges and 21 unsupported samples. Both comparator models lack the reference bridge treatment. Open road refers to the road structure. Terrain and local obstructions are represented in the valley, while the high roads have open-sky exposure.

On high roads the fraction of members below 0 °C differed between RoadSurf and the standard StradaCast run at 296 of 4,660 CH1 sample-hours and 327 of 4,660 CH2 sample-hours. The mean absolute probability differences were 2.94 and 4.18 percentage points respectively. In the valley there were no such differences. Adjacent sample-hours share forcing and are not independent events.

The [aggregate results](evidence/rc1/paired-models.json) include reference manifest and driver hashes. All input digests, member and time axes, the restart contract and stored reference pavement temperatures were checked before comparison. We repeated the experiment with blocks of 48 and 64 road samples. Counts matched and the reported numerical summaries agreed within 10⁻¹².

### What each model receives

- **Atmosphere.** The [minute adapter](../verification/roadsurf/forcing.py) interpolates air temperature, specific humidity, pressure and wind to the same 60 s step midpoints as StradaCast. RoadSurf receives dew point and relative humidity reconstructed from the interpolated quantities. Its own atmospheric and heat exchange parameterizations remain active.
- **Radiation.** Both comparators receive the downscaled shortwave total with the original five-minute direct-beam factors, diffuse flux and reflected flux, and the local longwave flux. RoadSurf’s additional sky obstruction correction is disabled to avoid double counting.
- **Precipitation.** Each hourly amount becomes a constant rate in mm/h. RoadSurf accepts categorical phase. We choose the nearest available solid fraction of zero, one half or one, assigning ties to sleet. Its minimum precipitation rate here is 0.05 mm/h. The valley had no precipitation. On high roads all 2,767 CH1 and 4,222 CH2 positive sample-member-hours were at or below that threshold. Only eight CH1 cases received a sleet code. These runs supply little evidence about wet or snowy roads.
- **Thermal definition.** StradaCast reports the temperature of its upper 2 cm asphalt volume, distinct from the exposed snow surface. RoadSurf at output depth zero returns the first layer. It starts its upper four layers at air temperature and transitions to a seasonal base at depth. The dry slab starts at air temperature and uses albedo 0.12 with the capacity, conductance and emissivity stated above. It has no hydrology, latent heat or subsurface profile. None of the three simulations receives observations.

### Repeat with local inputs

Build the pinned external source as above. Run from this repository with the project environment. Use the same directory configuration and immutable natural run as in the [reproduction instructions](sensitivity.md#reproduction). The first command compares all six RoadSurf outputs against the original four synthetic trajectories in both processing orders.

```sh
python -m verification.roadsurf.check .work/fmi/build/compare
python -m verification.roadsurf.paired regional.toml "$RUN" .work/fmi/build/compare --block 48
```

Use the [verification replay](../verification/README.md) to select reviewed sites and export member comparators for separate retrospective scoring. No compiler, external source or comparator executable is needed for the installed forecast package.
