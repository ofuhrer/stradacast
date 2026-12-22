# Snow integration study

## Protocol before candidate selection

The control is the 60 s untreated column at b5a601b. It refines to 5 s when snow is on the road or arriving. Keep the atmospheric interpolation, minute boundaries, hourly precipitation totals, solar samples, treatment times, output cadence, physical parameters and every trajectory fixed. Restrict changes to untreated snow intervals. Preserve the original clock for reproducibility. A changed clock must have explicit provenance and cannot silently exchange states with the original.

Compare snow limits 1, 2, 5, 10, 15, 30 and 60 seconds. Use the 1 s snow limit as a finite comparison solution, with 2 s to estimate its sensitivity. Also compare against a uniform 1 s clock on synthetic cases to expose errors outside the snow integrator. Discontinuous events can prevent monotonic convergence. Report them separately. No observations enter selection.

Screen on seeded synthetic snowfall, melt, wet freezing, cold cover, very light precipitation, warm contact, bridges, dry roads and maintenance. Use separate random seeds for confirmation and replay unseen winter forecast inputs with full weather and physical ensembles. Evaluate the following engineering tolerances independently on each confirmation set. These are numerical tolerances, not sensor uncertainties.

- Relative to the 5 s control, require mean absolute pavement and surface temperature differences each at most 0.02 K and 99th percentiles at most 0.10 K. Require mean absolute snow and ice differences each at most 0.005 kg/m² and 99th percentiles at most 0.05 kg/m².
- Against the 1 s snow limit, require mean absolute errors no greater than the control errors plus 0.01 K for each temperature and 0.003 kg/m² for each frozen store. Review the worst trajectories and melt timing even when means pass.
- Require road state disagreement below 0.5% of endpoints. For full ensembles require mean absolute changes in pavement freezing, snow and ice probabilities each below 0.5 percentage points and below 1 point near freezing (control ensemble mean within 1 K of zero).
- Require all stores nonnegative and finite. Apply the native per-step balance checks for energy, water and salt. Preserve restart and cadence consistency within the candidate. Require unchanged dry and treated controls. Inspect excursions above 0.5 K or changes to snow clearance by more than one reported interval before promotion.
- Target at least 20% lower median elapsed solver time on snow-heavy cases. Alternate execution order and report mixed and dry costs as well. Separate simulation timing from output and do not extrapolate local results to national publication.

Keep the established five-second default if any gate fails or evidence is insufficient. A promising alternative may remain an explicitly selected experimental mode only if its limitations are documented.

## Decision

**Keep the five-second limit for deterministic analysis. Use adaptive steps for Balanced forecasts.** The first experiment applied the adaptive rule to both. A small inherited ice error affected a whole physical draw. The forecast-only policy removes that source of correlated error. Snow thresholds, member weights, model parameters and product schemas are unchanged.

Use `execution.adaptive_snow = false` or `Balanced(epoch, adaptive_snow=False)` to reproduce the original forecast clock. Both options read the original deterministic analysis. Forecast restarts use distinct model identifiers. See the [guide](guide/science.md#adaptive-snow-integration) for migration. To reproduce the earlier continuous adaptive experiment, use source revision `e501736` in isolation.

### Clock rule

The solver still fits every step inside its original minute. If snow is present or arriving, use the following limits for the untreated, salt-free column. The comparisons use temperatures at the beginning of the step.

| Conditions | Maximum step |
|---|---:|
| Rain, a liquid film, either temperature at or above −0.5 °C, or a fine-step safeguard | 5 s |
| Dry, both pavement and surface below −2 °C | 30 s |
| Other dry snow with both temperatures below −0.5 °C | 15 s |

The five-minute solar bins can introduce a sudden flux change. Probe the first snowy step on the boundary at 5 s. If a snowy step changes the surface temperature by more than 0.25 K, keep the 5 s limit for a rolling minute after the latest jump. Reset the hold at each hourly forcing boundary, where the next snow step probes again. The hold never crosses a permitted restart. Splitting at an hour therefore needs no extra state. Scheduled action runs, salted columns and nonstandard nominal steps stay on the original integrator.

These are empirical guards. They use half the 0.5 K eligibility margin to detect a rapid response. A cold-only variant could switch the snow skin between melting and frozen when the beam returned after shade. A hold to the next solar boundary could still miss this behaviour. A full-hour hold penalized the rest of the hour after short changes. The final rolling guard was chosen before rerunning confirmation with seed 20261223 and the extra sudden-illumination regime. The initial eight-regime screen used seed 57424 and the first confirmation used 20261222. Repeated input cases are regression tests.

## Convergence

Each regime has 256 independent columns, ten forcing hours and ten-minute output. Every fourth column is a bridge. Both air and road initial conditions vary. Reference builds change only the snow-step limit. The table reports mean absolute pavement temperature difference in **millikelvin** relative to a 1 s snow limit. The candidate column uses the final rolling guard.

| Regime | 2 s | 5 s | 10 s | 15 s | 30 s | 60 s | Candidate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Cold cover | 0.016 | 0.064 | 0.145 | 0.225 | 0.467 | 0.951 | 0.429 |
| Accumulation | 0.029 | 0.117 | 0.264 | 0.412 | 0.857 | 1.756 | 0.832 |
| Thaw | 0.089 | 0.357 | 0.805 | 1.253 | 2.600 | 5.305 | 0.531 |
| Wet freeze | 0.099 | 0.371 | 0.796 | 1.204 | 2.382 | 4.656 | 1.081 |
| Warm contact | 0.360 | 1.435 | 3.232 | 5.017 | 10.390 | 21.239 | 1.443 |
| Trace snow | 0.113 | 0.453 | 1.022 | 1.595 | 3.334 | 6.915 | 0.463 |
| Dry | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Treated | 0.065 | 0.251 | 0.546 | 0.831 | 1.655 | 3.203 | 0.251 |
| Sudden illumination | 0.428 | 1.714 | 3.861 | 6.011 | 12.477 | 25.530 | 1.765 |

Across regimes the absolute errors at 2, 5, 10 and 30 s were 0.133, 0.529, 1.186 and 3.796 mK. Their approximate proportionality to the distance from 1 s is consistent with first-order integration in this range. It does not guarantee a convergence order for threshold events. A blanket 30 s limit disagreed with the 1 s snow reference on 0.879% of warm-contact state codes.

A second reference uses a 1 s step **everywhere**. During thaw, pavement MAE against that reference was 0.02462 K for the control and 0.02482 K for the candidate. Even the 1 s snow limit differed by 0.02461 K. This isolates a larger sensitivity to the common non-snow integration and transitions. The snow-only study cannot establish absolute forecast skill.

### Accuracy against the 5 s control

For 138,240 synthetic endpoints the following are maxima across regimes. Each regime was assessed separately.

| Quantity | Largest mean absolute change | Largest 99th percentile | Largest individual change |
|---|---:|---:|---:|
| Pavement temperature (K) | 0.00087 | 0.00749 | 0.02624 |
| Surface temperature (K) | 0.00116 | 0.01250 | 0.05086 |
| Snow (kg/m²) | 0.00184 | 0.00530 | 0.00623 |
| Ice (kg/m²) | 0.00095 | 0.00521 | 0.02082 |

All numerical gates passed. At most 0.027% of state codes differed within a regime. No last snowy endpoint shifted by more than one output interval. The maximum step residuals were below 4.4 × 10⁻⁹ J/m² for energy, 1.1 × 10⁻¹⁴ kg/m² for water and 1.7 × 10⁻¹⁸ kg/m² for salt. The study compares the full 49-field split run and 11 final state values bitwise against uninterrupted adaptive runs. Dry and treated controls match exactly. The tests also check shared endpoint states at 10, 15, 30 and 60 minutes.

## Solver timings and reproducibility

Median wall times on Apple Silicon using four native threads. The script alternates order over nine pairs after correctness checks. Each timed call includes the worker pool and integration of 256 columns. The full product pipeline also pays for forcing, draw construction, classification, scheduling and storage. Gains depend on the time spent in cold, dry snow.

| Regime | Original (ms) | Candidate (ms) | Speedup |
|---|---:|---:|---:|
| Cold cover | 61.02 | 14.19 | 4.30× |
| Accumulation | 65.58 | 12.99 | 5.05× |
| Thaw | 29.66 | 19.94 | 1.49× |
| Wet freeze | 48.01 | 19.69 | 2.44× |
| Warm contact | 49.90 | 51.85 | 0.96× |
| Trace snow | 35.47 | 34.36 | 1.03× |
| Dry | 3.05 | 3.12 | 0.98× |
| Treated | 40.21 | 40.38 | 1.00× |
| Sudden illumination | 58.72 | 30.71 | 1.91× |

The speed target was exceeded in both cold regimes. The results include small slowdowns for warm contact and dry roads. No national publication time is inferred from these tests.

From a clean checkout on macOS or Linux, use the [pinned build instructions](guide/development.md). Build each reference in a disposable local copy of the Rust source, then run the study with the same compiler flags and CPU.

```sh
uv sync --locked
.venv/bin/python -m tools.snow_references
.venv/bin/python -m tools.snow_study --seed 20261223 --columns 256 --candidate --repeats 9 > .work/snow-clock.jsonl
.venv/bin/python -m pytest tests/test_snow_clock.py tests/test_balanced_workflow.py
```

Rebuild the controls after changes to native source. Only load trusted, locally built libraries. The [machine-readable records](evidence/snow-clock.jsonl) contain one pair of regime and results per line. For each field the three entries are mean absolute difference, 99th percentile and maximum. State, process and subzero entries are fractions of differing endpoints. Last snow records the maximum shift and number of shifts greater than one interval. Timing rows are original and adaptive seconds. The test is deterministic apart from runtime and platform rounding.

## Default selection protocol

The default must also protect local probabilities. A small network mean can hide a change shared by all weather members in a physical draw. Compare three clocks against a one-second snow reference that also advances its own deterministic history.

- The control uses five seconds for snowy intervals throughout.
- The original experiment uses adaptive steps throughout.
- The forecast-only experiment shares the control's deterministic history, then starts adaptive integration at the ensemble fork. The forecast never feeds back into analysis.

Freeze the candidate rules before evaluating new locations. Use complete aligned hourly ensembles, all 16 physical draws and every weather member, including control. Compare against archived control fingerprints where available. Keep the earlier per-issue numerical, conservation, restart and dry-road checks. Require positive pooled forecast savings when at least 1% of control member endpoints have snow. Retain the 20% cold-solver saving target. Time the full forecast separately from acquiring inputs, advancing analysis and writing results.

For each road and lead, calculate raw probabilities of subzero pavement, the ice flag and the snow flag. Report ice or frost as a separate diagnostic. Apply the following engineering limits to each primary event, including the regression cases.

- No change greater than five percentage points. This catches the simultaneous loss of a complete physical draw (6.25 points).
- No change greater than one percentage point for three consecutive hourly endpoints at the same road within an issue.
- On each validation panel and system, mean absolute probability error relative to the one-second reference may increase by at most 0.05 percentage points over the control. Weight each road and lead equally.

The one-second reference measures integration sensitivity. The limits do not establish forecast skill, hazard tolerances or safety. Keep each issue separate when using [the event comparison helper](../tools/snow_events.py). Its inputs have sample, physical draw, weather member and hourly lead axes in that order. It expects fully supported points and complete ensembles.

### Why an inherited ice difference matters

Once snow has cleared, both clocks can take exactly the same steps and still disagree on ice presence. For a cold road with frost shielding ice from sublimation, no precipitation and no phase change, traffic alone reduces ice mass exponentially. Two incoming ice amounts 0.1% apart can fall on opposite sides of 0.01 kg/m² at the same hourly output. A shared analysis state carries this difference into every weather member of one physical draw. Ice can change to frost in the state product even when both simulations retain frost. Neither rounding the mass nor moving the reporting threshold fixes the source.

Run the synthetic crossing, shared-draw and boundary tests without private forcing.

```sh
.venv/bin/python -m pytest tests/test_snow_clock.py tests/test_snow_events.py
```

### Default selection results

The forecast-only policy passed the limits on the validation and regression sets. The continuous adaptive policy failed the peak ice limit in both systems on the same inherited state. The fixed analysis restored the event without adjusting a threshold or the ensemble weights.

The validation set has 15 locations excluded from timestep development, 16 new paired starts with 24 h forecasts and nine paired starts with 33 h CH1 and 120 h CH2 forecasts. The longer cases share issue dates with the development experiment. The shorter cases can share weather episodes. Each winter and system was evaluated separately. No sensor outcomes were used. The archived inputs are outside this repository. The synthetic checks above reproduce the mechanism and the decision logic.

| Metric across 50 validation forecasts | Adaptive throughout | Adaptive in forecast only |
|---|---:|---:|
| Road states changed out of 9,176,400 member endpoints | 291 | 255 |
| Mean absolute pavement change (K) | 0.000085 | 0.000077 |
| Maximum absolute pavement change (K) | 0.09651 | 0.09673 |
| Peak ice probability change (percentage points) | 0.893 | 0.595 |
| Peak snow probability change (percentage points) | 1.190 | 1.190 |
| Peak subzero probability change (percentage points) | 0.568 | 0.568 |

The new default increased mean absolute pavement error against the 1 s reference from 0.000071 to 0.000146 K. Mean absolute ice probability error increased from 0.00153 to 0.00253 points. Three last-snow times moved by more than one hour. Each involved only one changed hourly flag. In each the 1 s reference agreed with the fixed clock. These differences remain within the engineering limits. Users requiring exact 2.0 reproduction should select the fixed solver.

Across 38 additional regression forecasts, the forecast-only rule changed 808 of 35,057,280 road-state codes. The maximum ice probability change fell from 6.25 to 1.14 points. At the original event, all weather members of one physical draw changed from ice to frost four minutes earlier with adaptive analysis. All still reported subzero pavement. Swapping only the forecast clock at fixed initial state left the ice trajectory unchanged. The ice discrepancy developed during snow depletion and melt more than a day earlier.

On a shared Apple Silicon Mac with five threads, summing paired `Balanced.forecast` wall times over 25 validation issues per system gave 1.35× for CH1 and 1.42× for CH2. On the snowy subset the ratios were 1.23× and 1.43×. Individual issues can be slower. These times exclude deterministic initialization, decoding and publication. They do not establish national throughput.
