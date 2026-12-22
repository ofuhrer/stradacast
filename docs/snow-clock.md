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
