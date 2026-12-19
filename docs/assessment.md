# Independent assessment · 19 December 2026

**Decision. Retain experimental status.** No independent road forecast skill estimate is admissible. Software tests establish that specified calculations execute. They cannot show forecast improvements or safety.

| Question | Evidence | Decision |
|---|---|---|
| Atmospheric inputs | [One SwissMetNet cycle](atmosphere.md) with 3,256 temperature pairs per system. Elevation adjustment reduced CH2 MAE and increased CH1 MAE. Both adjusted ensembles covered under a third of observations in their central 80% intervals. | Check more cycles before changing parameters. These station measurements cannot establish road skill. |
| Pavement temperature, including near freezing | Zero admitted paired station-hours in the pilot. No held-out values examined. | Neither improvement nor regression established for MAE or CRPS. |
| Subzero events | No admitted event or nonevent counts. | Withhold Brier skill, reliability and timing claims. |
| Surface state, snow and ice | No verified target code mapping for this pilot. Model-to-model differences occur in snow and secondary ice storage. | No state or hazard skill claim. Investigate differences before interpreting state frequencies. |
| Traffic and treatment | No compatible maintenance history linked to these sites. | Publish only conditional simulations. Scenario differences cannot quantify treatment effectiveness. |
| Previous service | Documentation references archived road fields. Availability of complete former forecasts with issue times and compatible geometry has not been established. | No comparison to the former service. |

## Evidence needed for a decision

Obtain permission and a reviewed crosswalk linking sensor installation periods to a unique surface, carriageway, structure, depth and treatment context. Review [eligibility criteria](inventory.md) before any comparison. Preserve a blind split by lineage and period before requesting any test values. Use the [frozen protocol](../verification/PROTOCOL.md) and [offline replay](../verification/README.md) to compare the two independent ICON systems on common support with contemporaneous baselines. Include sample losses, uncertainty and regressions. If historical cycles cannot be reconstructed, store complete future cycles and issue times outside the forecast service and collect the corresponding withheld observations later.

Do not set a numerical performance threshold using this exploratory window. Establish any absolute criterion on a separate cohort and confirm it on further independent cases. Completion of a controlled simulation, a synthetic report or a successful package installation does not change this decision.
