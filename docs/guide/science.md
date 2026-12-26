# Winter physics and physical ensembles

The CLI and Python Forecast client run **Balanced v2** by default. This is an experimental ensemble of untreated roads with representative traffic. The only built-in integrator is column-3.

## Choose the model

The following settings reproduce the default selection. The draw epoch defaults to 00 UTC on 1 January of the earliest forcing year. Set it explicitly when matching another workflow. Restarts inherit the original epoch, including across New Year. Row order and the epoch determine the radiation streams.

```toml
[execution]
ensemble = "balanced-v2"
adaptive_snow = true
scenarios = ["representative"]
# epoch = 2025-01-01T00:00:00Z
```

Each forecast carries one state per physical draw and weather member through spin-up and restarts. Selecting weather members for export leaves statistics and checkpoints unchanged. Continuous initialization from separate deterministic analyses remains an external workflow.

For an experiment with fixed physical parameters, use a separate plan. This also enables custom material profiles, step sizes, actions and maintenance scenarios. Choose scenarios explicitly. These runs retain a single road trajectory per weather member and scenario.

```toml
[execution]
ensemble = "single"
scenarios = ["natural", "representative"]
```

See [materials and surface processes](materials.md) for the four-volume solver. Key winter processes include the following.

- Snow or incoming snowfall shortens the internal step. During deterministic initialization and in single mode the snow limit is five seconds. Warm bare pavement first pays the sensible heat of new snowfall, then exchanges latent heat with the available water and snow. Only remaining sensible energy can support extra evaporation from fresh melt.
- The snow-covered fraction depends on mass, density and texture. The solver integrates the retreat of that fraction within a step. It restores exposed pavement albedo over the snow-free portion of the interval. A fully melted inventory clears all frozen stores.
- Exposed liquid can evaporate. Snow, frost and ice can sublimate on their own exposed areas. Unsatisfied demand on a dry patch cannot consume a neighbouring store.
- A 1 mm thermal roughness length controls heat exchange. Vehicle heat has a nighttime floor and separate bare, snow and ice contributions. Wheel wear exports solids and packs some snow into ice. Only the exported part leaves the mass budget. Bridge underside exchange is unchanged.

### Adaptive snow integration

Balanced forecasts use adaptive snow integration by default. Set
`adaptive_snow = false` in `[execution]` or use
`BalancedV2(epoch, adaptive_snow=False)` to reproduce the fixed snow clock.
With snow
present or falling, a dry column without rain can take up to 15 s if both
pavement and surface are below −0.5 °C, or 30 s if both are below −2 °C.
Otherwise it retains the 5 s snow limit. The first snow step at a five-minute
radiation boundary uses 5 s. A skin change above 0.25 K in one snow step
holds the fine clock for a minute or until the next hourly forcing boundary,
whichever comes first. Further jumps restart the hold.
Every substep reassesses the state
and ends no later than the next minute boundary. Snow-free periods retain
the usual minute step. Reporting frequency is independent of this choice.

Deterministic `history` and `advance` always use the five-second snow limit.
This prevents a small common ice error from shifting every weather member
in a draw across the reporting threshold together. Both forecast clocks
can share a five-second analysis checkpoint within the same ensemble version.

Ensemble spin-up is part of the forecast. Its clock follows the plan.
Forecast restarts must match the original forecast clock. The default identifier
is `column-3/balanced-2/adaptive-snow-2`. To resume a fixed-clock forecast,
set `adaptive_snow = false`. Regenerate experimental `adaptive-snow-1`
analyses and forecasts from their meteorological inputs. The two adaptive
designs have different initialization rules. Numerical changes can affect
threshold events. See the snow integration study in docs/snow-clock.md.

## Run an ensemble offline

After generating and preparing the [offline example](usage.md), run this from the checkout root.

```python
from datetime import UTC, datetime

from stradacast import BalancedV2, Forecast

source = Forecast.from_config("examples/offline.toml")
issue = datetime(2026, 1, 1, tzinfo=UTC)
for first, points, weather, cells in source.forcing_blocks("ch1", issue):
    driver = BalancedV2(epoch=issue, first_row=first)
    forecast = driver.forecast(weather, points, cells, minutes=15)
    pavement = forecast.pavement_temperature
    assert pavement.dims == ("sample", "physical", "member", "time")
    probability = (pavement < 0).mean(("physical", "member"))
    print(probability.values)
```

The example uses a dry, damped cold start. The quantity is the fraction of draws with upper pavement below 0 °C. The snow skin can have a different temperature. Ice presence is a separate event. Do not pool forecast systems or traffic scenarios. A control-only weather request still crosses all physical draws.

`Forecast.forcing_blocks` supports the configured OGD and GRIB directory loaders. It uses the ordinary prepared geometry, inventory, member selection, horizon and downscaling inputs. Set initialization to cold at the loader. The caller manages driver history and output. The helper yields a zero-based global row offset, ordered roads, a normalized cell dataset and the corresponding cell IDs. Supply contiguous supported roads, keeping their order fixed. Split around unsupported samples and account for the original row offsets. Results are in-memory xarray objects. Size blocks and history chunks to fit memory. Use the same block boundaries when resuming. The regular Forecast writer and its memory planner do not manage these arrays.

## Continuous state

Use `RoadDriver()` for an explicit single untreated configuration. Use `BalancedV2(epoch=origin, first_row=first)` for one independent road history per physical draw. These drivers accept the same normalized hourly interface. They have no scheduler or analysis-provider dependencies.

```python
# Each chunk includes its starting instant and all subsequent hourly endpoints.
state = None
for hourly_weather, history_cells in deterministic_chunks:
    state = driver.advance(hourly_weather, points, history_cells, state)

# Both cycles start at state.attrs["valid"]. Grid mappings may differ.
ch1 = driver.forecast(weather_ch1, points, cells_ch1, state)
ch2 = driver.forecast(weather_ch2, points, cells_ch2, state)
```

A missing forecast requires no special handling. Keep advancing the deterministic history. Never use a forecast fork as the next deterministic state. To extract multiple issue times from one integration, call `history = driver.history(weather, points, cells, state)` and `driver.checkpoint(history, issue)` for each included endpoint. A checkpoint contains all eleven float64 state variables, including snow age and skin temperature. Preserve coordinates, attributes and precision when storing it. The driver checks the timestamp, road identity, settings, field order, draw labels and content digest. The workflow owns forcing provenance, grid mapping, persistence and verification of the shared weather boundary.

For external producers, follow the dataset returned by forcing_blocks. Use unique, nonmissing cell and member coordinates. Label dynamic fields by cell, member and hour, and grid fields by cell. Dimension order is normalized by name. Provide a timezone-aware ISO cycle attribute and leads 0 through N in hours. Use one deterministic member for history. Amounts and mean fluxes at lead h describe the preceding hour. Instantaneous values include both endpoints. Adjacent chunks overlap at exactly one endpoint. Air and ground temperatures are kelvin. Supply cloud cover with CLCT units explicitly set to `%` or `1`. The driver applies the appropriate conversion. An analysis provider must do its own normalization outside the package. No road observations enter this interface.

### Solar calendar limitation

For numerical continuity with 1.1, solar geometry uses a 365-day angular approximation. A forecast crossing the end of a leap year continues its angular time from the issue date. Its January solar phase can be one day ahead of a fresh January run. Deterministic histories re-anchor at each UTC hour to preserve restart consistency. Exercise care interpreting shading and beam differences at this boundary.

## Balanced v2

Version 2 reuses the 16 v1 draws, standard road horizons, column solver and eleven state variables. It varies two material assumptions without adding forecast paths.

- The top 6 cm of the bridge deck use the draw's asphalt conductivity and volumetric heat capacity. Eight draws use a 32 cm effective deck and eight use 52 cm. The lower two layers are 10 and 16 cm or 16 and 30 cm, respectively. These are model depths, independent of any measured structure.
- Each draw uses the same liquid retention capacity on asphalt and deck. Four draws each use 0.08, 0.15, 0.18 and 0.30 mm. Retained water is the smaller of total liquid and that path's capacity. Excess liquid is free water.

Treat L and H as −1 and +1. Assign stirring speeds 0 and 3 the signs −1 and +1. A positive product of pavement, exchange and stirring signs selects the deeper deck. A positive exchange × stirring product selects the lower capacity pair. Within a pair, positive traffic × exchange selects the larger capacity. The design couples uncertainties and cannot identify their independent effects.

For v1, use `ensemble = "balanced"` or the `Balanced` driver. Both versions have the same member labels. Read the execution configuration and engine identifier to distinguish them. Existing results can be opened directly. Rebuild analyses and forecast checkpoints when changing versions.

## Balanced v1

The design crosses eight sign combinations of positive parity with wind stirring of 0 or 3 m/s. Each of the four letters in a label such as LHLH3 selects a low or high factor, followed by the stirring speed.

| Factor | Effect |
|---|---|
| Traffic | Scale category-specific traffic by 0.25 or 1.75 |
| Pavement | Change top two asphalt layers to a common central effusivity plus or minus 600 J m⁻² K⁻¹ s⁻½, retaining each profile's diffusivity. Deck material stays fixed |
| Exchange | Multiply the quadrature combination of wind and stirring by 0.6 or 1.4 |
| Sky longwave | Perturb atmospheric longwave by ±5% in daylight, increasing to ±9% as global solar flux drops below 50 W m⁻² |

The traffic and pavement signs select either the original skyline or the maximum of adjacent rays. A paired sign process couples cloud, beam, diffuse and longwave anomalies with a six-hour correlation scale. Shortwave changes taper in darkness and near the clear-sky limit. Pair centring applies before nonlinear surface response. Each draw uses the same physics through history and forecast. Balanced fixes representative traffic, damped cold profiles and a nominal 60 s step.

Keep the epoch and global row positions constant. The PCG64 sign process uses consecutive 1,440-hour windows and carries the last sign forward. Passing `draws=("LLLL0",)` is useful for debugging or streaming. A subset can lose the centring of the full design. These draws describe sensitivity assumptions and are neither independent observations nor calibrated probability samples.

The drivers return raw solver variables with endpoint times in UTC. Forecasts include the [state and conditions codes](data.md). Column-3 also returns interval totals in kg m⁻² for solid_export, snow_to_ice, skin_melt, evaporation, snow_sublimation, ice_sublimation, frost_sublimation, condensation, frost_deposition, warm_snow_input, contact_melt, contact_freeze and mobile_evaporation. Mobile evaporation is included in evaporation. Traffic fluxes traffic_bare, traffic_snow, traffic_ice and traffic_untapped are interval means in W m⁻². The last is potential energy flux that did not enter the road. Select the diagnostic profile to include these fields in Forecast exports.

## Evaluate paired forecasts

The independent module `stradacast.evaluation` accepts caller-supplied aligned arrays. It has no access to an observation archive. Use one row per matched case and one column per equally weighted trajectory. Arrange the physical axis before the weather axis before flattening. Keep systems separate.

```python
from stradacast import evaluation as ev

calibration = ev.distribution(members, observed)
comparison = ev.paired(members, reference_members, observed, site, issue)
trial = ev.losses(members, observed)
control = ev.losses(reference_members, observed)
delta = (trial[list(ev.PRIMARY)] - control[list(ev.PRIMARY)]).to_numpy()
weekly = ev.contrast(delta, site, week)
storms = ev.contrast(delta, site, episode)
effects = ev.axis_effects(members, observed, {"physical": 16, "member": 11})
```

The distribution report includes pinball loss at seven quantiles and ten equal-width subzero probability bins. Lower bounds are inclusive and the last bin includes 1. Empty bins have null rates. The paired function also accepts three-dimensional case × physical × weather inputs and allows unequal comparator widths. Confirm site, installation, issue and valid-time alignment before passing arrays.

The primary losses are absolute error of the ensemble mean, empirical CRPS and Brier loss for strictly negative temperature. Negative differences favour the trial. Use aggregate for spread, RMSE and interval performance, and ranks for fractional ties. The crossed bootstrap uses common site and time-block weights across metrics and returns percentile intervals, equally weighted summaries and omission sensitivity. Fewer than two clusters on either axis yields no interval. Check alignment, exclusions and event frequencies before interpretation. Variance partitions describe this finite design and cannot establish causality.

## Numerical evidence

The historical exact comparisons below used the fixed snow clock. For the
adaptive forecast comparison, see the default selection study in
docs/snow-clock.md. Numerical agreement does not establish forecast skill.

The pre-port reference and 1.1 were run separately on the same development inputs. Each of 16 draws advanced 40 roads for 1,326 hourly steps. At 16 issue times the deterministic state initialized both an 11-member CH1 and a 21-member CH2 forecast for 24 hours. This produced 256 issue-state comparisons and 7,864,320 hourly forecast temperatures. Each run matched the archived pavement temperatures and state fingerprints. All 49 double-precision solver fields and output times matched by per-array digest across the 16 histories and 512 forecast integrations on the same Apple Silicon machine.

The 2.0 candidate at `37496ab` was compared with the installed 1.1 Balanced driver on full CH1 and CH2 horizons. The development replay covered 20 issues from winter and summer. A separate temporal replay used 19 further issues with the candidate and comparison rules fixed in advance. One additional winter issue failed the input radiation consistency check for both models and was excluded before evaluation. The continuous deterministic history advanced through that date. The starting states and 85,106,160 double-precision pavement temperature values matched exactly. This count includes all physical and weather paths and many correlated times. It is a software regression test across sampled dates.

The private archives and pavement verification scores are excluded from this distribution. See [migration checks](development.md#check-migration-from-11) for a synthetic comparison requiring no archive access. Run `python -m pytest tests/test_consolidation.py` for public synthetic reference values, budgets, ensemble pairing, split-history checks, restart rejection and statistical checks. Run `cargo test --locked` with the project Python environment active for individual process tests. Cross-platform tests use tolerances. Reproducing a reference implementation establishes numerical continuity. It does not measure independent skill, calibration, operational safety or national performance for this model.
