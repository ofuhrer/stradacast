# Native forcing, interval closure and snowfall limits

17 December 2026 · DATA-01, DATA-05–08, MET-02, MET-04

Source: MeteoSwiss Open Government Data, [ICON-CH1](https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-forecasting-icon-ch1) and [ICON-CH2](https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-forecasting-icon-ch2), 12 UTC on 17 December 2026. The [earlier audit](../icon-audit.md) examined a different cycle. Reproduce using retained files and SHA-256 sidecars, or supply a current common cycle and new output paths.

```sh
uv run python tools/audit_icon.py .work/raw 2026-12-17T12:00Z .work/intervals.csv
uv run python tools/snow_limit.py .work/raw 2026-12-17T12:00Z .work/snow-limit.csv
```

## Decode before interpolation

The catalogue and local inventories matched exactly by message, file and offset on 182 assets, with 499 CH1 entries and 949 CH2 entries including four horizontal fields each. Several catalogue records referred to the same object. Ignore only temporary signature differences when establishing object identity. Reject multiple different objects or repeated GRIB identities. Identify GRIB fields by numerical codes, level, process and period. At lead zero the samples use minute units. At positive hours they expose integer hours. Cumulative rain is an amount despite a rate label in generic definitions.

[Member and interval evidence](../evidence/intervals.csv) · [Asset hashes](../evidence/intervals.sha256)

Difference accumulations. Multiply reference-period means by duration before differencing. Propagate the sum of absolute packing error bounds with the same duration multipliers. Test the total minus rain, snow and graupel separately from the shortwave total minus direct and diffuse.

| Model | Cell-member-hours | Precipitation above tolerance | Maximum remainder, mm | Shortwave outside tolerance |
|---|---:|---:|---:|---:|
| CH1 | 25,255,560 | 0 | 0.0004273 | 0 |
| CH2 | 11,922,792 | 323,641 | 1.533234 | 0 |

Neither product had negative closure beyond tolerance. Keep total authoritative. Account for significant positive residual as unresolved phase. Use a documented partition assumption for the heat and mass model, flagged separately. Avoid assigning that mass to a named hydrometeor without evidence. These two hours do not establish performance during other seasons.

## Interpreting the snowfall-limit bitmap

[Profile comparison](../evidence/snow-limit.csv) · [Additional hashes](../evidence/snow-limit.sha256)

ICON source inspected at revision 4651eb1d07 in the atmospheric physics routines `mo_nwp_diagnosis`, `mo_opt_nwp_diagnostics::calsnowlmt` and `mo_nwp_phy_state`. This identifies the algorithm examined, without establishing the precise build used for the public run. The model searches downward from approximately 8 km for a wet-bulb temperature of at least 1.3 °C. It interpolates a height above sea level. With no crossing the sentinel is −999, encoded as missing. A no-crossing result is consistent with a snowfall limit below the lowest model level. That level is above the model surface. Neither the exact lower altitude nor conditions at a valley road follow from the mask.

Independently reconstruct the threshold test from control temperature, pressure, specific humidity and interface height on 80 levels at +1 h. Check the model surface against the last interface. The rectangle 5.8–10.7° E, 45.7–47.9° N includes both countries and neighbouring areas. The bitmap matched the cold-column test for **all** 88,465 CH1 and 22,110 CH2 cells in the rectangle, of which 24,774 and 6,207 were masked. Across the full native domains 24,699 and 12,131 masked cells had warm levels. Their cause remains unconfirmed.

Preserve the original numeric missing value as NaN and emit a separate diagnostic. Without profiles label the mask as likely below terrain only within the tested area. With profiles distinguish a confirmed absence of threshold crossing from unresolved data. Never replace the limit with zero or the road elevation. Never infer all-snow precipitation from this instantaneous diagnostic. Within the rectangle, 78 of 413 CH1 and 8 of 49 CH2 masked cells with at least 0.1 mm in the preceding hour had predominantly rain. Phase components cover an interval and the diagnostic is instantaneous. The flag needs replication over additional cycles.

## Negative hourly direct radiation

The regional workload exposed a failure missed by the total-minus-components audit. Differencing the +1 and +2 cumulative means in the same cycle yielded negative direct beam values beyond packing error at 354,989 CH1 and 174,000 CH2 cell-member pairs across their full native domains. The respective minima were −18.140625 and −13.765625 W/m². Both published shortwave sums still closed. The cause in the generating model is unknown.

Validate raw closure first. Require nonnegative global and diffuse flux within packing bounds. Project the hourly direct estimate onto [0, global] and put the remainder into diffuse radiation before local shading. Export the change in W/m² as direct_adjustment. This preserves incoming energy on an exposed horizontal surface and changes how much can be shaded. It is a modelling choice with uncertain consequences for shaded sites. Reject inconsistent sums, absent fields and unacceptable negative totals. The negative beam test in tests/test_inputs.py checks both outcomes.

## Forecast-only boundary, forcing version 2

The 182-asset audit above describes revision `8d0ad1e`, which read instantaneous weather at lead zero. Use that revision to reproduce those inventory counts. Version 2 accepts only positive leads for atmospheric and ground weather, including profiles. The grid and interface heights remain static. Hour one holds instantaneous +1 h values constant back to initialization. A cold start sets every layer to the locally adjusted +1 h ground temperature and assumes empty stores. The first hour is therefore particularly uncertain. Thereafter, interpolate continuous fields between adjacent endpoints. Retain the native periods of fluxes, amounts and maxima.

The [paired comparison](../evidence/first-hour.json) used the same 10,175 regional samples, cycle, hours, members and four scenarios. Each new run used 73 assets compared with 91 before, with identical hashes for shared files. Compare the two benchmark outputs for each system with `python tools/first_hour.py before.json after.json`. For the natural scenario the following values compare *forecasts with forecasts*. Differences do not establish skill.

| System | Valid sample-member pairs per hour | Mean absolute skin change at +1 / +2 h (K) | Largest change at +1 h (K) | Crossings of 0 °C at +1 / +2 h | Changed state at +1 / +2 h |
|---|---:|---:|---:|---:|---:|
| CH1 | 111,441 | 0.296 / 0.233 | 2.566 | 10 / 0 | 0 / 0 |
| CH2 | 212,751 | 0.746 / 0.595 | 3.820 | 10 / 0 | 6 / 23 |

Discard earlier restart checkpoints. Rebuild the static network after the portal selection correction. Comparing the rebuilt Rhine and regional tables with the originals showed identical sample values and ordering for those selections.

## Profile sensitivity

Run `python tools/profiles.py examples/regional.toml 2026-12-17T12:00Z` after preparing the network and supplying the archived control forecasts including profiles. The [comparison](../evidence/profiles.json) uses 10,131 supported samples at +1 h. The fifth model level from the bottom was warmer than the lowest at 84 of 112 mapped CH1 cells and 25 of 41 CH2 cells. This simple inversion indicator does not resolve the full vertical structure. Switching from a fixed lapse rate to the local profile changed 2 m air temperature by a mean absolute 0.247 K for CH1 and 0.520 K for CH2. Maxima reached 2.182 K and 5.008 K. Both corrections are individually bounded at 5 K and can differ in sign. No sample switched sides of 0 °C in this comparison. Neither configuration has been independently validated.
