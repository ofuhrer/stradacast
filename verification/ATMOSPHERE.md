# SwissMetNet atmospheric diagnostic protocol

Frozen on 19 December 2026 before retrieving measurement values. This is a separate diagnostic of the atmospheric forcing. No station in this evaluation represents a road surface, and no measurement can be used to initialize, correct, train or select a forecast.

## Sample and predictions

- Use the 18 December 2026 06 UTC open ICON-CH1-EPS and ICON-CH2-EPS forecasts independently. Keep all 11 or 21 native members including control. Generate hourly forecasts through +27 h first. Check +6 through +27 h inclusive, corresponding to 18 December 12 UTC through 19 December 09 UTC. These 22 endpoints are within the expected overlap of the two rolling observation products at the time of the test.
- Include all 158 rows in the automatic station metadata file, SHA-256 `8087e755a9ec71b50313bd9be61d1159c53afb03fa34b9750fae49dcc111854b`. Use only the published station identifier, WGS84 coordinates and station elevation as point geometry. Preserve identity through the sorted network. Do not use barometer height. Use standard downscaling, open exposure, hourly output, cold initialization and the natural scenario. Save the run and input digests before acquiring any target measurements. No configuration is selected on these results.
- Compare native and adjusted air temperature with `tre200s0` at the exact UTC hour. Compare adjusted dew point with `tde200s0` at the same instant. Compare each member's sum of direct and diffuse shortwave flux with `gre000h0`, the published mean over the preceding hour. The open horizon retains the model's solar geometry. Angles, local obstructions and instrument siting can differ from the station. Do not substitute a mean air temperature for an endpoint or use instantaneous radiation for the preceding hour.

## Exclusions and results

- Match by exact station and UTC time. Reject ambiguous keys, missing values, nonfinite measurements and incomplete member vectors. Keep physical extremes and small negative radiation readings. Apply a common temperature mask to the native and adjusted forecasts. Report missing, duplicate and incomplete cases by variable. Record file digests and source dates. The rolling files may contain provisional observations. Do not impute, interpolate or silently replace a source.
- Give every admitted station-hour equal weight. Report ensemble-mean bias (forecast minus target), MAE, RMSE, empirical ensemble CRPS, RMS ensemble spread and coverage of the linearly interpolated 10th to 90th percentile interval. Give temperature errors in °C and radiation errors in W/m². Report all hours and split by elevation below 800 m, 800 to below 1,500 m, and 1,500 m and higher. For radiation also report the fixed 09–15 UTC endpoints separately to avoid dominance by night. This is a clock window, not a sun visibility test.
- Treat one initialization as exploratory. Do not pool the models, infer significance, adjust coefficients, evaluate pavement performance or access reserved pavement targets. The road verification protocol remains independent.

Station metadata and observations are from [MeteoSwiss automatic weather stations](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations). See [MeteoSwiss time conventions](https://opendatadocs.meteoswiss.ch/general/download) for UTC and interval endings.

## Acquisition note, 19 December 2026

A timestamp check during acquisition showed that the live `now` files started at 00 UTC on 19 December. The `recent` series ended on 18 December. Before inspecting measurement values or scores we fixed a disjoint split at 19 December 00 UTC. Use the end of `recent` for the 12 earlier endpoints and `now` for the ten later endpoints. Keep the original 22 endpoints, variables, masks and metrics. Neither source may fill a gap in the other period. Record the source version and the exact bytes used. The date split is specific to this snapshot.
