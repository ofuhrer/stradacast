# Retrospective evaluation

This directory is separate from the installed package. Run commands at the repository root. Keep source extracts, registers, mapped observations and generated reports on approved private storage. Reports can include site identifiers and coordinates. The [protocol](PROTOCOL.md) defines the target, split and review criteria.

## Run an offline demonstration

```sh
uv run --locked python -m verification.report .work/demo
uv run --locked pytest -q tests/test_examples.py tests/test_verification.py
```

Open .work/demo/index.html locally. The scorecard contains synthetic temperatures, an invented comparator, four synthetic sites and 21 days. The tests include a separate replay of synthetic GRIB data through road forecasts, archive checks, registration and scoring. These examples establish software behaviour only.

## Export a fixed retrospective experiment

1. For each initial time, freeze raw inputs, grid constants, configuration, network version, treatment schedule, solver revision and any initialization history. Use the directory loader for replays. Include pavement_temperature and ground_temperature for every native member. Store immutable run directories. Capture historical publication times separately where available.
2. Create a reviewed private Parquet register with non-null site, lineage, sample_id and network_version strings and a reviewed boolean. One row represents a single physical lineage, site and sample for the selected period. Review correspondence to the carriageway, structure and sensor manually. Split the register by dates when installations move. Never mark a nearest neighbour as reviewed based on distance alone.
3. Export one scenario and lead at a time. Use explicit version paths, with a new output directory per experiment. This avoids mixing overlapping cycles. The command checks the run digest index and listed files, the network, all members, target, units, timestamps, scenario, physics, version and registration. Capture noneligible cases and reasons in a private screening log.

```sh
uv run --locked python -m verification.replay \
    --network "$NETWORK_VERSION" --register "$REGISTER" \
    --lead 1 --scenario natural --output .private/replay-h01 \
    "$RUN_A" "$RUN_B"
```

The export includes the lineage split marker and the member pavement temperatures in °C. The default comparator is the ensemble mean of elevation-adjusted ICON ground temperature. Use --baseline air_temperature, native_air_temperature or native_ground_temperature for separate comparisons on the same runs. Include the chosen member variable in the forecast. Both native choices require diagnostics enabled. Each scorecard records one comparator and the contributing run IDs. Match site-times across comparisons and check issue times separately before making claims about availability. An unknown issue time precludes an issue-time persistence comparison. No measured variable is used to generate the replay.

## Score screened inputs

Separate the reserved lineages and seasons on the private side before retrieving observation values. Keep the register hash and a dated split ledger. The exploratory report rejects forecasts marked reserved_site. The operator must independently enforce the time split. Retain excluded rows in screening totals without exposing restricted observations.

The forecast table includes site, aware UTC time, forecast_minutes (zero for an instantaneous target), complete, baseline, m0 through m10 or m20, and optionally lineage and reserved_site. The observation table uses site, time, observed (°C), quality_ok, mapping_ok, distance_m, elevation_difference_m, depth_difference_m, observation_minutes, treatment, lat and lon. Use the reviewed lineage as the resampling unit. Compare genuinely untreated sites with the natural scenario. Preserve unknown treatment as its own stratum. A temperature sign change is not verified surface ice.

```sh
uv run --locked python -m verification.report .private/development-scores \
    --forecasts "$DEVELOPMENT_FORECASTS" --observations "$DEVELOPMENT_OBSERVATIONS" \
    --members 11 --label "$EXPERIMENT_ID"
```

Inspect scores.json for counts and paired loss differences. Negative deltas favour the road model. Unsupported intervals are null. The report labels comparisons with no reconstructed issue time as retrospective through the replay manifest. It does not decide publication, certify independence or estimate treatment effects.
