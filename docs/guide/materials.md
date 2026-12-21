# Materials and surface processes

## Selecting a pavement

Balanced uses a fixed set of [physical draws](science.md) with varying asphalt properties. The profiles below describe single mode. Set `execution.ensemble = "single"` and choose `physics.material` to `asphalt`, `heavy_asphalt`, `concrete` or `deck`. Bridges always use the deck profile. Selecting deck explicitly gives all exposed sites a finite deck boundary. Tunnels and covered sections remain masked. The construction is inferred, including when a caller supplies a profile. Check `quality/assumed_construction` and `quality/deck_profile`. These profiles describe idealized control volumes. They do not identify the actual materials in a road section.

| Profile | Layer thickness from the top in m | Conductivity in W/(m K) | Bare albedo |
|---|---|---|---|
| asphalt | 0.02, 0.06, 0.14, 0.36 | 1.5, 1.5, 1.6, 1.6 | 0.12 |
| heavy_asphalt | 0.03, 0.09, 0.20, 0.45 | 1.7, 1.7, 1.6, 1.6 | 0.12 |
| concrete | 0.02, 0.06, 0.14, 0.36 | 2.0, 2.0, 2.0, 1.6 | 0.28 |
| deck | 0.02, 0.04, 0.06, 0.08 | 1.5, 1.5, 2.0, 2.0 | 0.12 |

All layers have volumetric heat capacity 2,000,000 J/(m³ K). All profiles start with emissivity 0.95, aerodynamic roughness length 0.005 m and liquid retention capacity 0.30 mm.

These numerical choices are StradaCast experimental assumptions. The [asphalt study discussed in the project review](https://doi.org/10.1016/j.conbuildmat.2019.05.091) informed the range considered for conductivity and capacity. The precise defaults come from the project. A thin upper cell resolves rapid changes. Thicker lower cells increase thermal storage at modest numerical cost. Heavy asphalt increases storage and upper-layer conductance. The concrete case isolates brighter and more conductive upper material. The deck represents a 20 cm suspended slab with asphalt surfacing. Its lower face exchanges heat with forecast air. Shared heat capacity, emissivity, roughness and retention keep comparisons interpretable in the absence of a construction survey. None of these choices has been calibrated against Swiss road measurements.

## Initial pavement temperature

The default `physics.cold_profile = "damped"` starts the skin and top layer at the local +1 hour ICON ground temperature. In single mode, `physics.cold_profile = "ground"` initializes every layer to that temperature. Both cold profiles start dry and salt free.

The experimental profile keeps the original skin and first layer. For each deeper layer it damps the contrast between local ground and 2 m air temperatures. The 24-hour diffusion length in each material is `sqrt(86400 * conductivity / (pi * heat_capacity))` metres. Following the path from the first layer centre to the target centre, divide the distance in each material by its diffusion length and sum the results to get `s`. The initial temperature is `air + (ground - air) * exp(-s)`. Bridges use deck coefficients.

This approximation uses the envelope of a daily heat wave. It omits phase lag and uses air as an uncertain proxy for background temperature. It can cool a daytime start or warm a nighttime start. It cannot recover earlier rain, snow, salt or subsurface history. Spin-up uses the selected profile only at the start of the earliest cycle. A restart reads the complete stored state and requires matching settings. Use `ColumnModel.initial_state(forcing, points)` to inspect the selected profile.

## Overriding parameters

A TOML table or a Python dictionary replaces only the supplied fields of its named profile. Supply complete arrays of four values when changing a layer property. Passing a constructed Material object supplies every field. For example, the following overrides preserve the deck thicknesses and concrete albedo.

```toml
[execution]
ensemble = "single"

[physics]
material = "concrete"
step_seconds = 30

[physics.concrete]
heat_capacity = [2100000.0, 2100000.0, 2100000.0, 2000000.0]
roughness_m = 0.004

[physics.deck]
retention_mm = 0.15
```

Read the resolved physics in the forecast manifest. Check `quality/layer_depth` for the centre of each control volume in metres below the pavement top. Use the first volume for a shallow pavement comparison only when the sensor definition and depth match. The exposed surface can be snow above pavement.

## Equations and signs

All terms below describe the experimental column-3 model. Positive heat flux enters the column. Temperatures in differences are relative to freezing in °C. Radiation and air density use absolute temperature in K. Water equivalent in mm is numerically equal to mass in kg/m². Thermal state and interval budgets use double precision.

- For each layer with thickness d, conductivity k and volumetric heat capacity c, the areal heat capacity is C = dc. The conductance between adjacent centres is the inverse sum of their half-layer resistances d/(2k). Each face contributes conductance times the neighbouring temperature minus the local temperature, with equal and opposite heat transfer to the neighbour. Multiply the net heat by the step in seconds and divide by C. The bottom is insulated except on decks, where the inward flux is 8 times the air minus bottom temperature in W/m². The explicit stability screen requires the step times the sum of bounding conductances divided by C to be less than one. The upper screening allowance is 150 W/(m² K).
- Absorbed sunlight is (1 − albedo) times locally incident direct, diffuse and reflected radiation. The thermal term is emissivity times incoming longwave minus emissivity times 5.670374419 × 10⁻⁸ times absolute skin temperature to the fourth power. The skin solution linearizes emission and sensible heat around the previous skin temperature. Use the reported interval flux components to compare the integrated budget.
- Sensible exchange is h times air minus skin temperature. The neutral bulk factor is 0.16 divided by the product of ln(10/z₀) and ln(2/0.001), with roughness z₀ in metres. Multiply by dry-air density, 1,005 J/(kg K), wind speed U floored at 0.5 m/s and a stability factor. With R = 19.62 (air − skin)/(absolute air temperature × U²), the factor is 1/(1 + 5R) in stable conditions and √(1 − 12R) otherwise, clipped to 0.2–2. Limit h to 3–90 W/(m² K). These are fixed closure assumptions. They do not resolve street-canyon flow.
- Vapour transfer per second is h/1,005 times the difference between air and saturation specific humidity at the skin. Separate evaporation and sublimation demands depend on exposed liquid, snow, frost and ice. Positive transfer below the brine freezing point deposits frost. Latent heat uses 2.50 MJ/kg plus 0.334 MJ/kg for sublimation or deposition. Precipitation sensible heat uses the wet-bulb temperature relative to 0 °C, water and ice heat capacities of 4,180 and 2,100 J/(kg K) and a zero upper bound on solid precipitation temperature.
- The albedo mixing fraction increases linearly to unity at 2 mm water equivalent. With age a in seconds let E = exp(−a/172800). Snow albedo is 0.55 + 0.25E and density is 100 + 250(1 − E) kg/m³. Fresh snow dilutes the existing age by mass. Snow thermal resistance is depth in metres divided by (0.08 + 0.0004 × density). A diagnostic snow skin is capped at 0 °C. Excess energy can melt available snow. The top pavement cell exchanges latent heat with available surface stores. There is no separate prognostic snow temperature profile.
- Positive phase transfer melts solids and consumes 334,000 J/kg. Negative transfer freezes available liquid. When both phases remain in a salt-free column, the phase calculation returns exactly 0 °C. When a store is exhausted, the remaining energy determines the temperature. For salt mass s and water w in the same units the freezing point is −min(21.1, 63.65s/w) °C for positive w. The solver bisects the coupled mass and temperature residual. No solution concentration or freezing temperature is reported without liquid. Brine chemistry, salt dissolution delay and material-specific salt efficacy remain unresolved.
- The representative traffic multiplier is 1.5 on motorways, expressways and the 8 m and 10 m categories, 0.6 elsewhere. Multiply by 1 from 05 to 20 UTC, excluding 20, and 0.15 otherwise. The natural multiplier is zero. Potential heat uses a minimum nighttime factor of 0.5. The solver partitions it among exposed road, snow and ice. Traffic can export solid mass and compact snow into ice. Liquid above retention drains by a fraction 1 − exp(−step/180) and excess above 3 mm adds immediate drainage. Spray removes up to the multiplier times the pre-drainage film times step/1,200. Clamp losses to the remaining mass and remove salt in proportion to lost liquid. Scheduled ploughing removes the specified fraction of existing snow before new precipitation. Salt actions add g/m² converted to kg/m² at the step boundary.

## Reproducing the checks

Run `python examples/thermal_cycle.py` from an installed checkout. The script drives a pre-wetted approach and bridge with generated cold air, precipitation and a warm interval. It recomputes integrated energy, salt and water residuals independently from the saved endpoint states and fluxes. The script includes four materials, all four scenarios, two integration steps and 10 minute output. It uses no observations. These tests do not estimate treatment effectiveness.

## Replacing a physical process

The Rust trait `Processes` in `native/processes.rs` supplies the reference laws. The integrator in `native/column.rs` owns time stepping, storage, mass limits, phase transfers and budget diagnostics. A source build selects one implementation at compile time for all threads. No Python callback runs inside the time loop.

For example, to study the traffic heat term alone, add the following implementation in `native/processes.rs` and change the existing `Active` alias to the one shown here. Leave the prescribed traffic multiplier and spray calculation unchanged.

```rust
pub(crate) struct NoTrafficHeat;
impl Processes for NoTrafficHeat {
    const VERSION: &'static str = "experimental-no-traffic-heat-1";
    fn traffic_heat(_: f64) -> f64 { 0. }
}

pub(crate) type Active = NoTrafficHeat;
```

Use a new version for each distinct set of laws. Rebuild with `uv run --locked maturin develop --release --locked`. Inspect `restart_contract.engine` in the manifest before comparing two forecasts. Validation rejects a checkpoint made with another engine. Use the same cold start or repeat the full spin-up for both experiments. Keep the source revision, resolved configuration and forcing fixed apart from the change under study.

The reference brine law uses an optional `phase_hint` to locate the equilibrium efficiently. It solves for the liquid mass after phase exchange, allowing for the freezing-point limit. For a transfer of mass `x`, the residual `T − x Lf / C − Tf(w + x, s)` decreases as `x` increases. Here `T` and `C` are the initial temperature and heat capacity of the top layer, `Lf` is the latent heat of fusion and `Tf` is the salt-dependent freezing point. The solver uses the estimate for the first 42 midpoint decisions, retaining the original floating-point arithmetic for constructing each midpoint. It accepts the resulting interval only if the original residual is positive on the left and nonpositive on the right. Monotonicity then guarantees the same decisions as direct bisection, including a root exactly at a midpoint. The final six decisions use the original equation. A failed check or an implementation without a hint uses all 48 direct decisions.

The unit test `one_law_can_change_without_replacing_the_integrator` exercises both choices in one build. With all other heat fluxes balanced, removing 12 W/m² for 60 s lowers the temperature of a top cell with 50,000 J/(m² K) heat capacity by 0.0144 K. Run `cargo test --locked` in the development environment. Additional tests check the radiation derivative, saturation, brine equilibrium and snow ageing.

A replacement must respect the integrator's assumptions. Return radiation together with the negative temperature derivative in W/(m² K). Keep the turbulent exchange coefficient within the stability bounds used by the solver. Return nonnegative drainage and spray demand in kg/m² per step. Salt loss cannot exceed the salt present. The phase solver returns both mass transfer and final temperature. It assumes a 0 °C fresh-water freezing point and monotone brine equilibrium. Recheck stability and conservation when changing these laws. Use a separate Python model implementation for experiments that change state variables or the integration scheme.
