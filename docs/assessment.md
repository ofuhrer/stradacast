# Independent assessment · 19 December 2026

**Decision. Retain experimental status.** No independent road forecast skill estimate is admissible. Software tests establish that specified calculations execute. They cannot show forecast improvements or safety.

**1.0.0 software release.** This earlier assessment still sets the limit on scientific claims. Changes to exposure and optional initialization since that assessment are documented in the [migration guide](guide/release.md). The earlier timings and comparisons apply to the revisions identified below.

## Candidate and scope

This assessment concerns [0.1.0rc1](https://github.com/ofuhrer/stradacast/commit/a94e047c3be20e0e9a20bf55f7d66cc65c41b815), column-2, forcing and parameter sets 2, classification 1, and the [frozen evaluation protocol](../verification/PROTOCOL.md). The protocol predates the candidate. The [installation and compatibility tests](builds.md) used synthetic road weather. The [national measurements](national.md) used earlier builds and evaluated runtime. The [real-input pilot](builds.md#real-input-regression-check) reproduced the preview forecasts for both systems on 74 road samples. None of these tests supplies independent road outcomes.

For both CH1 and CH2 the independent road sample is empty. There are no eligible paired differences or confidence intervals for a Swiss or Liechtenstein region, season, initialization, lead, structure or maintenance scenario. No road observations were used for initialization, training or calibration.

| Question | Evidence | Decision |
|---|---|---|
| Atmospheric inputs | [One SwissMetNet cycle](atmosphere.md) with 3,256 temperature pairs per system. Elevation adjustment reduced CH2 MAE and increased CH1 MAE. Both adjusted ensembles covered under a third of observations in their central 80% intervals. | Check more cycles before changing parameters. These station measurements cannot establish road skill. |
| Pavement temperature, including near freezing | Zero admitted paired station-hours in the pilot. No held-out values examined. | Neither improvement nor regression established for MAE or CRPS. |
| Subzero events | No admitted event or nonevent counts. | Withhold Brier skill, reliability and timing claims. |
| Surface state, snow and ice | No verified target code mapping for this pilot. Model-to-model differences occur in snow and secondary ice storage. | No state or hazard skill claim. Investigate differences before interpreting state frequencies. |
| Traffic and treatment | No compatible maintenance history linked to these sites. | Publish only conditional simulations. Scenario differences cannot quantify treatment effectiveness. |
| Previous service | Documentation references archived road fields. Availability of complete former forecasts with issue times and compatible geometry has not been established. | No comparison to the former service. |

## Controlled forecast comparisons

The [single-factor study](sensitivity.md) reproduced both systems’ pavement temperatures from the archived inputs, then tested six changes. Direct shadows had the largest average effect in the Rhine valley. In the exploratory high-elevation case, replacing the ground start with an air-temperature start changed the subzero probability at 291 of 5,132 CH1 sample-hours and 299 of 5,132 CH2 sample-hours. The [offline scorecard](../verification/README.md) supports paired comparisons with the full native ensembles or a road control forecast once eligible road observations are available. The differences alone cannot identify the better model.

## What remains unmeasured

- **Geometry and exposure.** Test paired errors on open, shaded and bridge sites with verified structure and surface associations. The terrain inventory measures coverage only.
- **Downscaling.** The air-temperature differences above vary by forecast system. Check the adjusted pavement forecasts against the same independent station-hours as the native temperature baselines.
- **Initialization.** Compare a dry start and a prior forecast on identical valid times. Restart reproducibility tests only establish numerical consistency.
- **Ensembles.** Compare control and ensemble-mean errors on the same cases. Assess CRPS, subzero Brier score and reliability with the complete ensembles. No scenario frequencies or calibration claims are justified.

## Evidence needed for a decision

Obtain permission and a reviewed crosswalk linking sensor installation periods to a unique surface, carriageway, structure, depth and treatment context. Review [eligibility criteria](inventory.md) before any comparison. Preserve a blind split by lineage and period before requesting any test values. Use the [frozen protocol](../verification/PROTOCOL.md) and [offline replay](../verification/README.md) to compare the two independent ICON systems on common support with contemporaneous baselines. Include sample losses, uncertainty and regressions. If historical cycles cannot be reconstructed, store complete future cycles and issue times outside the forecast service and collect the corresponding withheld observations later.

Do not set a numerical performance threshold using this exploratory window. Establish any absolute criterion on a separate cohort and confirm it on further independent cases. Completion of a controlled simulation, a synthetic report or a successful package installation does not change this decision.
