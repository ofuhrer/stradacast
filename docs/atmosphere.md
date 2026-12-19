# Atmospheric inputs at SwissMetNet stations

For the 18 December 2026 06 UTC cycle, adjusting 2 m air temperature for elevation reduced the mean absolute error of CH2 from 1.51 to 1.33 °C and increased that of CH1 from 1.23 to 1.27 °C. The largest differences were at or above 1,500 m. In both systems the middle 80% of the adjusted ensemble covered fewer than one in three observations. This single cycle motivates checking elevation and ensemble spread across more weather regimes. It cannot establish pavement forecast skill or justify changing the forecast parameters.

## What was paired

We replayed the open forecasts at the 158 station locations with an unobstructed horizon. The forecast used coordinates and station elevation only. We froze the member output before collecting measurements. The [protocol](../verification/ATMOSPHERE.md) specifies the comparison. The [offline instructions](../verification/README.md) describe the two disjoint source windows and the files needed for another run.

The 22 hourly endpoints from +6 to +27 h yielded 3,476 possible station-hours per field and system. Air temperature and dew point are instantaneous at the hour. Global radiation is the mean over the preceding hour, compared with direct plus diffuse shortwave flux. The two temperature variants use identical pairs. Missing observations excluded 220 air temperature, 257 dew point and 528 radiation pairs per system. There were no duplicate keys or incomplete member vectors. Each admitted station-hour carries equal weight.

## Temperature and dew point

Errors are in °C. Bias is the ensemble mean minus the measurement. MAE and RMSE also use the ensemble mean. CRPS measures the full empirical ensemble distribution. Spread is the root mean square of the within-ensemble population standard deviation. Coverage uses linearly interpolated 10th and 90th percentiles.

| System | Variable | Stations | Pairs | Bias | MAE | RMSE | CRPS | Spread | Coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CH1 | Native air | 148 | 3,256 | −0.30 | 1.23 | 1.62 | 1.03 | 0.77 | 35.2% |
| CH1 | Adjusted air | 148 | 3,256 | −0.33 | 1.27 | 1.63 | 1.06 | 0.77 | 32.2% |
| CH1 | Dew point | 148 | 3,219 | −0.10 | 1.05 | 1.36 | 0.86 | 0.60 | 33.2% |
| CH2 | Native air | 148 | 3,256 | −0.34 | 1.51 | 1.97 | 1.33 | 0.47 | 21.6% |
| CH2 | Adjusted air | 148 | 3,256 | −0.14 | 1.33 | 1.71 | 1.15 | 0.47 | 21.4% |
| CH2 | Dew point | 148 | 3,219 | −0.05 | 1.18 | 1.50 | 1.00 | 0.47 | 25.5% |

### Air temperature MAE by station elevation

| Elevation | Pairs per system | CH1 native | CH1 adjusted | CH2 native | CH2 adjusted |
|---|---:|---:|---:|---:|---:|
| Below 800 m | 1,672 | 1.27 | 1.30 | 1.40 | 1.44 |
| 800 to below 1,500 m | 792 | 1.38 | 1.35 | 1.70 | 1.48 |
| 1,500 m and above | 792 | 1.02 | 1.14 | 1.54 | 0.94 |

## Global radiation

The fixed 09–15 UTC window contains just five endpoints in this sample, four on 18 December and one on 19 December. Nighttime hours dilute the all-hours error. Both systems overpredicted mean radiation in the clock window. Local shading and station exposure are unmodelled here. Errors and spread are in W/m².

| System | Endpoints | Stations | Pairs | Bias | MAE | RMSE | CRPS | Spread | Coverage |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CH1 | All | 134 | 2,948 | 7.20 | 12.71 | 33.46 | 10.99 | 10.91 | 41.4% |
| CH1 | 09–15 UTC | 134 | 670 | 34.91 | 51.00 | 70.06 | 43.72 | 22.85 | 23.4% |
| CH2 | All | 134 | 2,948 | 8.71 | 13.70 | 35.14 | 12.01 | 8.75 | 39.6% |
| CH2 | 09–15 UTC | 134 | 670 | 41.21 | 55.24 | 73.56 | 48.06 | 18.31 | 17.2% |

## Limits and provenance

These provisional measurements come from rolling files. The replays occurred after the valid times and cannot establish what was available at issue time. The station-hours share much of the same weather. Neither a long-run calibration assessment nor a ranking of the systems follows from these scores. CH1 has 11 members and CH2 has 21. Finite member counts affect the percentile intervals and empirical CRPS.

The [CH1 aggregates](evidence/smn-ch1.json) and [CH2 aggregates](evidence/smn-ch2.json) include source and forecast digests, counts and altitude strata. A separate check read the CSV and Zarr files directly and reproduced the reported metrics, including CRPS by pairwise member differences. Repeating this exact case requires the frozen snapshots.

Source: MeteoSwiss. See [automatic weather station data](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations) and [UTC and aggregation conventions](https://opendatadocs.meteoswiss.ch/general/download).
