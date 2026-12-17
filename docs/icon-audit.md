# Open ICON-CH feasibility audit

[Return to the literature review](road-weather-review.md) · 17 December 2026 · Source: MeteoSwiss

This audit checked what a Python road model can obtain through the public service. It used no observation data or private forecast archive. It covers **one** model initialization, **one** lead and both domains. It establishes a reproducible test design and preserves the numerical summaries. The source files expire, so recreating this exact sample requires an independent copy of those GRIBs.

## Findings

| Check | ICON-CH1-EPS | ICON-CH2-EPS |
|---|---:|---:|
| Reference and valid time, UTC on 17 Dec 2026 | 06 → 12 | 06 → 12 |
| Requested variables found in both asset types | 14 of 14 | 14 of 14 |
| Control member in decoded control total | 0 | 0 |
| Members in decoded perturbed files | 1–10 | 1–20 |
| Grid cells per member | 1,147,980 | 283,876 |
| Perturbed cell-member pairs checked | 11,479,800 | 5,677,520 |
| Maximum absolute shortwave closure error, W m⁻² | 0.00390625 | 0.00390625 |
| Minimum precipitation remainder, nominal kg m⁻² | −0.000549 | −0.000488 |
| Maximum precipitation remainder, nominal kg m⁻² | 0.000549 | 7.172363 |
| Pairs with absolute precipitation remainder above 0.001 | 0 | 239,708 (4.22%) |

The denominator includes **all** cells, including dry cells and areas outside Switzerland. These are six-hour fields. A domain maximum is not a claim about a particular road. No hourly increments, terrain corrections, forecasts at other leads or control-component closures were tested.

**Member identity.** The [user guide](https://opendatadocs.meteoswiss.ch/e-forecast-data/e2-e3-numerical-weather-forecasting-model) describes a control and an ensemble option. In this sample the perturbed GRIBs excluded member 0. Message order was unsorted, beginning with 5, 8, 10 for CH1 and 9, 18, 10 for CH2. Request both types, read member identifiers, check for duplicates or missing values and form the union once. Recheck this on each deployment.

**Accumulations.** The CSV standard-unit column uses rate labels for several accumulated products. Local ecCodes 2.50.1 decoded `TOT_PREC`, `SNOW_GSP` and `GRAU_GSP` as kg m⁻², but `RAIN_GSP` as kg m⁻² s⁻¹. All four carried `stepType=accum` and bounds 0–6 h. The CH1 raw-number agreement strongly supports treating these as accumulated amounts in this sample. Do not multiply the rain values by 21,600. Confirm producer semantics when implementing the decoder. The CH2 remainder is far too large in some cells to dismiss as packing noise. No causal attribution was established. Test multiple hours and regimes and seek producer clarification before assigning it a phase.

**Radiation.** The three shortwave fields and downward longwave had `stepType=avg` and bounds 0–6 h. Some local parameter names were unknown to the installed definitions. Use STAC variable identity, GRIB metadata and matching local definitions together. The shortwave sum supports a common projection and averaging period. It does not establish which terrain corrections have already been applied.

## Evidence files

- [Selected parameter rows](evidence/icon-parameters.csv) contain 32 identical entries from the [CH1 collection](https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-forecasting-icon-ch1) and [CH2 collection](https://data.geo.admin.ch/api/stac/v1/collections/ch.meteoschweiz.ogd-forecasting-icon-ch2). The producer’s original unit labels are preserved. The presence of a field in the catalogue does not guarantee availability for every lead or member.
- [Asset manifest](evidence/icon-assets.csv) lists 56 successful STAC lookups. Of these, 18 GRIB files were downloaded and decoded. Only these have SHA-256, temporal bounds and message-order data. Temporary signed URLs and raw GRIBs are omitted.
- [Closure by member](evidence/icon-residuals.csv) gives the underlying counts and residual statistics for 30 perturbed members. Means are unweighted over native cells. The CH2 maximum was in member 12. The 0.001 threshold is an audit diagnostic, with no operational significance.

## Repeat with a fresh cycle

Use a complete, unexpired cycle common to both models. Retrieve each collection’s current parameter CSV from its assets. Adapt the following example body for each variable, collection and boolean and POST JSON to the [STAC search endpoint](https://data.geo.admin.ch/api/stac/v1/search). The literal timestamp here identifies the historical sample.

```json
{
  "collections": ["ch.meteoschweiz.ogd-forecasting-icon-ch1"],
  "forecast:reference_datetime": "2026-12-17T06:00:00Z",
  "forecast:variable": "TOT_PREC",
  "forecast:perturbed": true,
  "forecast:horizon": "P0DT06H00M00S"
}
```

For each of `TOT_PREC RAIN_GSP SNOW_GSP GRAU_GSP ASOD_S ASWDIR_S ASWDIFD_S ATHD_S T_2M TD_2M U_10M V_10M PS T_G`, check returned properties and asset identity. Decode the first eight perturbed files and control total for each model. For example, inspect `grib_get -f -p shortName,units,stepType,startStep,endStep,number,minimum,maximum FILE`. With the ecCodes Python interface read each message’s values in native order. Match grid, member and period before subtraction. The sample files were aligned in member order within each group, checked before calculation.

```python
# Arrays for one matched member. No interpolation, rescaling or clipping.
p = TOT_PREC - RAIN_GSP - SNOW_GSP - GRAU_GSP
s = ASOD_S - ASWDIR_S - ASWDIFD_S
summary = (p.size, p.min(), p.max(), abs(p).mean(),
           (abs(p) > 0.001).sum(), abs(s).max(), abs(s).mean())
```

For implementation, extend this check to consecutive leads with interval conversion, control members, packing precision and the actual pilot road domain. Verify cycles around low sun, mixed-phase precipitation, strong convection and calm dry nights. Keep the original field identifiers, definitions version and ingestion time to distinguish input changes from physics changes.
