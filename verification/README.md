# Retrospective evaluation

This directory is separate from the installed package. Run commands at the repository root. Keep source extracts, registers, mapped observations and generated reports on approved private storage. Reports can include site identifiers and coordinates. The [protocol](PROTOCOL.md) defines the target, split and review criteria. The [source review](../docs/validation-sources.md) identifies installation records, treatment logs and options for prospective collection.

## Run an offline demonstration

```sh
uv run --locked python -m verification.report .work/demo
uv run --locked pytest -q tests/test_examples.py tests/test_verification.py
```

Open .work/demo/index.html locally. The scorecard contains synthetic temperatures, an invented comparator, four synthetic sites and 21 days. The tests include a separate replay of synthetic GRIB data through road forecasts, archive checks, registration and scoring. These examples establish software behaviour only.

## Export a fixed retrospective experiment

For Balanced, select the research profile and replay the representative scenario. The default comparator is the native air ensemble. Replay flattens the 16 physical draws in manifest order with weather member changing fastest, retaining one row per installation and valid time. Use --members 176 for CH1, 336 for CH2 or 16 for a control-only Balanced run. Weather references retain 11, 21 or one value. The road control comparator averages over physical draws for weather member zero. Counts describe dependent trajectories. Use paired site and time resampling for uncertainty. The natural-scenario examples below require single mode and explicit scenario selection. See also the [paired evaluation API](../docs/guide/science.md).

1. For each initial time, freeze raw inputs, grid constants, configuration, network version, treatment schedule, solver revision and any initialization history. Use the directory loader for replays. Include pavement_temperature and ground_temperature for every native member. Store immutable run directories. Capture historical publication times separately where available.
2. Create a reviewed private Parquet register with non-null site, lineage, sample_id and network_version strings and a reviewed boolean. Review carriageway, structure, sensor depth, maintenance history, quality controls and usage rights for each installation. Distance alone cannot establish a match. All rows require `reviewed=true`. Include `validation_authorized` to record authorization explicitly. If present it must be true for every row.
   - Use a single undated row per site, lineage and sample only when the mapping is verified for the entire study.
   - For replacements, moves or gaps, provide `installation_id` (unique within each site), `valid_from` and `valid_until` on every row. Use timezone-aware timestamps. At each forecast valid time replay includes the start and excludes the end. Periods may touch but cannot overlap for the same site, lineage or sample. Keep one lineage per site across replacements to preserve its holdout assignment.
   - Replay records exported and excluded site-hours per run in `replay.json`. A gap yields no cases. If no hours qualify across all runs the export fails.
3. Export one scenario and either a fixed lead or a contiguous hourly lead range at a time. Use explicit version paths, with a new output directory per experiment. This avoids mixing overlapping cycles. The command checks the run digest index and listed files, the network, all members, target, units, timestamps, scenario, physics, version and registration. Capture noneligible cases and reasons in a private screening log.

```sh
uv run --locked python -m verification.replay \
    --network "$NETWORK_VERSION" --register "$REGISTER" \
    --lead 1 --scenario natural --output .private/replay-h01 \
    "$RUN_A" "$RUN_B"
```

The export includes the lineage split marker and the member pavement temperatures in °C. The default comparator is the ensemble mean of elevation-adjusted ICON ground temperature. Use --baseline air_temperature, native_air_temperature or native_ground_temperature for separate comparisons on the same runs. Include the chosen member variable in the forecast. Both native choices require diagnostics enabled. Each scorecard records one comparator and the contributing run IDs. Match site-times across comparisons and check issue times separately before making claims about availability. An unknown issue time precludes an issue-time persistence comparison. No measured variable is used to generate the replay.

### Choose a scalar or distributional comparator

The default mean compares a road ensemble to a single temperature. For a distributional comparison, choose one of the following options on the replay command, then select the cohort as usual.

| Replay option | Reference used for the comparison |
|---|---|
| `--baseline native_air_temperature_ensemble` | All native 2 m air temperature members |
| `--baseline native_ground_temperature_ensemble` | All native ground temperature members |
| `--baseline air_temperature_ensemble` | All local air temperature members |
| `--baseline ground_temperature_ensemble` | All local ground temperature members |
| `--baseline slab_ensemble --config plan.toml` | One dry slab per native member |
| `--baseline roadsurf_ensemble --config plan.toml --roadsurf-binary DRIVER` | One uncoupled RoadSurf column per native member |
| `--baseline road_control` | Pavement temperature of road member zero on the same trajectory and scenario |

For a physical comparator use the original directory plan, immutable raw files and a natural cold-start ensemble on asphalt with 60 s integration and stored pavement member temperatures. Use a reviewed subset of supported open road sections. Exclude bridges, tunnels and covered sections from both sides and preserve their counts separately. The offline command checks the reference before simulating the comparator. For RoadSurf, supply only a trusted, locally built [batch driver](../docs/comparison.md#repeat-with-local-inputs). The replay manifest records plan and executable checksums. Reconstructed comparator values are retrospective and share the original model inputs. They were not issued operationally. Review layer depths, exposure, snow and phase definitions before interpreting any sensor comparison.

Member baselines retain `baseline_m0` through `baseline_m10` or `baseline_m20`, the member count in `baseline_members` and the mean in `baseline`. For MAE, compare the two ensemble means to observations. For CRPS, compare their full empirical distributions. For subzero Brier scores, use the fraction strictly below 0 °C in each ensemble. For instance, an equal mixture of −2 and +2 °C assigns probability 0.5. Its scalar mean assigns probability zero. A missing member excludes the affected pair. Missing columns or an inconsistent mean invalidate the experiment. The scorecard reports paired differences and resampling intervals for the three primary scores. Use separate exports for observation persistence, an external paired forecast or an ICON member baseline.

The [single-factor experiment](../docs/sensitivity.md) compares each alternative directly with the archived natural forecast before any station matching. It measures forecast changes only.

For timing studies add `--conditions --through 12` to the replay command to include every hour from the first lead through +12 h. Supply only runs with disjoint site-hours. For overlapping cycles make separate exports. Include `conditions`, `precipitation` and `ground_temperature` for all members. A single lead from one run cannot establish event duration. The optional register field `region` is copied for breakdowns. To stratify by weather, add a documented `weather_regime` field in the screened observation table.

## Select one cohort before reading observations

Choose and freeze the years, register, permitted comparison set and issue policy before retrieving target values. The following years illustrate the interface. They do not imply archive coverage.

```sh
uv run --locked python -m verification.cohort .private/replay-h01/forecast.parquet \
    .private/development --winter 2026 --summer 2025 --fold development
```

The winter year identifies January. December 2025 through February 2026 and June through August 2025 are reserved in this example. The development period includes only earlier winters preceding both reservations. All other dates are outside this experiment. The site split uses the frozen lineage rule. Moved installations retain their common lineage.

| Fold | Lineages | Periods |
|---|---|---|
| development | Development | Earlier winters |
| site | Reserved | Earlier winters |
| period | Development | Reserved winter and summer |
| intersection | Reserved | Reserved winter and summer |

Read cohort.json for selection counts and input hashes. Request only approved observations corresponding to keys.parquet. Keep the site, lineage and UTC instant. For dated mappings, independently confirm and retain `installation_id` in the observations, persistence history and reference forecasts. An identity mismatch excludes a pair. Persistence cannot reach back before installation. Episodes and site summaries are split at replacement boundaries. The report rechecks the fold and rejects observations outside the selected site-hours. The selection command reads the forecast table alone unless explicitly supplied history. It cannot enforce the one-use policy across separate private experiments. Keep an access ledger and leave reserved observations sealed during tuning.

### Compare only forecasts available by a common deadline

To enforce an issue deadline, add `--issues issues.parquet --cutoff-minutes 30` to the cohort command for **each** experiment. In this example, the forecast must have been issued between initialization and +30 minutes inclusive and the valid instant must be strictly later than +30 minutes. Choose the deadline before requesting any observations. The issue ledger contains the unique run ID in `run_id` and a timezone-aware `issue_time` that records when the forecast was actually available. Do not substitute a model cycle time or the time of a retrospective replay.

The cohort step counts forecast keys in order as missing issue time, late issue, already valid at the deadline, or eligible. Only the last group reaches the observation request. The ledger digest and counts go into `cohort.json`. Contradictory issue times, duplicate run entries and issues before initialization are errors. Scoring verifies eligibility again and requires matching deadlines when comparing two runs. A missing issue ledger means comparisons remain retrospective without a verified cutoff. A recorded issue alone cannot establish operational skill.

For an observation persistence comparator, also pass `--issues issues.parquet --history history.parquet`. The reviewed issue ledger has one unique run_id and timezone-aware issue_time per run. Initialization must precede or equal issue, and issue must precede the target instant. Never infer issuance from a local replay time. Supply screened temperature history with lineage and timezone-aware available_time. Only instantaneous, nonduplicate, quality-approved and physically matched observations available by issue can contribute. Pick the latest measurement even when a delayed older measurement arrived later. Missing history excludes the pair. Both input hashes, selected measurement times and arrival times remain available for audit. This comparison uses extra information unavailable to the forecast.

## Score screened inputs

The forecast table includes site, lineage, timezone-aware time, forecast_minutes, complete, baseline and m0 through m10 or m20. The observation table uses site, lineage, time, observed (°C), quality_ok, mapping_ok, distance_m, elevation_difference_m, depth_difference_m, observation_minutes, treatment, lat and lon. Supply an instantaneous pavement target and explicitly classify treatment as treated, untreated or unknown. The primary comparison uses the natural scenario and confirmed untreated surfaces. Keep other treatment strata descriptive. Never translate a measured temperature sign into observed ice.

```sh
uv run --locked python -m verification.report .private/development-scores \
    --forecasts .private/development/forecast.parquet --observations "$DEVELOPMENT_OBSERVATIONS" \
    --fold development --members 11 --label "$EXPERIMENT_ID"
```

For a paired version or configuration comparison pass `--reference` with a second selected forecast Parquet table. Require the same sampling policy, target, model, initialization times, member count and leads. Pair on reviewed physical site, lineage, valid instant, interval and cycle. Missing reference predictions reduce the common population. The reference ensemble contributes its full distribution to CRPS and Brier comparisons. The comparison remains retrospective. Check the issue cut-off and comparability of differing initialization and treatment assumptions separately.

## Check the number of pairs before interpreting the scores

The cohort command writes a forecast-only inventory under `coverage` in `cohort.json`. It uses the selected fold before reading target measurements. In `scores.json`, `coverage` counts temperature forecasts. Each supplied hazard has separate counts under `conditions.<hazard>.coverage`. Use **Coverage by site and season** in the offline report to filter by target, season and site. The table spans all treatments. Its counts can exceed the size of a single treatment group.

- `forecast_keys` counts distinct site and UTC endpoint combinations. Each ends in exactly one of `included`, `rejected` or `no_observation`. The last category means the observation table has no row for that key. An existing row without a valid target fails screening.
- `inclusion` retains the count of submitted observation rows. Two conflicting rows count as two duplicates there and one rejected forecast in `coverage`. Observation rows without forecasts cannot add to the forecast denominator.
- `site_seasons` includes each selected site in every season represented in the fold, even when the site has no cases that season. Period and intersection folds also show an entirely absent reserved winter or summer. The table cannot reveal sites absent from the entire selected forecast table. Review registration and replay exclusions separately.
- `forecast_hours` and `included_hours` count exact on-the-hour UTC endpoints. `calendar_hours` spans the full season including hours outside the requested lead schedule and installation period. This distinguishes a complete set of requested matches from a complete hourly season. December–February uses the January year. The other seasons are March–May, June–August and September–November. The JSON records rejection reasons and counts of accepted cases by treatment for each site and season.

### Reproduce the seasonal software trial

Run `uv run --locked python -m tools.season_trial` at the repository root. The [synthetic trial](../docs/evidence/season-trial.json) used 64 invented sites and all 417,792 hourly forecast keys in two winters and one summer. It deliberately removed one site's entire record, a second site's summer and additional scattered entries. Coverage identified 40,202 missing records and 22,211 rejected forecasts, leaving 355,379 eligible synthetic pairs. This exercise supplies no evidence of actual sensor availability or pavement forecast skill.

For each paired loss, sum losses and case counts within each occupied lineage and UTC week before resampling. Each draw gives that cell the product of the lineage and week multiplicities. Divide weighted total loss by weighted total count. This preserves equal case weight when some weeks have few observations. A draw with no intersecting pairs is omitted. The report gives the number of usable draws and withholds intervals without sufficient support.

The trial compares this calculation with the initial pair-by-pair implementation on the same 2,000 draws, reversing the run order. On Apple Silicon the direct calculation took 3.887 and 3.965 seconds for one loss contrast. The grouped calculation took 0.075 and 0.073 seconds. Both interval endpoints agreed within an absolute tolerance of 10⁻¹². These times exclude coverage tabulation, other scores and rendering.

## Secondary endpoints and interpretation

- Supply independent binary labels observed_wet, observed_ice or observed_snow only when the definitions are compatible. Each supplied field needs its own boolean quality flag, for example observed_ice_ok. Missing or unknown labels do not establish absence. Include a nullable observed temperature column and its quality flag even when screening only states. Confirm the same geometry and time support for each target or run separate experiments.
- Classify wet, ice and snow from the forecast condition bits. These events can overlap. The simple comparison for ice uses at least 0.1 mm total precipitation over the preceding hour and adjusted ICON ground temperature below 0 °C in the same member. It has no road memory. Sum all required subinterval amounts. This is an experimental comparator with no operational meaning.
- An episode starts at probability ≥0.5. Match overlapping episodes once, in order. Split trajectories at gaps, site changes and cycle boundaries. Report misses and false events separately. Time errors in minutes are forecast minus observed. Exclude boundary-censored edges and require both edges for duration. Never infer timing from the near-freezing subset.
- Inspect scores.json for counts, rejection reasons, matched losses, case identifiers, strata and uncertainty. Negative paired loss differences favour the candidate. Undefined ratios, censored metrics and unsupported intervals are null. Require two or more lineages and UTC week blocks for a paired interval, with both classes for a Brier difference interval. Each marginal breakdown is descriptive. The interactive HTML shows the largest absolute temperature errors on each side of zero for inspection. Those selected extremes do not estimate overall performance.

### Check buried probes, water film, frost and snow depth

Use one reviewed physical target per experiment. Include the relevant member field in the forecast output. The full profile includes all six. For example, to evaluate the second pavement layer, export the selected runs with

```sh
uv run --locked python -m verification.replay \
    --network "$NETWORK_VERSION" --register "$REGISTER" \
    --lead 1 --through 2 --target temperature_l2 --output layer-replay \
    "$RUN_A" "$RUN_B"
```

Use the cohort and report commands above with separate private directories and the same predeclared split and issue deadline. Omit pavement comparators, history, reference runs and condition flags. The request keys include the target, units and model depth. Obtain sensor depth independently from the reviewed installation records. Never copy the model depth into this field.

| Replay target | Required units | Observation definition |
|---|---|---|
| `temperature_l2`, `temperature_l3`, `temperature_l4` | `degC` | Point temperature at a documented depth below the top of the pavement |
| `water` | `mm` | Total liquid film including retained and free water |
| `frost` | `mm` | Water equivalent of frost deposits, excluding other ice and snow |
| `snow_depth` | `cm` | Geometric snow depth on the road |

Supply `target`, `units` and `sensor_depth_m` alongside the usual observation columns. Depth is positive down for buried probes and zero for surface amounts. Omit `model_depth_m` and `depth_difference_m` from the observation table. Scoring computes the difference at each site and valid time using the sample's stored layer centre. Bridge and ordinary road profiles can differ. A mismatch exceeding 1 cm fails the footprint check. There is no interpolation across layers. Require instantaneous observations, nonnegative surface amounts and the same physical definition for every pair. A binary frost flag cannot measure deposit mass.

The report separates treatments and model depths. Bias, MAE and RMSE use the ensemble mean. CRPS uses the complete ensemble. All four have the target's units. Inspect the coverage table even when no pairs qualify. These descriptive scores are separate from the pavement temperature and road condition assessments.

## Score definitions and minimum support

Report descriptive scores for each nonempty group of admissible site-hours. Every case carries equal weight and requires all selected members. Keep the counts beside the scores. One case can demonstrate the calculation but cannot establish skill. Use the [protocol](PROTOCOL.md) for independent evaluation and paired uncertainty.

| Diagnostic | Definition and limits |
|---|---|
| Temperature | Use ensemble mean minus observed temperature for bias, MAE, RMSE and signed 10th, 50th and 90th percentiles. Pearson correlation needs variation in both series. |
| Spread and skill | Compare the square root of the mean within-case population variance with ensemble-mean RMSE. CRPS uses the full empirical distribution with equal member weights. A single member has zero spread and CRPS equal to MAE. |
| Ranks and intervals | Divide each observation’s rank weight equally across positions tied with members. Report mean width and inclusive coverage of the linearly interpolated 10th to 90th member percentiles. |
| Binary events | Use a probability of at least 0.5 for a positive forecast. Confusion matrix rows represent observations, columns represent forecasts, with absence first. Detection probability equals recall. False alarm ratio divides false positives by forecast positives. Equitable threat score corrects for expected random hits. Ratios with zero denominators are null. |
| Reliability and sharpness | Bin probabilities by tenths, including the lower edge in each bin and 1 in the final bin. Reliability reports the count, mean probability and observed rate per bin. Empty bins have null means. Sharpness gives the fraction of all forecasts in each bin, independent of the observed classes. |
| Probabilistic skill | Brier skill is one minus the ratio of candidate to comparator Brier score. A perfect comparator leaves skill undefined. Each ROC and precision–recall point includes all forecasts at or above one distinct threshold, descending. AUC counts half credit for ties and requires both observed classes. |
| Timing | Apply the episode rules above to full trajectories only. A matched episode contributes a signed error and absolute error for each uncensored edge. Report a null summary for any edge or duration with zero eligible pairs. |

## Evaluate atmospheric forcing separately

The [atmospheric protocol](ATMOSPHERE.md) compares ensemble temperature, dew point and global radiation with SwissMetNet measurements. This exercise can be run without a road sensor register. The forecast command uses station locations as point geometry and only reads the station catalogue and the caller's raw weather directory. The snapshot and score commands are offline verification tools outside the installed package.

Use a fresh directory. For the December experiment set `CH1` and `CH2` to directories containing the archived OGD GRIB2 files for the 18 December 2026 06 UTC cycles, including the matching grid constants. The station catalogue and rolling files change. To reproduce a previous score, use the original saved catalogue, run directories and snapshot identified by the report digests.

```sh
mkdir -p .work/atmosphere
base=.work/atmosphere
catalogue="$base/stations.csv"
curl --fail --location https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv --output "$catalogue"
python -m verification.station_forecast "$catalogue" "$CH1" "$base" ch1
python -m verification.station_forecast "$catalogue" "$CH2" "$base" ch2
```

For another initialization pass the same explicit `--cycle` in UTC and `--hours` to each forecast command. Save the printed network and checksum list digests. Select the evaluation window before accessing the targets. The snapshot command reads the current ten-minute and hourly products and records each file's SHA-256 and fetch time. Repeating an interrupted command resumes the same partial snapshot and checks the existing files. A complete snapshot cannot be overwritten. Use a new directory for a new experiment.

```sh
python -m verification.smn "$catalogue" "$base/observations"
python -m verification.smn "$catalogue" "$base/earlier" --recent-tail
for model in ch1 ch2; do
    python -m verification.atmosphere "$base" "$model" "$catalogue" \
        "$base/observations" --first 6 --last 27 \
        --recent "$base/earlier" --split 2026-12-19T00:00Z > "$base/$model.json"
done
```

The daily cutoff can differ from the documented rolling window. Check timestamps before looking at values. In this example the previous day's hours come from `recent` and the hours from midnight onwards come from `now`. The recent download requests a header and the last 64 KiB per file with the same ETag, discards a potentially partial first row and records the byte range. Scoring rejects an earlier start than that extract can support. For a window covered entirely by `now`, omit the earlier download and both `--recent` and `--split`. A later download cannot recreate a past rolling snapshot. Keep the complete snapshot and its register locally. A missing endpoint is excluded even when adjacent measurements exist. An HTTP 404 counts as an unavailable source. Other download failures stop the snapshot. The score command makes no network requests. See the [first paired results](../docs/atmosphere.md). This comparison does not validate road conditions or select a forecast configuration.
