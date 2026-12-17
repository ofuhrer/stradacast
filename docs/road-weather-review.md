# Forecasting Swiss road surface conditions from open ICON ensembles

**Literature review and design options for a Python package · 17 December 2026**

[Swiss precedent](#1-swiss-precedent) · [Model comparison](#2-model-comparison) · [Energy and mass](#3-energy-and-mass) · [Open ICON forcing](#4-open-icon-forcing) · [Road geometry](#5-road-geometry) · [Initialization](#6-initialization) · [Ensembles](#7-ensembles) · [Verification](#8-verification) · [Implementation](#9-implementation) · [Scope and sources](#10-scope-and-sources)

## Decision in brief

Start with **untreated, exposed, paved roads**. Predict pavement temperature, amounts of liquid water, frozen film, deposited frost and snow, and the processes that created them. Give a time window and a fraction of ensemble members for each event. Cold dry asphalt, refreezing water, and falling snow can have identical temperatures and require different forecasts. Neither vehicle grip nor the state of a salted lane is identifiable from weather and geometry alone.

Three actions have particularly high value.

1. **Preserve the forecast inputs first.** The public feed is short-lived. Save member-resolved forcing for candidate corridors, with as-issued timestamps and enough surrounding grid cells for alternative interpolation. The [open-data audit](icon-audit.md) found usable radiation components, separately packaged controls, and a substantial unexplained precipitation residual in one CH2 cycle.
2. **Run a controlled comparison.** Build a two-temperature pavement model with a conservative water and phase budget. Compare it with FMI RoadSurf driven by exactly the same forecast history, with observation paths disabled. Retain raw ICON ground temperature and air temperature as baselines. Add a thin-layer conduction model if the simple scheme misses the timing of cooling or thaw. Make model complexity earn its cost, especially at night near freezing.
3. **Treat the initial state as a scientific question.** A few hours can be enough to change surface temperature while snow, trapped water or a cold road base still carry memory of earlier days. Run a continuous road simulation from prior public forecasts and preserve restart states. Measure sensitivity to alternative starts separately for temperature and each store.

**Input boundary.** I interpret the requirement as allowing the published ICON forecasts themselves, including the upstream assimilation inherent in producing them, and static geographic and engineering descriptions such as swisstopo terrain or a supplied road centreline. Use positive forecast leads for dynamic inputs. Exclude separate analyses, reanalyses, station, vehicle, camera and radar feeds, thermal maps, measured salt or traffic, and sensor-derived site climatologies. No observation-based initialization, tuning, learned correction, threshold fitting or probability calibration. Published physical laws and generic material properties are model assumptions. No local measurements become parameters. Observations enter a separate verification process only. A literal ban on any upstream measurements would also rule out ICON and survey-derived terrain.

## 1. Swiss precedent

There is a remarkably direct Swiss starting point.

- [Urs Keller, SMA Arbeitsbericht 133 (1985), *Grundlagen zur Prognose von Strassenvereisung*](https://www.meteoswiss.admin.ch/dam/jcr%3A7830226e-9df3-43f9-b078-787025b59b36/arbeitsbericht133.pdf) traces the winter road forecast back to 1959. Its event-based approach is useful for building a test catalogue. Separate freezing precipitation, snow, freezing of existing moisture and deposited frost.
- [Daniel Bättig (2008), *The Road Temperature Forecast Tool*, TRB E-C126, paper Weather08-009](https://onlinepubs.trb.org/onlinepubs/circulars/ec126.pdf#page=61) describes the Bern University of Applied Sciences and MeteoSwiss system. A one-dimensional heat equation with a surface flux boundary, phase-change energy and surface reservoirs supported interactive 24-hour scenarios. Local horizon, shade and elevation entered the calculation. The profile used measured temperatures at the surface and 7 cm plus a seasonal value at 70 cm. In the example on pp. 55–56 the authors attribute a poor first two hours to the initial profile. Replace those observations with forecast-driven ground memory. The original display distinguished dry, wet, ice, snow and hoar frost and gave ice priority when snow and ice coexisted. Its dry-road albedo of 0.17 and snow-dependent increase are useful sensitivity cases.
- [Letestu & Keller (2010), *The new Road Forecast Tool (RFT) and its data management*](https://sirwec.org/wp-content/uploads/2022/04/Quebec-D-03.pdf) describe regional guidance refined at road stations, editable COSMO-7 fields, observations, initialization and hourly temperature and condition outputs. Moving from regions to station targets made verification more direct. Retain the separation of regional weather and local road physics. Forecaster intervention, station initialization and filtered predictors cannot be assumed here.
- [ASTRA 86214 (2015), *Strassenwetterszenarien*](https://www.astra.admin.ch/dam/it/sd-web/prfzIodqdLEc/astra_86214_strassenwetterszenarien2015v100.pdf#page=11) supplies Swiss terminology and event sequences. Clearing after rain and cooling after thaw both lead to refreezing. Supercooled drizzle under low cloud is a distinct problem. Use these scenarios as requirements for what a model must distinguish or explicitly leave unresolved.

These records establish historical designs. They do not establish the last production configuration, discontinuation date, or the skill of the former service. This review proposes an independently testable successor.

### What the forecast should mean

| Output | Physical evidence within a member | Interpretation and limit |
|---|---|---|
| Pavement temperature and crossing times | Temperature at the declared depth, with surface and buried values distinct | Exposed skin, snow surface and asphalt under snow can differ. |
| Dry, damp or wet | Retained water, free liquid and recent fluxes | Separate pore retention from free film. A rain flag alone misses dew and drying. |
| *Eisglätte* potential | A pre-existing liquid store freezes and ice survives | Trace water from earlier rain, thaw or condensation. |
| *Reifglätte* potential | Net vapour deposition onto a subfreezing surface with persistent deposit | Fog-droplet impaction and freezing fog need additional physics. |
| *Glatteis* potential | Incoming liquid and sufficient energy extraction to freeze it on contact | Report liquid-on-cold-road potential separately from an atmospheric freezing-rain diagnosis. |
| *Schneeglätte* and slush potential | Surviving snow or graupel, plus liquid for a mixed state | Snowfall aloft does not imply road accumulation. Compaction and ploughing are unknown. |
| Unresolved | Missing forcing, uncertain precipitation phase, unsuitable structure or fragile initial state | Do not silently turn unavailable or ambiguous forecasts into dry classifications. |

Publish continuous stores in kg m⁻² (numerically mm water equivalent), plus nonexclusive process flags, duration and quality flags. A summary class is a display choice. Preserve co-occurrence, for example snow over refrozen ice. Specify numerical trace tolerances separately from user-defined reporting thresholds. No universal threshold for unsafe grip follows from a water equivalent.

## 2. Model comparison

### What the published evidence supports

| Study or family | Evidence and dependence on observations | Consequence for the package |
|---|---|---|
| [Sass 1992](https://journals.ametsoc.org/abstract/journals/apme/31/12/1520-0450_1992_031_1499_anmfpo_2_0_co_2.xml) and [1997](https://journals.ametsoc.org/view/journals/apme/36/6/1520-0450_1997_036_0801_anfsft_2.0.co_2.xml), Denmark | Heat diffusion and energy balance developed into a site forecasting system for several causes of slippery conditions. Local observations and atmospheric adjustments contribute to operational performance. | Implement causes explicitly. Avoid equating any negative road temperature with ice. |
| [Crevier & Delage 2001, METRo](https://collaboration.cmc.ec.gc.ca/science/rpn/publications/pdf/METRo_JAM2001.pdf) | Observation-based road profile, overlap period adjusting radiation and free forecast. Three Ontario sites over three months, about half of temperature errors within ±2 K and nighttime RMS error about 2 K. Coupling mattered especially early. | Strong reference for fluxes, pavement and liquid/solid budgets. Its published accuracy is a poor prior for an uncoupled Swiss implementation. |
| [Yang, Yun & Sung, TRB E-C162, pp. 455–458](https://onlinepubs.trb.org/onlinepubs/circulars/ec162.pdf#page=479) and [Song 2014](https://doi.org/10.7843/kgs.2014.30.11.17) | Korean work illustrates reduced thermal models and comparisons against other energy-balance calculations. The TRB paper discusses force–restore and road/subsurface temperatures. | A reduced model is a credible thermal comparator. Add water mass and finite latent heat before making claims about state. |
| [Kangas, Heikinheimo & Hippi 2015](https://doi.org/10.1002/met.1486) and [Karsisto 2024, RoadSurf 1.1](https://doi.org/10.5194/gmd-17-4837-2024) | FMI distinguishes the operational system from the published library. The latter has a ground column, turbulent and radiative fluxes, traffic terms and several water stores. The hindcasts reported in 2024 used 48 h of observed initialization with forecast radiation. | Best accessible comparison implementation. Match output depth, keep its approximations visible and disable coupling. The open library omits the operational condition and friction diagnosis. |
| [Karsisto et al. 2016](https://doi.org/10.1002/met.1574), [Karsisto, Tijm & Nurmi 2017](https://doi.org/10.1175/WAF-D-16-0158.1), [Karsisto & Lovén 2019](https://doi.org/10.1175/WAF-D-18-0167.1) | Radiation adjustment, intercomparison and mobile assimilation quantify why local information matters. Across 321 Dutch stations in a winter test the KNMI model slightly outperformed FMI’s. Local adaptation and initialization complicate transfer. | Compare equal forcing, initialization information and sensor depth. Report the first few hours separately. Exclude the sensor-dependent enhancements. |
| [Opara & Zieliński 2017](https://doi.org/10.3846/bjrbe.2017.30) | METRo sensitivity at one Warsaw station over two years. A seven-day mean air temperature and a lead-in simulation gave an additional first-hour error averaging 1.2 °C, declining with time. Their historical weather experiment is less restrictive than ours. | Direct motivation for forecast-only preconditioning. The additional error is neither total MAE nor a universal warm-up prescription. |
| [Toivonen et al. 2019](https://doi.org/10.5194/gmd-12-3481-2019) | Continuous HCLIM–RoadSurf simulation, 25 Finnish stations, 2002–14, no in-situ road initialization. Mean monthly temperature bias −0.3 °C and MAE 0.9 °C in the monthly comparison. Ice and snow tended to be too frequent, water too rare. | Strong evidence that continuous model forcing can sustain the road state. Climate statistics cannot establish hourly event skill. Missing maintenance matters even when mean temperatures look good. |
| [Sokol et al. 2017, METRo-CZ](https://doi.org/10.1016/j.atmosres.2016.12.010) | Propagated correlated perturbations based on forecast errors through a road model. | Preserve the physical covariance in each native ICON member. Omit the fitted error generator. |

### Which additional physics is worth the cost?

**Snow cover.** [Bouilloud & Martin 2006](https://doi.org/10.1175/JAM2350.1) coupled a pavement version of ISBA to Crocus. Thermal contact changes as water appears at the road–snow interface. [Bouilloud et al. 2009](https://doi.org/10.1175/2009JAMC1900.1) used analysis and forecast forcing in France. Their temperature evaluation excluded days with observed or predicted road snow, and snow verification had different observational support. A thin snow bucket can represent melt energy and albedo on intermittently covered roads. Persistent Alpine snow requires snow cold content, insulation, liquid retention and separate interface and snow-surface temperatures. A detailed snow model adds poorly constrained state if actual clearance is unknown.

**Bridges.** [Greenfield & Takle 2006, BridgeT](https://doi.org/10.1175/JAM2356.1) simulated concrete deck temperatures and frost by heat and mass transfer. Exposure underneath and a finite deck change storage and heat exchange. For a bridge, replace the deep-ground condition with a second exposed boundary. A permanent negative temperature offset misses reversals under sunshine, wind or warm under-deck air.

**Traffic, drainage and treatment.** [Denby et al. 2013, NORTRIP part 2](https://doi.org/10.1016/j.atmosenv.2013.09.003) links moisture, salt and traffic in a road-dust application. [Khalifa et al. 2018](https://doi.org/10.1016/j.uclim.2017.09.003) separate traffic-related energy processes in an urban model. [Fujimoto et al. 2014](https://doi.org/10.1016/j.coldregions.2014.06.001) and [Fujimoto 2026](https://doi.org/10.1016/j.coldregions.2026.104924) address salting and moving vehicles, including changes to snow and ice. Heat, displacement, tyre spray, compaction and dilution are distinct effects. Fixed traffic heat cannot stand in for all of them. Keep the base scenario explicitly free of maintenance and imposed traffic. Optional prescribed scenarios can bound sensitivity, with no measured operations. A future brine model needs salt mass, dissolved fraction, dilution, drainage and a concentration-dependent liquidus.

**Statistical alternatives.** [Kršmanc et al.](https://doi.org/10.1002/met.1305) illustrate statistical temperature prediction. [Karsisto et al. 2026](https://doi.org/10.1175/JAMC-D-25-0189.1) trained on several years of road stations, reporting 17–34% reductions in near-zero temperature errors in their study. Such gains depend on observations entering training. Even offline residual correction violates the input boundary and can leave temperature inconsistent with ice mass. A surrogate trained solely on physical simulations could later accelerate a costly solver. It inherits the teacher’s errors.

### Reuse or write the physics?

| Option | Strength | Main cost or failure mode | Role |
|---|---|---|---|
| ICON 2 m and ground proxies, simple thresholds | Cheap, transparent | Land-surface snow, soil moisture and albedo can be quite different from asphalt. No road memory. | Mandatory baselines |
| Single slab or force–restore | Very few parameters, fast network runs | A single relaxation scale cannot represent a deep winter cold spell and rapid skin cooling equally well. | Diagnostic and performance baseline |
| Two thermal nodes plus stores | Minimum independently evolving surface and base, easy to audit | Effective thickness and exchange are assumptions. A thin snow representation fails in prolonged cover. | First original candidate |
| Multilayer finite volume plus stores | Explicit materials, sensor depth and deck boundary | Needs geometry, material priors and numerical tests | Reference solver if sensitivity justifies it |
| RoadSurf via Python or Fortran | Established physics and a published implementation | Initialization, empirical storage rules, restart and deployment need review | Independent benchmark and candidate backend |
| Dedicated snow, bridge, urban or brine model | Addresses a clearly defined physical omission | High input cost, ambiguous state on managed roads | Separate opt-in extensions |

The most direct way to reuse existing code is [FMI’s MIT-licensed RoadSurf-Python research port](https://github.com/fmidev/RoadSurf-Python/tree/61b5ee1864e1d5b6e2cdafce67a2dc9544520335). FMI describes an LLM-assisted conversion. The inspected [example driver](https://github.com/fmidev/RoadSurf-Python/blob/61b5ee1864e1d5b6e2cdafce67a2dc9544520335/src/main.py) uses a 30 s step, 48 h of initialization and coupling enabled. Write a new forecast-only driver, omit observed arrays or use documented missing values, disable coupling and relaxation, and test that observation substitution cannot change outputs. Audit seasonal constants, traffic, internal clocks and initialization too. The port is a research reference. Compare prescribed synthetic cases and identical ICON series against the [MIT Fortran implementation](https://github.com/fmidev/RoadSurf/tree/9920437ce82653d495a7ff6b7fd5c6d9a0544a91) before choosing one. No equivalence test has been run here.

RoadSurf 1.1 reports the mean of its first two layers by default and exposes a depth option. Its water store includes pore water and its exported ice store can decay faster through traffic wear than the other internal ice store. Preserve the native definitions in comparisons. A reported millimetre of stored water need not be a millimetre of free water on the wheel track.

## 3. Energy and mass

This section gives a proposed minimal model derived from the balances in Bättig, METRo and RoadSurf. It is a design for testing, with no fitted Swiss coefficients.

### Thermal hierarchy

Use SI units, absolute temperature for radiation and positive heat flux **into** the surface. For a road of unit area, let surface and base heat capacities be $C_s,C_b$ in J m⁻² K⁻¹, temperatures $T_s,T_b$, and conductances $g_{sb},g_{bd}$ in W m⁻² K⁻¹. The deep boundary is $T_d$. A two-node balance is

$$
C_s\dot T_s = (1-\alpha)K_\downarrow
+ \epsilon(L_\downarrow-\sigma T_s^4)
+ H + Q_v + Q_p + Q_{tr}
+ g_{sb}(T_b-T_s) + L_f(F-M),
$$

$$
C_b\dot T_b = g_{sb}(T_s-T_b)+g_{bd}(T_d-T_b).
$$

Here $F,M$ are freezing and melting mass rates, $L_f$ is latent heat of fusion, $K,L$ are **incident** shortwave and longwave after local corrections. The emissivity multiplies both absorbed and emitted thermal radiation in the grey-surface approximation. The internal conductive terms cancel when summed.

- **One slab.** Hold the base temperature fixed or slowly varying. A slab capacity is volumetric heat capacity times thickness. Compute the flux balance each step. Omitting storage altogether gives a radiative equilibrium diagnostic that responds unrealistically fast at sunset.
- **Force–restore.** A reduced alternative is $\dot T_s = aQ_{ext}-\omega(T_s-T_{ref})$, where $a$ is inverse effective areal heat capacity and $\omega$ a restoring rate related to the diurnal cycle. Specify the reference temperature from forecast history. Do not also include the conductive flux that the restoring term replaces. Cheap, but phase lag and response to long cold spells are prescribed.
- **Two nodes.** Let the base evolve. For neighbouring homogeneous layers use $g_{ij}=[d_i/(2k_i)+R_c+d_j/(2k_j)]^{-1}$, where $d$ is thickness, $k$ conductivity and $R_c$ interfacial resistance. State whether the first node represents a thin layer average or an actual skin. Use a surface reconstruction for fluxes if the first cell is thick.
- **Layered column.** Solve $c_v\partial_t T=\partial_z(k\partial_zT)$ on a grid finer at the top. Use the same external fluxes and water module, with a surface half-cell or an explicit skin boundary. Compare a sufficiently deep insulated base with a slowly varying forecast-derived lower temperature. Heat storage in an insulating snowpack is a separate layer problem.

[Sen & Roesler 2019](https://doi.org/10.1016/j.conbuildmat.2019.05.091) found asphalt-core conductivity of 1–3 W m⁻¹ K⁻¹ and volumetric heat capacity of 0.7–3 MJ m⁻³ K⁻¹ at five US locations. That spread motivates **sensitivity experiments**, not importing a local fit. For an illustrative homogeneous case choose $k=2$ W m⁻¹ K⁻¹ and $c_v=2$ MJ m⁻³ K⁻¹. Then thermal diffusivity is $10^{-6}$ m² s⁻¹. The e-folding depth for a sinusoid of period $P$, $\sqrt{(k/c_v)P/\pi}$, is 0.166 m for one day and 0.439 m for seven days. That contrast explains why a fixed temperature a few centimetres down will suppress the night-time cycle.

A trial two-node discretization could use 0.02 m over 0.20 m, then compare against a refined column extending beyond 1 m. These are effective numerical thicknesses. Do not infer Swiss road construction from them. Vary albedo, emissivity, thickness, diffusivity, heat capacity, traffic assumptions, aerodynamic exchange and drainage independently where physically possible. Preserve consistent pairs of conductivity and capacity.

### Fluxes that matter near zero

| Term | Minimal closure | Failure to test |
|---|---|---|
| Sunlight | Direct beam with horizon mask, diffuse sky contribution and optional surroundings reflection. Let albedo increase with snow cover. | Dark bare asphalt absorbs much more than snow-covered land. A tiny snow trace should not whiten the whole segment. |
| Thermal radiation | Use downward ICON longwave, a terrain-view adjustment and emission at the simulated road temperature. | Cloud and fog errors, cold sky versus warm surroundings, double-counted terrain. |
| Sensible heat | $H=\rho c_p C_H U_{eff}(T_a-T_s)$. Use a bulk exchange closure consistent with wind and temperature heights. | A constant coefficient can overmix a calm inversion. Compare neutral and stability-dependent exchange, including a defined calm-wind limit. |
| Vapour exchange | $J=\rho C_E U_{eff}[q_a-q_{sat}(T_s,p)]$, positive towards the road. Use $Q_v=L_vJ$ for liquid or $L_sJ$ for ice. | Limit losses to available mass and apply the same limit to energy. Allow condensation or deposition on a dry surface. |
| Precipitation sensible heat | $Q_p=\sum_j P_j c_j(T_{p,j}-T_s)$, with precipitation mass rate $P_j$ and a documented hydrometeor temperature assumption, e.g. wet-bulb as a proxy. | Rain cooling, subzero snow and latent heat of freezing are separate. Avoid duplicate heat if precipitation enters as enthalpy. |
| Traffic | Start with $Q_{tr}=0$. Track displacement or removal separately from energy. | A warm busy corridor can behave differently from an exposed test pavement. |

Derive humidity from dew point and pressure using the producer’s dew-point convention. Evaluate saturation over **ice** for a frost test and over liquid for water exchange, following [Murphy & Koop 2005](https://doi.org/10.1256/qj.04.94). A subzero road can be colder than the frost point while warmer than the liquid dew point. Where both phases exist, partition exchange by exposed area or specify which surface is exposed. Applying two full-area fluxes would double the supply.

### Water and phase transitions

Use four nonnegative stores $W,I,S,D$ for liquid, frozen film, snow water equivalent and vapour deposit. For a simple exposure with no lateral inflow,

$$
\frac{d}{dt}(W+I+S+D)=P_{liq}+P_{sol}+J-R-A.
$$

Here $R$ is drainage and $A$ is explicit removal such as spray or export. Melting, freezing and internal transfers cancel. Keep a separate record of how the ice formed. Represent retained liquid by a small capacity, then drain the excess with a finite timescale. The capacity and timescale are scenario parameters. Test near-instant drainage as a competing limit. Separate pore retention from surface pooling if the model is used for road wetness. Meltwater from roadside snowbanks and flowing water across a road are missing sources.

**A conservative first solver** can treat the thin surface stores and slab as being in thermal equilibrium. Define enthalpy relative to fully frozen water and pavement at 0 °C. For total surface mass $m$ and liquid mass $W$, one consistent definition is

$$
E=[C_s+c_i(m-W)+c_w W](T_s-T_0)+L_f W,\qquad T_0=273.15\,\mathrm{K}.
$$

Update enthalpy with non-phase energy, internal conduction and enthalpy carried by entering and leaving mass. For example, liquid rain brings $L_f+c_w(T_p-T_0)$ per kilogram and ice brings $c_i(T_p-T_0)$. Vapour exchange includes the enthalpy of the transferred condensed phase and its vapour latent heat. In this formulation omit the separate precipitation sensible and freezing/melting terms already accounted for. Recompute temperature and phase from the **updated** mass and energy.

| Energy regime | Equilibrium result for fresh water |
|---|---|
| $E<0$ | All frozen, $T_s=T_0+E/(C_s+c_i m)$ |
| $0\le E\le L_f m$ | Coexistence at $T_0$, $W=E/L_f$ |
| $E>L_f m$ | All liquid, $T_s=T_0+(E-L_fm)/(C_s+c_wm)$ |

For zero mass the formula reduces to sensible storage. Allocate freezing to film, deposition to frost, and fresh solid precipitation to snow. Specify how mixtures melt, for instance proportional to their solid masses in this minimal model. Keep drainage and the energy removed with it consistent. A common temperature with equilibrium phase partitioning precludes retained supercooled liquid, porous non-equilibrium freezing, strong gradients through snow and salt effects. Flag those limits.

**Scale check.** Freezing 0.2 mm of retained water releases about 66.8 kJ m⁻². At a constant net loss of 50 W m⁻², starting at the melting point and neglecting other changes, freezing takes about 22 minutes. A diagnostic rule that immediately freezes an hour of rain can be badly wrong. In the 2 cm example above a 20 W m⁻² imbalance maintained for an hour would change an isolated dry slab by 1.8 K. This is why both radiation and the ground heat flux matter.

### Time integration and tests

For explicit diffusion in a uniform layer require $\Delta t\le\Delta z^2/(2\kappa)$, where $\kappa=k/c_v$. At 1 cm and the diffusivity above the bound is 50 s. The surface may be more restrictive because exchange and radiation also contribute. Prefer backward Euler with a tridiagonal column solve, iterations for surface fluxes and phase, and a convergence test. Compare 30, 60 and 300 s substeps against a finer reference before selecting a step. Implicit stability alone does not ensure timing accuracy.

Require analytic tests for harmonic half-space damping and phase, an isothermal no-flux column, a two-layer resistance in series, mass-limited evaporation, a known melt pulse, dew and frost, and complete drainage. Check energy and mass residuals every step including boundary fluxes. Add identical-run versus split-restart tests, convergence through sunrise, a no-water cold case, and symmetry of identical decks with identical boundary forcing.

## 4. Open ICON forcing

The [MeteoSwiss open-data documentation](https://opendatadocs.meteoswiss.ch/e-forecast-data/e2-e3-numerical-weather-forecasting-model) and the two public STAC parameter lists support the following design. The [audit and CSV evidence](icon-audit.md) distinguish advertised fields from files actually decoded.

| Public product | Grid spacing | Members including control | Cycle | Last lead | Output | Typical delay from run start |
|---|---:|---:|---:|---:|---:|---:|
| ICON-CH1-EPS | ~1 km | 11 | 3 h | 33 h | hourly | ~120 min |
| ICON-CH2-EPS | ~2.1 km | 21 | 6 h | 120 h | hourly | ~210 min |

These are nominal horizons from initialization. Available future hours at issue time are shorter. Individual assets can arrive out of order. A 06 UTC CH1 run released at 08 UTC already has two elapsed forecast hours. Check actual publication times and complete member sets. Freeze the reference cycle before requesting individual fields. Do not combine variable-by-variable “latest” responses.

| Need | Native fields common to both lists | Transformation and constraint |
|---|---|---|
| Air temperature, moisture, pressure | `T_2M`, `TD_2M`, `PS` | K, K, Pa. Obtain vapour pressure or mixing ratio before spatial adjustment. Use surface pressure rather than sea-level pressure. |
| Wind | `U_10M`, `V_10M` | Interpolate components in a common frame, compute speed, then apply exposure and reference-height treatment. |
| Solar | `ASWDIR_S`, `ASWDIFD_S`, `ASOD_S` | Recover interval means. The first two summed to the third within 0.004 W m⁻² in the sampled running means. Use the direct component as a horizontal contribution for the horizontal model. |
| Infrared | `ATHD_S` | Recover interval downward flux. Net `ATHB_S` includes the model surface. Recompute emission over the road. |
| Precipitation | `TOT_PREC`, `RAIN_GSP`, `SNOW_GSP`, `GRAU_GSP` | Difference accumulations. Check closure against total before partition. `TOT_PR` is an instantaneous rate, unsuitable as a direct substitute for the accumulation. |
| Ground comparison | `T_G`, optionally `T_SO`, `H_SNOW`, `W_SNOW` | Positive-lead ground temperature for baseline and deep-prior experiments only. Natural snow and soil states are not road stores. |
| Geometry and profiles | `CLON`, `CLAT`, `HSURF`, land/lake fractions, optionally `HHL`, `T`, `P`, `QV` | Separate constants and full atmospheric levels. Match the exact grid version and level convention. Use profiles selectively because of volume. |

For a run-mean radiation flux $A_i$ at lead $t_i$ seconds, use

$$
\overline Q_i=\frac{t_i A_i-t_{i-1} A_{i-1}}{t_i-t_{i-1}}.
$$

Thus run means of 100 and 150 W m⁻² at +1 and +2 h imply **200 W m⁻² in the second hour**. For an accumulated mass $B$, the rate is $(B_i-B_{i-1})/(t_i-t_{i-1})$. Use zero integrated energy and mass at the origin only for verified from-start products. Check actual step type and bounds first. No differencing across cycles. Substantial negative increments indicate a problem. Bound packing noise explicitly, record corrections and preserve interval totals. A missing hour between two cumulative endpoints gives a longer integrated interval with unknown timing.

**Phase is an input uncertainty.** The live [closure check](icon-audit.md) found CH1 components effectively summed to total in the sample. CH2 had a positive remainder up to 7.17 kg m⁻² in six hours somewhere in its full domain. There is no evidence here identifying that remainder as a particular phase. Compute the residual **after differencing** for each interval. Keep unresolved mass explicit. For significant positive residual, run all-liquid and all-solid allocations as sensitivity cases and flag disagreement. A negative residual beyond packing tolerance requires a data-quality failure or a separately documented total-only fallback. Never add the total to its components or silently lose the residual.

[Froidurot et al. 2014](https://doi.org/10.1175/JHM-D-13-073.1) show the importance of humidity for phase in the Swiss Alps. If components are unavailable or the road differs greatly in elevation, diagnose wet-bulb temperature from ICON as a consistency check or predeclared physical sensitivity case. Avoid fitting a local phase regression. [Bourgouin 2000](https://journals.ametsoc.org/view/journals/wefo/15/5/1520-0434_2000_015_0583_amtdpt_2_0_co_2.xml) motivates examining melting and refreezing layers aloft. Use model profiles to flag a warm layer over a cold surface where available. An empirically trained classifier is outside scope. Neither a rain grid field nor a cold surface alone proves supercooled rain. Shallow freezing drizzle can evade a warm-layer test.

**Disaggregate with care.** Interpolate instantaneous meteorology between adjacent positive leads. For the first hour hold +1 h values or use a prior cycle’s valid forecast at the left endpoint, documenting the choice. Use piecewise-constant interval precipitation as the default, with early- and late-pulse scenarios for event timing. Distribute hourly direct solar energy according to solar geometry before applying local shadows. A sunlit portion cannot be reconstructed by linearly interpolating midnight and midday fluxes. Preserve the grid energy before local corrections. Flag physically inconsistent radiation at night. Solver substeps improve accounting, not the intrinsic timing of an hourly forecast.

## 5. Road geometry

[Chapman, Thornes & Bradley 2001](https://doi.org/10.1017/S1350482701004042) demonstrated route modelling using geographic exposure, including strong sensitivity to sky view under stable conditions. [Karsisto & Horttanainen 2023](https://doi.org/10.1175/JAMC-D-22-0026.1) found the benefit of screening varied by site and even lane. Shading could worsen an existing cold bias. Test geometry in stages and compare identical weather histories.

### Static layers and road representation

1. Accept a supplied network with stable identifiers and CRS, or derive segments from [swissTLM3D 2.4, object catalogue, pp. 19–22](https://www.swisstopo.admin.ch/dam/de/sd-web/A3kQ2dAgenqG/2026-02%20swissTLM3D%202.4%20OK-DE.pdf#page=21). In `TLM_STRASSE`, `KUNSTBAUTE` distinguishes e.g. bridge 200, bridge with gallery 300, covered bridge 400, gallery 700 and tunnel 1000. `BELAGSART=100` includes both concrete and asphalt. Preserve unknown and missing categories. Version the lookup. Restrict the pilot to known paved, open roads.
2. Use [swissALTI3D](https://www.swisstopo.admin.ch/en/height-model-swissalti3d) for terrain and distant horizons. Use [swissSURFACE3D Raster](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d-raster) for nearby buildings and vegetation. Its canopy is a static surface. Deciduous transmission, overhangs and objects above roads require sensitivity checks. Keep acquisition date, CRS, vertical datum and resolution. Work in LV95 for metric distances and convert to geographic coordinates for solar geometry and ICON. Do not replace bridge-deck elevation with the valley floor or tunnel elevation with the mountaintop.
3. Split at portals, structures, major elevation and exposure changes. Start with 25–100 m sampling for a pilot, then refine where shadow timing changes. Segment direction and grade come from the road itself. The surrounding hillside aspect is rarely the pavement normal. A horizontal surface is a defensible first approximation. Model lanes separately only when geometry supports it.
4. Store road and sample ID, chainage, length weight, elevation, location, structure, material confidence, azimuthal horizon, sky-view factor, optional slope and exposure, and separate grid indices/weights for CH1 and CH2. Cache by geometry, terrain and model grid version. Preserve alternate road levels at crossings. Flag missing cross-border horizon information.

### Terrain and meteorological transfer

For horizontal pavement and isotropic sky radiance compute a horizon angle $h(\phi)$ from the maximum positive elevation angle along each azimuth $\phi$. The projected sky-view factor is

$$
V=\frac{1}{2\pi}\int_0^{2\pi}\cos^2 h(\phi)\,d\phi.
$$

Mask the direct beam whenever solar elevation is below the directional horizon. Diffuse radiation in the simplest treatment becomes $V K_{dif}$. For longwave a first approximation is $V L_{sky}+(1-V)L_{surroundings}$, with surrounding emission approximated by a temperature scenario from ICON. Warm objects can reduce nocturnal cooling at the same site where they cut daytime heating. Test reflections from snowy slopes independently. A projected sky-view factor and a binary solar mask perform different jobs.

**Avoid double shading.** The open lists explicitly mark `ASWDIR_S_OS` as orographically shaded. Compare the ordinary direct field plus local mask against the shaded field without another mountain mask. Check producer definitions and terrain effects for diffuse and longwave too. If the parent flux already includes a terrain contribution, reconstruct or adjust relative to parent sky view, or keep it unchanged. A simple multiplier applied twice creates a false cold bias. Check energy distributed over substeps during narrow sunrise windows.

Map ICON’s native triangles using a land-aware nearest cell as baseline, then test a weighted neighbourhood with similar elevation and terrain setting. Avoid interpolating across a lake, ridge or opposing valley by proximity alone. For a candidate dry lapse correction use $T_r=T_{a,g}-\Gamma(z_r-z_g)$, where $T_{a,g}$ is grid air temperature. At an illustrative 6 K km⁻¹, a 300 m mismatch changes the result by 1.8 K. This correction can even have the wrong sign in a cold pool. Compare no correction, bounded height correction and model-profile gradients. Preserve moisture consistently, adjust pressure hydrostatically and check saturation. A below-terrain extrapolation is uncertain. Flag valley fog, inversions, wind shelter, large elevation differences and subgrid precipitation gradients. A finely sampled route is still forced by kilometre-scale weather.

**Domain exclusions.** Mask tunnel interiors. Treat entrances, galleries and covered bridges separately because radiation and precipitation exposure change discontinuously. An open bridge may enter the forecast only with an explicit deck model or a clearly labelled sensitivity result. Static topography cannot resolve drainage across a carriageway, nearby snowbanks or water injected by vehicles.

## 6. Initialization

**Preferred design.** Maintain a reference road trajectory driven by short positive leads of successive ICON control forecasts. Use CH1 as a first choice where available. For a CH2 comparison also maintain a CH2-only history. Forecast retrieval time, initialization time, valid time and road-product issue time are four distinct timestamps.

1. For each elapsed interval, select the latest complete cycle **available under the declared replay rule**. A strict real-time trajectory uses the most recent complete forecast available at the interval start. Use a prior cycle if publication lags. Take both endpoints of every accumulated field from the same cycle. Save the selected sequence.
2. Advance the pavement, base and all stores, including ages and any empirical wear or snow variables. Save checkpoints at hourly boundaries. Do not overwrite history with the latest analysis or a station report. Maintain versioned restart compatibility.
3. At issue time clone the reference state into each weather member, then propagate member-specific forcing. For an issue between hours either integrate the partial interval consistently or define the next whole-hour valid start. Document the lost lead. A common initial state understates short-range spread.
4. Add a small independent set of possible initial states from alternative forecast histories, thermal priors and retained-water assumptions. Propagate each across the same weather members. Never assume member 7 in consecutive runs or across CH1 and CH2 is the same atmospheric trajectory.

**Cold start.** In absence of stored history initialize the surface from forecast air temperature or a positive-lead ground proxy. Compare a vertically uniform profile, forecast soil temperatures interpolated by depth where available, and a base from the previous seven days of forecast air temperatures once cached. Include dry and plausible retained-water or pre-existing-snow alternatives. A dry start is an assumption, never evidence of a dry road. Give each output a history length, restart source and sensitivity flag. Repeatedly replaying one recently available day creates an artificial diurnal cycle and is a poor substitute for a forecast history.

**How long is enough?** Test no spin-up, 24 h, 48 h, 72 h, seven days and a longer continuous run using overlapping archive periods. Compare paired warm/cold and dry/wet starts under identical forcing. Report between-start spreads of minimum temperature, first crossing, residual liquid, snow and ice, and whether initial states change the event class. Declare tolerances before comparing with observations. If temperatures agree and snow stores do not, release thermal results with unresolved cover. Long-lived unsupported snow on an unploughed virtual motorway is a limitation of the scenario. Do not erase it on an arbitrary timer.

## 7. Ensembles

Compute each member’s nonlinear trajectory before taking statistics. With a common initial state, one member may rain on a warm road and another cool a dry one. Their mean weather can imply a wet freezing surface that no member produced.

- Publish median and quantiles of surface temperature, predicted minima and their timing, water and ice distributions, counts and fractions for each event, and valid member count. For “any refreezing by 08:00” compute one indicator per member over the window. For onset quantiles condition on occurrence and state how many never experienced the event.
- Report raw fractions as conditional ensemble guidance. With complete equal-weight ensembles, changes of one member correspond to about 9.1 and 4.8 percentage points. Include the control once. A zero count is insufficient grounds to claim zero risk. Keep meteorological member spread separate from structural, phase and initial-state scenarios. Unweighted sensitivity cases do not imply equal probabilities.
- For a route, aggregate **within** a member first. Report length affected, fraction of covered route, and any-event fraction over members. A road section’s length and number of samples are different weights. Preserve spatial dependence and exclude unsupported segments explicitly. A route minimum or any-event probability depends on route length and resolution.
- Evaluate CH1 and CH2 side by side over common valid hours and realistic issue times. Offer CH1 for the near term and CH2 separately for the extension. If a single display is needed, mark the cycle and model transition. Do not splice arbitrary member trajectories or average store histories at the transition.
- Where a field or member is missing, prefer a coherent earlier run to a mixed forecast. Declare minimum completeness, actual denominator and fallback. Treat missing hazardous members as potentially informative missingness.

## 8. Verification

### Keep the forecast blind

Write immutable forecast files before loading any observations. Restrict the verification program to joining these files to a separate observation archive. Record configuration hash, input manifest, run and issue times, model and code versions, static-data version, warm-up and scenario ID. A rerun with every observation file absent must give identical forecasts. No validation-derived offset, threshold, learned parameter, selected station climate or measurement-based initial value returns to the forecast. Freeze experiment definitions before evaluation. If selecting a model after validation, disclose the comparison and reserve a further independent period and routes for confirmation.

### What could verify the Swiss product?

Historic RFT stations are a logical starting point for data discovery. The [Zürich cantonal BSA dataset](https://data.stadt-zuerich.ch/dataset/ktzh_verkehrstechnik__bsa___ogd_) inventories road-weather installations. [Illnau-Effretikon](https://www.ilef.ch/umweltdaten/81691) describes three municipal sites. These are leads for coverage. I did not verify a nationwide open archive of pavement temperature, surface state and treatment history. Confirm access, historic coverage, licence, calibration and instrument metadata independently. A 2 m weather station can help attribute atmospheric errors, but cannot validate road ice.

Use paired paved sites across Plateau fog, Jura, inner-Alpine valley floors, shaded and sunny slopes, south of the Alps, motorway and exposed pass environments. Include near-coincident exposed and sheltered sections and bridge/approach pairs. Use separate groupings for managed roads, confirmed untreated intervals and unknown treatment. Retrospective treatment logs may explain mismatches **in verification only**. Treatment is triggered by anticipated hazards, so simply discarding treated hours can preferentially remove the hardest events.

| Verification target | Evidence and matching | Scores |
|---|---|---|
| Pavement temperature | Embedded probe at known depth or optical skin with known footprint. Match lane, deck, elevation and exact valid time. Separate snow-covered skin from buried pavement. | Bias, MAE, RMSE, median error, minimum temperature error, ensemble CRPS and interval coverage. Show near-zero and all-weather results. |
| Freezing and thaw | Timestamped crossings with predefined persistence, tolerance for sensor noise and observation gaps. Separate already-frozen starts. | Misses, false alarms, onset and clearance timing distributions for paired events, duration error. |
| Liquid, snow, ice and deposit | Quality-controlled state labels, film or snow depth where reliable, independently reviewed images or reports. Preserve unknown, mixed and treated labels. | Confusion matrix by class, probability of detection, false alarm ratio, critical success index, precision–recall and event counts. |
| Probabilistic events | Verify occurrence over the same window and spatial support as the forecast. | Brier score and skill against declared baselines, reliability plots with counts, sharpness and uncertainty. |
| Route-scale hazard | Withheld mobile surveys or independent spatial samples, matching time along route. | Length-weighted errors, missed cold stretches, false extent and sampled coverage. Fixed stations alone cannot verify route minima. |

A surface sensor, an infrared camera and a buried thermistor are different observation operators. [Nordic optical-sensor tests](https://api.vejdirektoratet.dk/sites/default/files/2022-08/B1%20-%20Norweigian%20lab%20tests%202015-2016.pdf#page=26) illustrate ambiguity for mixed conditions and large uncertainty in water film estimates. Check clock offsets, DST, sensor replacement, missing or stuck series, lane position and treatment. Mark uncertain labels. Ice formed by deposition cannot always be distinguished from refrozen water by a single state code. Score combined ice where the mechanism is unknowable. A treated sensor reporting wet cannot directly falsify a counterfactual untreated ice prediction.

**Fair comparisons.** Use the same issue, sites and verifying samples for all competing systems. Split lead times from issue (e.g. 0–3, 3–12, 12–24, 24–33 and longer hours where available), sunshine, cloud/fog, wind, elevation mismatch, structure and event type. Show the full sample next to observations within ±2 °C of freezing. Bootstrap paired score differences by synoptic episode and route or site clusters. Report number of independent episodes, not just hourly records. For unequal ensemble sizes present operational scores, plus equal-size repeated subsamples or [Ferro’s fair scores](https://doi.org/10.1002/qj.2270) where exchangeability assumptions are defensible. Control and perturbed members may differ. Verification reference frequencies may be computed in the evaluation layer, never supplied to the forecast.

### Predeclared experiment sequence

| Test | Change only | Most revealing outcome |
|---|---|---|
| A. Marginal value of road physics | Air temperature, ICON ground, one slab, two nodes, multilayer and uncoupled RoadSurf | Night minimum, dry subzero false ice, crossing time and cost per member-segment-day |
| B. Thermal and water memory | Alternative cold starts, forecast-only histories and checkpoint lengths | Early temperature spread, persistence after rain, divergent snow and ice histories |
| C. Geometry | Nearest land cell, elevation treatment, terrain horizon, nearby obstacles, longwave view | Hour of first sunshine, shaded thaw delay, nocturnal bias in narrow valleys |
| D. Water and phase | Drainage, humidity exchange, unresolved precipitation allocation and pulse timing | Dew/frost, post-rain refreeze, mixed precipitation and false residual ice |
| E. Structural processes | Open-road versus deck, thin snow versus insulating snow, imposed traffic scenarios | Bridge differential, snow persistence, managed/untreated discrepancies |
| F. Ensemble value | Control versus member propagation, identical versus alternative prior states, CH1 versus CH2 | Reliability, sharpness, event timing, change across forecast cycles |

Include clear dry radiative cooling, saturated subzero air, clearing after rain, a cold road under above-zero rain, snowfall on warm pavement, melt followed by overnight refreezing, patchy fog and an abrupt terrain shadow. For every proposed enhancement specify which error it should reduce and where it could make performance worse. A small reduction in aggregate temperature RMSE cannot by itself justify a road-state product.

## 9. Implementation

### Suggested package interfaces

| Boundary | Responsibility |
|---|---|
| `forcing` | STAC discovery and caching, GRIB decoding, grid matching, temporal intervals, quality checks. Emit a typed, unit-checked dataset with reference, issue and valid times. |
| `network` | Input adapters for user geometry and swissTLM3D, structure flags, sampling, cached terrain, sky view and ICON weights. |
| `physics` | Pure step from state, forcing, geometry and time step to new state, fluxes and residuals. Separate material profiles and bottom boundary from atmospheric exchange and hydrology. |
| `backends` | Two-node solver, optional finite-volume solver, RoadSurf adapter with native state and output definitions retained. |
| `forecast` | Restart provenance, member and scenario propagation, aggregation, explicit unsupported conditions and diagnostics. |
| `verification` | Separate optional program that can read observations. No import path from production forecasting to verification inputs. |

Start with [MeteoSwiss open-data examples](https://github.com/MeteoSwiss/opendata-nwp-demos) and [meteodata-lab](https://meteoswiss.github.io/meteodata-lab/) or explicit STAC and ecCodes if control of message identity is needed. Use labelled arrays at input/output boundaries, lightweight contiguous arrays inside the time loop. Batch over road points and members, keep time sequential, and test numerical equivalence before accelerating. Use spatial indexing, a metric GIS stack and precomputed horizons. Avoid decoding a national GRIB per road segment.

A scale estimate explains the design. With 10,000 points, 11 members, 33 hours and a 60 s time step, one CH1 cycle takes about **218 million point-steps** before structural scenarios. At 21 members and 120 h the corresponding CH2 count is **1.51 billion**. Storing 12 hourly float32 fields for 10,000 points and 21 members over 120 intervals alone takes about **1.21 GB** before compression, metadata and coordinates. Store unique contributing grid cells once, then gather or interpolate in blocks. Benchmark heat solver, preprocessing and GRIB transfer separately.

### First milestones

1. **Acquire and audit.** Archive a bounded set of public forecast cycles for pilot corridors, including surrounding grid cells, input timings and completeness. Retain enough metadata to repeat the audit. Define withheld verification sites and the condition vocabulary independently.
2. **Demonstrate physics on one exposed point.** Test synthetic budgets and restart invariance first. Run the two-node solver and the forecast-only RoadSurf comparator on identical sequences. Trace fluxes during a clear night and a wet freeze. Compare the exposed skin and a declared sensor depth.
3. **Demonstrate spatial differentiation.** Add a shaded/open pair, a valley site and a structurally labelled network. Quantify whether the forecast survives uncertainty in initial wetness, surface properties and shadows. Mask unsupported structures.
4. **Evaluate ensembles.** Issue immutable member forecasts across independent winter events. Compare with simpler baselines using the predeclared tests. Consider a deck module and insulating snow only when supporting comparisons are possible.

The decision to proceed to a public-facing road-state product should depend on independent event evidence, transparent coverage and explicit uncertainty about intervention. Until then this is a research forecast of environmental exposure. It cannot establish safe driving conditions or prescribe maintenance.

## 10. Scope and sources

This is a targeted narrative review through 17 December 2026. Searches covered Swiss and international road meteorology, historical MeteoSwiss and ASTRA documents, TRB and SIRWEC proceedings, publisher and institutional records, open model code, and official data catalogues. Search families included *Strassenzustandsprognose*, *Strassenvereisung*, RFT, METRo, RoadSurf, ISBA-Route/Crocus, road energy balance and force–restore, forecast initialization without sensors, terrain screening, bridge frost, traffic and salt, ensemble road forecasts, and sensor verification. Priority went to primary studies describing forcing, initialization, outputs and validation. Some comparisons rely on publisher abstracts or indexed excerpts. This is not an exhaustive systematic review or a meta-analysis. Different lead times, observation inputs, treatments and event definitions preclude ranking models by their published errors.

The [BibTeX collection](road-weather.bib) provides research references for reuse. Official data and code links appear beside the claims they support. The [ICON audit](icon-audit.md) reports a single-cycle feasibility test. No road observations were ingested, no road model was fitted or run, and no Swiss forecast skill is claimed.

For reuse, follow the [MeteoSwiss terms](https://opendatadocs.meteoswiss.ch/general/terms-of-use) and [swisstopo terms](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). Preserve the applicable attributions “Source: MeteoSwiss” and “©swisstopo”, distinguish derived results, and check the licence of any user-supplied road network. Keep third-party software notices with reused code.
