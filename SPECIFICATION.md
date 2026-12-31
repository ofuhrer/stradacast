# StradaCast — Swiss road weather forecast package

**Version 2.0** · See the [release criteria and changes to this baseline](docs/release-2.md). Earlier checks apply to the versions and workloads named below.


**Requirements baseline 1 · 17 December 2026 · All ten interview rounds complete**

[Architecture](ARCHITECTURE.md) · [Roadmap and acceptance evidence](ROADMAP.md) · [Scientific background](docs/road-weather-review.md)

This baseline defines what StradaCast must deliver. Each ID identifies a requirement. Product tables, scenario definitions and acceptance checks specify observable behaviour. An optional mode must be available when requested. Examples and sizing estimates illustrate tests. Items explicitly marked proposed are design candidates. The roadmap assigns each requirement to a milestone. Completion of this document does not imply that the software has passed any test.

**First public release.** A developer can prepare a road subset in Switzerland or Liechtenstein and run either ICON ensemble or its control at an explicit cycle. A separate frontend can display the resulting conditional forecasts using versioned files. The experimental release includes the full forecast workflow, numerical checks, documented performance and limitations. Independent skill claims require the further evidence defined in REL-01.

## Product and users

The goal is an open-source Python reference implementation capable of succeeding the former MeteoSwiss road forecast tool. It should take advantage of modern methods, data and computing infrastructure. The primary users are developers building a frontend that displays a road network and its weather forecasts.

The forecast provides information for many decisions. Responsibility for choosing an intervention, recommending a route or declaring a road safe stays with downstream users and applications.

## Confirmed requirements

| ID | Requirement | Acceptance check |
|---|---|---|
| PROD-01 | Publish StradaCast as the open-source Python package `stradacast`. Use `stradacast` for the repository name, Python import and CLI executable. Select the numerical implementation language after prototyping. | An independent developer can install the package, run `import stradacast` and `stradacast --help`, run a documented example and inspect the source and licence. |
| PROD-02 | Provide programmatic access to road forecasts for consumption by a separate frontend. | A client can associate forecasts with the corresponding road features, valid times and scenarios without running a visualization component. |
| PROD-03 | Provide forecast information without prescribing actions. | A client can retrieve condition forecasts without supplying decision thresholds, maintenance objectives or cost models. No operational recommendation is required to interpret a forecast. |
| PROD-04 | Provide continuous quantities, simultaneous condition flags and a derived dominant state for each supported road location, scenario and valid time. | A snow-over-ice case preserves both stores and flags while providing one display state. |
| PROD-05 | Provide year-round coverage of important road weather hazards. | Exercise winter icing, heavy rain, reduced visibility, crosswinds and extreme pavement heat in the output contract. |
| PROD-06 | Leave event extraction and summarized danger levels to downstream applications. | With complete member trajectories for the requested period and variables, a frontend can compute onset, clearance, duration, extrema and multi-hour occurrence probabilities at the output resolution. |
| PROB-01 | Provide probabilistic information as a first-class output for both ICON ensembles. Allow members alone, summaries alone or both. | A client requesting all members and no statistics receives coherent trajectories with identifiers, units and provenance. No summary computation or output is required in this mode. |
| DATA-01 | Support open MeteoSwiss ICON-CH1-EPS and ICON-CH2-EPS forecasts as meteorological forcing. | Demonstrate forecast generation from each public product independently. |
| DATA-02 | Use swissTLM3D as the single road network source for the first release, together with swisstopo terrain and surface data. Retain standalone point forecasts. | Prepare and reuse a road subset and run an individual point without importing a third-party road network. |
| DATA-03 | Default forecasting, including initialization, spin-up and restart, must run without access to observations. Historical observations may be used offline for training, parameter estimation, calibration and independent evaluation. | With all observation sources disconnected, reproduce the forecast from ICON, static inputs, configured assumptions, any selected frozen model artifacts and any specified simulated restart state. |
| FUNC-01 | Provide meteorological acquisition, geographic preprocessing, road network processing, forecasting and orchestration. These capabilities may span components. | Run an end-to-end example from open forcing and a road network to machine-readable forecast output. |
| FUNC-02 | Include a fixed set of scenarios covering natural conditions, representative conditions and basic maintenance. | Compare results for the same road, time and forecast inputs under documented scenario assumptions. |
| FUNC-03 | Maintain scientific tests and a separate verification framework in the project repository. Isolate restricted data retrieval in a private adapter outside the public forecast package. | A separate workflow compares saved forecasts with independent measurements. Public installation and numerical tests work without private dependencies. |
| SCALE-01 | Scale to all paved roads in Switzerland while supporting routine runs on subsets, including selected cantons and heavily travelled roads. | Benchmark a versioned national network against PERF-01 and PERF-02. Report scaling on representative subsets selected under GEO-06. |

**Scope boundaries.** The application frontend, hosting, automated scheduling, managed archives and operational treatment decisions remain external. There is no requirement for compatibility with the former service’s file formats. The initial release excludes forecast calibration, GPU and distributed execution, user-supplied road network formats and execution of arbitrary ensemble subsets. Standalone coordinates and selective export from a complete run are supported.

## Forecast products

Each field must identify its units, location, scenario where relevant, model, initialization, generation time, issue time where known, valid time and temporal support (instant, mean, accumulation or maximum over an explicit interval). Distinguish native atmospheric guidance, locally adjusted values and simulated road quantities. Unavailable and physically inapplicable values must be distinguishable from zero.

### Quantities

| ID | Product | Required content |
|---|---|---|
| ROAD-01 | Thermal state | Exposed surface temperature and pavement temperature at the surface and declared subsurface depths (°C). Distinguish the snow surface from the pavement beneath it. |
| ROAD-02 | Surface water and solids | Retained and free liquid, frozen film, deposited frost and snow (mm water equivalent). Derive slush from coexisting liquid and snow without double-counting their mass. Report snow depth in cm only with a documented density model. |
| ROAD-03 | Treatment | For salt scenarios, residual salt mass per area (g/m²), liquid salt mass fraction (%) and freezing temperature (°C) where a solution exists. Preserve treatment assumptions as metadata. |
| MET-01 | Near-surface air | Air, dew-point and wet-bulb temperatures (°C), relative humidity (%) and surface pressure (Pa). |
| MET-02 | Precipitation | Interval amount (mm water equivalent), mean intensity (mm/h), phase including mixed and unresolved, and snowfall limit (m above sea level) where supported. |
| MET-03 | Wind and visibility | Wind components, speed and gust (m/s), direction (degrees from true north, meteorological convention), crosswind magnitude relative to road orientation (m/s) and visibility (m). Flag missing direction or exposure data. |
| MET-04 | Cloud and radiation | Cloud cover (%), incident direct and diffuse shortwave and downward longwave fluxes (W/m²), and local terrain shadow status. Distinguish darkness from terrain screening. |
| DIAG-01 | Optional diagnostics | Expose member-level energy fluxes (W/m²), water transfers (mm water equivalent per interval), budget residuals and quality flags through a diagnostic mode. |

### State and process classification

- **STATE-01.** Classify each member separately. Retain independent flags for dampness, wetness, standing water, frost, ice, snow and slush. Dry requires adequate information and absence of relevant moisture and solids. A missing forecast cannot be classified as dry.
- **STATE-02.** Derive one display state from a documented, versioned rule set. The default precedence is mixed snow and ice, ice, frost, slush, snow, standing water, wet, damp, dry. Use unknown where evidence is insufficient. Precedence resolves overlapping labels for display only. It does not rank danger. Compacted snow requires a separate compaction model and is deferred.
- **HAZ-01.** Distinguish refreezing of pre-existing water (*Eisglätte*), vapour deposition (*Reifglätte*), liquid precipitation freezing on the surface (*Glatteis* potential) and snow accumulation (*Schneeglätte* potential). Preserve process flags separately from surviving cover. Do not infer atmospheric freezing rain from cold pavement alone.
- **HAZ-02.** Support threshold probabilities for precipitation intensity, free surface water, low visibility, crosswind and high surface temperature under PROB-08. Use physical units. These products describe exposure. They do not predict tyre grip, actual aquaplaning or vehicle safety.
- **HAZ-03.** Defer explicit hail accumulation, drifting snow, freezing fog deposition and friction estimates until suitable physical methods and inputs are established. Low visibility alone does not establish fog.

### Probability contract

- **PROB-02.** Propagate each meteorological member through the road model before computing statistics. Keep ICON-CH1-EPS and ICON-CH2-EPS, initialization cycles and road scenarios distinct. A maintenance scenario is a conditional assumption, never an extra ensemble member.
- **PROB-03.** Preserve member identity across variables, times, road locations and output partitions within a run. Member output includes the corresponding member-level states and process flags when requested. For circular wind direction use components or directional sectors. Deterministic geometry and metadata need no distribution.
- **PROB-04.** When selected, return the probability distribution over mutually exclusive display states and the marginal probability of each overlapping condition and process flag. The ensemble display state is the most probable state, with deterministic tie handling and its probability attached. Never classify ensemble-mean weather as a substitute for classifying members.
- **PROB-05.** Report requested probability values on [0, 1], expected and valid member counts, and coverage flags per product. Identify raw ensemble fractions as such. Enforce DATA-08 before publishing. A deliberately masked location has unavailable probabilities and an unknown display state.
- **PROB-06.** Weight all native members equally, including the control exactly once. Keep the weighting policy replaceable. The first release represents atmospheric ensemble uncertainty only. Keep scenario, physical parameter and initial-state identifiers independent of the meteorological member dimension so later experiments can vary them without changing member identity.
- **PROB-07.** Allow per-variable selection of mean, standard deviation, minimum, maximum, median, P10, P25, P75, P90 and user-specified quantiles. Allow independent selection of control and member output. Document quantile interpolation, standard deviation convention and missing-value handling so clients can reproduce statistics.
- **PROB-08.** Delegate single and compound threshold calculations to a downstream client when the client receives equivalent information. Support explicitly requested backend reductions where export would lose necessary joint information, time resolution or precision. Evaluate predicates on aligned values within each member before aggregation. Record units, comparison operators, temporal support and denominator. Leave event extraction to the frontend under PROD-06.
- **PROB-09.** Publish uncalibrated ensemble guidance in the first release. Forecast calibration and loading calibration artifacts are outside this release.
- **PROB-10.** Support explicit full-ensemble and control-only execution for both ICON products and both loaders. In control-only mode require only the control member, label the result deterministic and omit ensemble probabilities, spread and quantiles. Under identical forcing, configuration and initial state, the control trajectory must match the corresponding member of a full run within numerical tolerance. Selecting control-only output from a full run does not relax DATA-08. An incomplete ensemble must never silently become a control-only run.

**Acceptance example.** With 11 equally weighted valid members, suppose four have snow over ice, three have ice only and four are dry. The probability of ice presence is 7/11, snow presence is 4/11 and the mixed display state has probability 4/11. The exclusive display probabilities sum to one. The overlapping condition probabilities need not. If a required input for one member is missing, the run fails without publishing a ten-member forecast.

**Joint-probability test.** Five members have a cold surface and six have free liquid. If the two groups are disjoint, the joint probability is zero. If five members belong to both groups, it is 5/11. The marginal counts are identical. A client with full, aligned member values and matching precision must recover both results. Summary-only output must not imply that arbitrary joint probabilities can be reconstructed.

### Forecast output and frontend access

| ID | Requirement | Acceptance check |
|---|---|---|
| OUT-01 | Prefer direct browser access to published static files. A lightweight query backend is an acceptable fallback if the prototype shows one is necessary. The package writes local files under STORE-01. Hosting and the frontend remain external. | Test a browser reading subsets from a static HTTP server without an application API. Document hosting requirements and any limitations that justify a fallback. |
| OUT-02 | Store reusable road and sample geometries once per network version in [GeoParquet](https://geoparquet.org/releases/v1.1.0/). Associate dynamic data with the same version and stable IDs. | A client can join each forecast to its correct geometry, including separate levels at a crossing, and detect incompatible network versions. |
| OUT-03 | Support configurable spatial and temporal partitioning or chunking of dynamic forecasts. Select exported variables, members and statistics independently. Support full member output with no summaries. | Retrieve a map subset and a road time series without loading the complete run. Check member identity and values across partition boundaries. Output filtering must not relax DATA-08. |
| OUT-04 | Provide self-describing, versioned schemas and metadata for static and dynamic data. | A client can discover partitions, spatial and temporal coverage, units, model and cycle, scenario, member identities, statistics, missing values, quality flags and network version without importing the Python package. |

The dynamic format decision follows PERF-03. Partitioned Parquet and chunked Zarr are candidates. The first release need not ship both writers.

## Spatial scope and forecast timing

### Road representation and downscaling

| ID | Requirement | Acceptance check |
|---|---|---|
| GEO-01 | Support Switzerland and Liechtenstein. Accept standalone points and road segments linked to computational points. | Run a point, a network subset in each country and a road crossing the Swiss–Liechtenstein border. Preserve feature and point IDs, coordinates, distance along the road and represented length for network samples. |
| GEO-02 | Use nominal 100 m along-road sampling. Respect structure boundaries even when shorter than the spacing. | A 1 km homogeneous test section can be represented by ten 100 m intervals. Inserting a 30 m bridge yields a distinct bridge sample. Represented lengths, including masked lengths, still sum to the source length without double counting. |
| GEO-03 | Map each model's native grid to road locations separately. Use local information to downscale forcing and exposure consistently for all members. Record source grid resolution, interpolation and local corrections. | With identical grid weather, an exposed and a shaded point can receive different solar fluxes. A 100 m sample interval never implies 100 m atmospheric resolution. |
| GEO-04 | Apply the infrastructure policy below to the prepared network. Return explicit coverage flags and reasons for unsupported sections. | A road crossing above another road retains independent geometry and exposure. A masked tunnel has no forecast probabilities and is never reported as dry. |
| GEO-05 | Provide an explicit preparation step that automatically acquires the necessary swisstopo datasets, computes static road properties and persists a versioned local network for reuse. | Prepare a subset with no existing cache. With the prepared data and grid mappings available, run two weather cycles without downloading terrain or recomputing horizons. Detect incompatible source or preparation versions. |
| GEO-06 | Support the full domain and combinable selections by canton, municipality, bounding box, polygon, road category, road ID and elevation. Allow a supplied collection of point coordinates. | Select motorways or main roads within Graubünden above 1,000 m. Check intersection across criteria and union within the listed categories. Preserve the original road IDs. |

**First-release downscaling choices.** Use elevation and land-aware grid mapping. Test bounded temperature corrections against an unadjusted baseline, accounting for moisture, pressure, valley inversions and model terrain mismatch. Compute local solar screening and sky view from static horizons. Avoid applying a second terrain shadow to an already shaded input. Derive crosswind from wind vectors and road orientation. Avoid inferring fine-scale precipitation or gust variability solely from denser road geometry. Preserve the forcing provenance and flag uncertain extrapolation or incomplete horizons near borders.

### Infrastructure policy

| Road context | First-release treatment |
|---|---|
| Paved roads | Use the open pavement model. Hard surfacing alone does not distinguish asphalt from concrete. Use a documented generic profile where construction is unknown. Preserve unknown surface status. |
| Open bridges and viaducts | Model a finite deck exchanging heat on both faces, using a documented generic deck profile when engineering details are missing. Flag assumed parameters. Use the deck elevation. Do not snap the deck to terrain below it. |
| Tunnels | Preserve geometry and exclude interiors from weather forecasts. Split at portals, flag adjacent exposed samples and defer portal airflow modelling. |
| Galleries, covered bridges and underpasses | Identify and split roofed sections. Retain a coverage gap for pavement predictions where exposure cannot be resolved. Avoid assuming either full precipitation or a dry road. Defer specialized shelter physics. |
| Urban and wooded roads | Use a common local obstacle horizon for building and canopy shading where surface data support it. Fall back to terrain-only horizons with a quality flag. Defer detailed urban airflow, tree transmissivity and seasonal canopy models. |
| Divided roads | Keep distinct carriageways where mapped. Do not synthesize separate lanes from centreline geometry. |

**Open-data basis checked 17 December 2026.** [swissTLM3D](https://www.swisstopo.admin.ch/de/landschaftsmodell-swisstlm3d) covers both countries. The [v2.4 object catalogue, pp. 19–22](https://www.swisstopo.admin.ch/dam/de/sd-web/A3kQ2dAgenqG/2026-02%20swissTLM3D%202.4%20OK-DE.pdf#page=21) defines road attributes `BELAGSART` and `KUNSTBAUTE`, including bridge (200), bridge with gallery (300), covered bridge (400), gallery (700), tunnel (1000) and underpass (1100). Version the mapping. Treat geometry and structure identification separately from physical parameters such as deck thickness and roof permeability. Use [swissALTI3D](https://www.swisstopo.admin.ch/de/hoehenmodell-swissalti3d-update-20260928) for terrain and [swissSURFACE3D Raster](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d-raster) for nearby obstacles. Public STAC metadata returned tiles for both products around Zürich and Vaduz. These checks establish availability at sample locations. Validate coverage, timestamps and missing pixels for each requested area.

### Independent forecast products

- **TIME-01.** Supply ICON-CH1-EPS and ICON-CH2-EPS independently throughout their respective forecast periods, including the overlap. Do not blend or splice trajectories. Allow either product to run independently.
- **TIME-02.** Support hourly valid times through +33 h for CH1 and +120 h for CH2 from initialization. Distinguish a new model cycle from a new valid hour. Record initialization, generation and actual issue time separately. Mark an unavailable historical issue time explicitly. A replay must not present its generation time as the original issue time. Treat missing inputs as a completeness issue.
- **TIME-03.** Make the forecast output interval configurable. Support at least 10, 15, 30 and 60 minutes for both products. Keep the output interval independent of the numerical integration step and native atmospheric time resolution. Identify derived sub-hourly values and preserve the temporal support of fields such as hourly gust maxima.

**Acceptance check.** One complete hour produces six, four, two or one output intervals respectively. For the same forcing and initial state, changing output frequency preserves integrated precipitation and incident radiation over that hour within numerical tolerance. A native hourly maximum cannot be presented as a measured or independently forecast sub-hourly maximum.

The [MeteoSwiss product table](https://opendatadocs.meteoswiss.ch/e-forecast-data/e2-e3-numerical-weather-forecasting-model) lists approximately 1 km and 2.1 km grids with hourly output and respective 3 h and 6 h cycle intervals. For the 17 December 2026 06 UTC initialization, a paginated [STAC search](https://data.geo.admin.ch/api/stac/v1/search) of perturbed assets for each of `T_2M`, `ATHD_S` and `TOT_PREC` returned all positive hourly leads through both endpoints. This checked catalogue presence for one cycle, not completeness of every variable or member. The baseline uses positive forecast leads for dynamic forcing because lead zero is analysis-equivalent.

## Execution and data sources

| ID | Requirement | Acceptance check |
|---|---|---|
| RUN-01 | A caller supplies a configuration, one ICON product and its explicit initialization time. One invocation computes the requested forecast and returns or reports failure. | Run either model for a specified UTC cycle. The result identifies that exact cycle. An unavailable cycle never silently falls back to another one. |
| RUN-02 | Scheduling, polling for new runs and automatic triggering are outside the package. | A request for an unpublished cycle terminates with an actionable status. No background process waits for publication or starts a later forecast. |
| DATA-04 | Support two interchangeable weather input sources, the public MeteoSwiss OGD service and a caller-selected directory of raw ICON GRIB files. Both must support both ICON products. | Given matching GRIB messages, grid information, static inputs, initial road state and configuration, both paths produce equivalent physical forecasts and ensemble results within numerical tolerance. The local path does not require contacting OGD for weather fields. |

Local GRIB input enables rerunning a past cycle when its inputs are available. These requirements do not commit the package to maintaining a rolling archive, running continuously or managing a historical experiment suite. Road state initialization is a separate decision from selecting the ICON cycle.

### Weather loaders and storage

| ID | Requirement | Acceptance check |
|---|---|---|
| DATA-05 | Implement a shared weather loader interface with two initial plugins, OGD and local GRIB. Derive required fields, time bounds, grid information and members from the configured run. Pass normalized data and provenance through the same validation to the forecast engine. | Switching only the loader and its source settings requires no changes in downscaling, physics or ensemble processing. |
| DATA-06 | The OGD loader discovers and retrieves the exact requested cycle, required control and perturbed data, and matching static ICON grid information. | Starting with an empty weather cache, retrieve and normalize a specified cycle. Verify the control is counted once and that no other cycle supplies its forecast fields. |
| DATA-07 | The directory loader discovers messages by GRIB metadata and optionally uses configurable paths or filename patterns to narrow the search. Metadata determines identity. | Rename and reorganize compatible files. Resolve the same requested messages from a directory containing multiple cycles. Reject ambiguous matches and incompatible grids. With all inputs local, no weather service access is needed. |
| DATA-08 | Enforce strict completeness for the requested run, including the selected initialization mode. If any required field, member, time step or grid information is missing or inconsistent, abort without publishing a partial forecast. | Remove one required message. Report the affected model, cycle, field, lead and member where applicable. Do not substitute another cycle, reduce ensemble size, switch sources or wait for publication. |
| STORE-01 | Persist data only on the local filesystem. Support optional raw GRIB caching, reusable grid and geographic data, restart files and forecast outputs. | A caller can direct persisted data to local paths. No object-storage account or remote persistence service is needed. |

- **RUN-03.** Validate the resolved request before expensive simulation. Raise typed Python exceptions and return nonzero CLI status on failure. Report a stable error category, stage, affected inputs and remedy. Log structured progress with configurable verbosity, without credentials or signed URLs. Test invalid configuration, incomplete inputs, incompatible restart and insufficient disk space.
- **RUN-04.** Expose completed outputs atomically. A failed or interrupted run must leave no result discoverable as complete and must preserve earlier successful results. Test failure after writing the first partition, then retry with the same request. With all required files staged, verify that the local path works with networking disabled.

Explicitly unsupported road structures and inapplicable physical quantities are part of the product definition. They do not count as missing meteorological inputs. The loader checks the inputs needed by the selected configuration, not every available ICON variable.

### Road state initialization

The caller selects the initialization strategy independently of the weather loader. Each result records the strategy, state time, available history and relevant uncertainty flags. DATA-03 applies to all three strategies.

| ID | Mode | Requirement and acceptance check |
|---|---|---|
| INIT-01 | Cold start | Support a standalone forecast from one complete ICON cycle and prepared static data. Require no earlier forecasts or restart files. Document assumptions for the road temperature profile and stores and flag initial-state uncertainty. |
| INIT-02 | Spin-up | Build the initial state from an explicitly defined history of earlier forecast cycles ending at the requested start. Check temporal continuity. Missing required history fails the run without reverting to a cold start. |
| INIT-03 | Restart | Save and load the complete simulated state needed to continue. Check time, network, scenario, model configuration and state format compatibility. A split simulation with identical forcing must reproduce an uninterrupted run within agreed tolerances. Reject incompatible restarts. |

## Scientific model

The product aims to be useful in practice and competitive with established road weather models. Demonstrating comparable skill requires independent evaluation under comparable input conditions. Publication-quality research is welcome but is not a release gate.

| ID | Requirement | Acceptance check |
|---|---|---|
| SCI-01 | Define a model plugin interface and develop an original physical model as the primary implementation. Use FMI RoadSurf as an independent scientific comparator. | Exercise the interface with synthetic and ICON inputs. Compare matched forcings, exposure, depths and initial-state assumptions against uncoupled RoadSurf, documenting differences in definitions. Agreement alone does not establish forecast skill. |
| SCI-02 | Simulate independent vertical road columns using the first-release physics below. | Check conservation, transient cooling, freeze–thaw timing, persistent snow and bridge versus approach behaviour using controlled cases. |
| SCI-03 | Supply configurable standard asphalt, heavy-duty asphalt, concrete and bridge-deck profiles with documented defaults. | Record layer thickness, conductivity, volumetric heat capacity, emissivity, albedo, roughness, water retention and the source of each assumption. Accept explicit overrides. Flag inferred construction. |
| SCI-04 | Separate downscaling from road physics. Support standard near-surface forcing and an advanced mode using atmospheric profiles. | Demonstrate both modes on identical points including a valley inversion. Missing required profile fields fail an advanced run under DATA-08. A standard run needs no atmospheric profile files. |
| SCI-05 | Support four reproducible scenarios. Allow caller-defined timing and quantities for maintenance actions within the applicable scenarios. | Run identical atmospheric members through each scenario. Verify scheduled changes to snow, water and salt budgets. No model-generated maintenance decisions or observed operations are required. |
| SCI-06 | Document equations, assumptions, parameters, references, units and sign conventions. Support independently testable and replaceable parameterizations, flux diagnostics and reproducible runs. | Test energy, water and salt balances, stability, time and space convergence, restart equivalence and synthetic weather cases. Record versions and configuration. Set numerical tolerances before acceptance testing. |

### First-release physical scope

- Compute direct, diffuse and terrain-reflected solar radiation, shading, atmospheric and surroundings longwave exchange, emitted radiation and stability-dependent sensible and latent heat exchange. Use consistent inputs from the downscaling component to avoid applying terrain corrections twice.
- Resolve vertical conduction through multiple pavement and ground layers. Use a finite deck boundary for open bridges. Include precipitation heat, evaporation, condensation, sublimation, frost deposition, freezing, melting, retention and runoff. Constrain transfers by available mass and energy.
- Model snow accumulation, insulation, simplified ageing and compaction. Internal bulk compaction does not establish a separately verified compacted-snow display class. Parameterize traffic heat, water displacement and salt-dependent freezing. Track added and removed mass explicitly. Exclude horizontal road heat transport and three-dimensional flow simulation.
- In standard mode use surface and near-surface fields, static geometry and documented local adjustments. In advanced mode use vertical profiles to refine gradients, stability, humidity and precipitation phase. Both modes preserve native ensemble identity.

### Scenario definitions

| Scenario | Traffic | Salt | Ploughing |
|---|---|---|---|
| Natural | None | None | None |
| Representative | Assumed road-class and time-of-day profile | None | None |
| Preventive salting | Representative | Configured times and application amounts | None |
| Winter maintenance | Representative | Configured times and application amounts | Configured times and removal amounts or fractions |

### Historical observations and public reproducibility

DATA-03 supersedes the stricter observation policy used in the initial literature review. Offline learning is allowed. Keep the public physical baseline runnable with open inputs and documented defaults. The [explicit observation option](docs/guide/observations.md) accepts normalized local road temperatures in Balanced v2 analysis mode. Keep acquisition external, preserve observation-free history and publish any ungauged correction separately from the physical forecast. Published ICON forecasts, surveyed static geography and simulated road states are permitted inputs. A restricted observation archive must never be a dependency of the public forecast path. Calibration is deferred under PROB-09. Any future learned corrections must be versioned and identifiable separately from raw forecasts.

The first offline inventory will examine historical road observations in an authorized research environment. Coverage, quality and permissions to distribute derived artifacts remain unverified. Record source, sites, sensor definitions, time span, treatment context where available, training split and artifact version. Separate training and calibration samples from independent verification. Test transfer to unseen locations and winters. Report baseline and corrected skill separately, including sites outside calibration coverage.

## Verification, validation and release evidence

### Early development inventory

**VER-01.** Before building the observation adapter, inventory historical road weather observations through an authorized private adapter. Start with historical availability and access rights by provider. Distinguish current delivery, catalogue entries, retrievable observations and permission to use or redistribute them. Check sample historical windows before assuming continuity. Determine overlapping coverage with archived ICON cycles and, if available, former MeteoSwiss road forecasts.

Record stations, changing identifiers and provider mappings, coordinates, elevation, road and structure context, sensor type and depth, variables, units, code tables, time conventions, sampling, missingness, quality flags, instrument changes and treatment information. Distinguish physical sites from station records to prevent duplicate counts and leakage across validation splits. Keep restricted records and retrieval configuration private. Report usable coverage, gaps and candidate validation subsets in an inventory summary suitable for its audience.

Prioritize road stations for pavement verification. Use SwissMetNet and radiation data for atmospheric and energy-balance diagnostics. Investigate retrospective camera evidence, mobile surveys, maintenance records and international open road observations where accessible and appropriate. A weather station alone cannot verify surface ice. If historical overlap is insufficient, identify prospective data collection needs and limit validation claims accordingly.

### Independent evaluation

| ID | Requirement | Acceptance check |
|---|---|---|
| VER-02 | Match immutable forecasts to quality-controlled observations by location, road level, sensor footprint, depth, time and valid interval. Separate treated, confirmed untreated and unknown-treatment cases. | Report inclusion and rejection counts and reasons. Keep treatment logs in the evaluation workflow. A treated surface is not direct ground truth for a hypothetical untreated road. |
| VER-03 | Prioritize surface temperature, values within ±2 °C of freezing, subzero occurrence, wetness, ice, snow cover and freeze–thaw timing. | Report all-weather and near-freezing results separately. Evaluate subsurface temperatures, film thickness, frost and snow depth where credible observations exist. Use atmospheric variables and fluxes diagnostically. |
| VER-04 | Compare against ICON air and ground temperatures, a simple threshold classifier, a simplified energy balance, uncoupled FMI RoadSurf, and observation persistence for evaluation only. Compare the former MeteoSwiss service if archived forecasts are accessible. | Use paired samples, common issue-time information and comparable targets. Document advantages from differing inputs and observation access. Measure the added value of downscaling, shadows, traffic, thermal profiles and initialization in controlled comparisons. |
| VER-05 | Target at least two complete winter seasons and one summer, subject to overlapping data. Hold out independent sites and periods. | Provide coverage by site and season. Stratify by ICON model, lead, cycle, season, hour, elevation, region, road type, bridge status, exposure, weather, initialization and scenario. Report independent event counts and uncertainty using spatial and temporal blocks. |
| VER-06 | Compute the score families below. Evaluate event timing in verification separately from user-facing forecast products. | Check scores on small cases with known answers. Document event definitions, thresholds, observation gaps, undefined scores and minimum sample support before testing. |
| VER-07 | Automate numerical verification in continuous integration with synthetic inputs, analytical solutions and independent reference calculations. | Cover conduction, equilibrium, energy, water and salt balances, freeze–thaw cycles, dew, frost, snow accumulation and melt, solar geometry and shading, temporal and vertical convergence, restarts, thread counts and platform consistency. |
| VER-08 | Produce machine-readable scores, standardized figures, interactive HTML reports, spatial error maps, case studies and comparisons between versions and configurations. | A report links scores to a versioned forecast, input and sample definition, exclusions, comparator and uncertainty estimate. Respect source permissions in any exported reports. |

**Score families**

- Continuous quantities include bias, MAE, RMSE, correlation, error quantiles, CRPS and spread–skill diagnostics.
- Categories include confusion matrices, probability of detection, false alarm ratio, critical success index, equitable threat score, precision and recall.
- Probabilistic events and distributions include Brier score and skill score, reliability diagrams, ROC and AUC, precision–recall curves, rank histograms, sharpness and prediction interval coverage as applicable.
- Event evaluation includes onset and clearance timing errors, duration errors, misses and false events. Count unmatched events separately from timing errors on matched events.

### Progressive release criteria

**REL-01.** Track scientific maturity separately from software version numbers.

| Stage | Evidence required |
|---|---|
| Experimental | Documented, reproducible software with passing numerical verification. Publish available skill evidence and gaps. Make no unsupported claim of scientific validation. |
| Scientifically validated | In addition, demonstrate statistically meaningful gains against predefined baselines on independent data for the intended targets. Before evaluation, specify primary metrics, comparisons, uncertainty method and decision criteria. State which regions, seasons and hazards the evidence supports. |
| Absolute performance targets | Once representative evidence exists, set numerical accuracy criteria for the intended use and evaluate them on independent samples. Do not choose thresholds retrospectively from the acceptance sample. |

## Implementation strategy and performance targets

| ID | Requirement | Acceptance check |
|---|---|---|
| ARCH-01 | Retain the Python interface. Choose the numerical core after a performance prototype. A Rust extension is the preferred candidate. | Compare equivalent implementations on the same workload. Document numerical agreement, speed, memory, build and maintenance costs before selection. Maintaining two production solvers is unnecessary. |
| ARCH-02 | Support development on Apple Silicon and production on multicore Linux servers. | Build, install and run the same scientific test cases on both platforms. Apply national runtime targets to the Linux reference server. |
| ARCH-03 | Target CPUs for the initial release. Preserve a path to future GPU acceleration. | Run without GPU dependencies. Identify a batch computation interface that could accept another execution backend without changing the forecast API, physics contract or data loaders. |
| PERF-01 | Complete one national ICON-CH1-EPS forecast in at most 10 minutes with local inputs. | Run the full 33 h horizon, 11 members and four scenarios on the reference production server. |
| PERF-02 | Complete one national ICON-CH2-EPS forecast in at most 30 minutes with local inputs. | Run the full 120 h horizon, 21 members and four scenarios on the reference production server. |
| PERF-03 | Compare Parquet and Zarr for dynamic data in the performance prototype before selecting the production format. | Test equivalent forecasts with identical values, precision, member selections and output times. Verify results and compare producer costs and browser access using the workload below. |
| PERF-04 | Run on a single multicore server. Automatically use available CPU cores within a caller-configurable thread limit. Support independent network partitions. Distributed execution is outside first-release scope. | Compare a single-thread run with parallel and partitioned runs. After joining by stable IDs, require identical coverage and classifications and numerical agreement within documented tolerances. |
| PERF-05 | Accept a memory budget and automatically size batches to bound memory use. Support regional development runs on a 16 GB Apple Silicon Mac. | Record peak memory across the process tree for the national and regional cases. Verify that a lower budget reduces batch size where necessary. Reject an infeasible budget with a clear diagnostic. |
| PERF-06 | Benchmark initial and incremental geographic preparation, meteorological acquisition, GRIB decoding and interpolation, physical simulation, ensemble statistics, output serialization and frontend retrieval separately. | Report stage timings and end-to-end wall time. Identify skipped and overlapping stages, cache state, input and output volumes and workload size. |
| NUM-01 | Require numerical reproducibility across Apple Silicon and x86-64 Linux within documented tolerances. Bitwise equality across architectures is unnecessary. | Compare identical cases using per-variable absolute and relative tolerances, conservation residuals and explicit checks of threshold crossings and state flags. |
| NUM-02 | Use double precision for sensitive calculations and accumulated budgets. Justify any reduced computational precision experimentally. Default to float32 for most persisted continuous variables, compact integer codes for classes and flags, and lossless compression. | Compare against double-precision reference cases, including freeze–thaw transitions. Verify that compression preserves the encoded values exactly and measure the impact of storage rounding separately. |

These are acceptance targets. No prototype has been timed yet. Ease of reading and modifying the physics for Python-trained scientists is a preference in the selection decision. Scientific documentation and testability remain mandatory under SCI-06.

**Illustrative workload.** The [Swiss Federal Statistical Office](https://dam-api.bfs.admin.ch/hub/api/dam/assets/33027194/master#page=5) reports 84,868 km of Swiss roads in 2023. Use 850,000 points as an illustrative scale at 100 m. Actual counts depend on the paved-road filter, structures, carriageways and Liechtenstein. At 60 s internal steps, a full CH1 forecast entails 18.5 billion point–member updates per scenario and CH2 entails 128.5 billion. Four CH2 scenarios entail 514.1 billion updates. Writing 12 separate float32 values for every point, member, scenario and 10-minute interval would produce about 2.47 TB per CH2 cycle before compression, excluding metadata, initial states and diagnostics.

**Proposed numerical comparison.** Compare a Rust extension and Python with Numba using the same physics, time steps and numerical tolerances on representative dry, wet, freezing and snow-covered cases. Measure startup and compilation, forcing preparation, solver throughput, ensemble reduction, peak memory and bytes written separately. Schedule independent batches across road points and members while retaining chronological state within each trajectory. Share weather inputs across scenarios. Preserve coherent member access under PROB-03 when considering storage options.

**Storage prototype acceptance checks.** Use the same static GeoParquet network for both formats. Test a single map viewport at one valid time, stepping through adjacent times, and fetching a full member time series for one road. Include a viewport crossing partition boundaries. Test member-only and summary exports separately. Measure write time, compressed size, file count, request count, bytes transferred, browser peak memory, and latency to first usable result with cold and warm caches. Check a browser-computed joint probability against the unpartitioned reference. Record trade-offs against PERF-01 and PERF-02 before choosing a layout or introducing a query backend.

### National acceptance benchmark

**Clarification, 17 December 2026.** Apple Silicon development and Linux compatibility are required. Benchmark hardware is flexible. Record the actual environment for each trial. The original 32 physical CPU cores, 128 GB RAM and local NVMe describe a comparison machine only. Access to this particular server is optional. PERF-01 and PERF-02 are performance targets for **full member output**. The workload covers all eligible paved roads at nominal 100 m spacing, standard downscaling, restart initialization, all four scenarios, all native members including control, the complete forecast horizon and hourly output. Summary-only runs cannot satisfy the runtime targets.

Time from invocation with local GRIB files, prepared geography and a compatible restart through completion of local output. Include input validation, decoding, interpolation, downscaling, simulation, requested ensemble reductions, serialization and provenance. Measure downloading, geographic preparation and downstream retrieval separately under PERF-06. Record hardware model, software versions, network version and actual point count. Fix the exported variable and summary lists before comparison. Report cold and warm cache runs separately.

**Output sizing check.** At the illustrative 850,000 points, 12 float32 fields repeated for each member, scenario and positive hourly lead occupy 59.24 GB for CH1 and 411.26 GB for CH2 before compression. Over 10 and 30 minutes respectively, these correspond to average logical output rates of 98.74 and 228.48 MB/s. These are planning estimates. Physical disk traffic depends on compression, metadata and sharing of scenario-independent fields. The 12-field example does not limit the required output inventory.

## Python API, configuration and interoperability

| ID | Requirement | Acceptance check |
|---|---|---|
| API-01 | Provide both a high-level Python interface for a configured forecast and independently callable components for network preparation, input loading, downscaling, simulation and export. | Run the same case through both interfaces and compare results and provenance. |
| CLI-01 | Provide the commands `prepare`, `forecast`, `validate`, `inspect`, `download` and `benchmark` using the same components and configuration rules as the Python API. | Exercise all six commands. Validate inputs without simulation, download a cycle independently, inspect datasets, and reproduce a Python forecast through the CLI. |
| CFG-01 | Use TOML files, typed configuration objects and validated, documented defaults. Support composition of shared and regional files. Precedence from lowest to highest is package defaults, composed configuration files, then explicit API or CLI arguments. | Reuse a shared physics configuration in two regions. Verify overrides and report invalid values before computation. |
| API-02 | Use xarray datasets for labelled forcing and results, with lazy access and incremental processing for large workloads. Use GeoDataFrames for public geographic data, contiguous NumPy arrays at the numerical boundary and JSON for metadata. | Read a selected variable and region without materializing the national result. Verify coordinate and member alignment after conversion to and from numerical arrays. |
| CONV-01 | Use timezone-aware UTC, WGS84 geographic coordinates (EPSG:4326), LV95 for Swiss metric calculations (EPSG:2056), and SI units internally. Publish temperatures in °C, precipitation in mm water equivalent, wind in m/s, radiation in W/m² and probabilities on [0, 1]. | Test UTC conversion, coordinate round trips and output unit conversions on known cases. Label coordinates, units and time intervals explicitly. |
| CONV-02 | Use English documentation and English `snake_case` variable names. Follow CF metadata conventions where applicable. | Check documented names, units, standard names where defined, and time support against a representative output. |
| PROV-01 | Save a machine-readable provenance record with every forecast. Include package and source revision where available, solver and parameterization versions, resolved configuration, ICON product, cycle and members, input identifiers and checksums, geography versions, initialization and restart history, output schema version, execution timestamps, performance statistics, warnings and quality flags. | Recover the exact configuration, data identity and model settings from an exported run after removing the original TOML files. Exclude credentials and transient signed URLs. |

**Proposed composition rules.** Apply included files in declared order, then apply the including file. Merge tables by key and replace arrays as a whole. Resolve relative paths against the file that declares them. Reject circular includes.

**Naming decision, 17 December 2026.** Use StradaCast in prose and `stradacast` for software identifiers. The [PyPI JSON lookup](https://pypi.org/pypi/stradacast/json) and GitHub repository lookups for `ofuhrer/stradacast` and `MeteoSwiss/stradacast` returned HTTP 404. No name was reserved.

## Engineering quality and distribution

### Software quality

The [engineering toolchain](ARCHITECTURE.md#engineering-choices) records the selected tools. Changes of tool must preserve the controls below.

| ID | Requirement | Acceptance check |
|---|---|---|
| QA-01 | Type every public Python interface. Separate configuration, acquisition, physical parameterizations, numerical integration and output. Keep physical constants in documented, unit-labelled definitions. Take deployment paths from configuration. | Run automated formatting, linting, type checks and documentation checks. Run a forecast from a different working directory and test the scientific core without network or filesystem access. |
| QA-02 | Maintain unit, property, integration, end-to-end and regression tests, including the scientific cases in VER-07. Public continuous integration must run without restricted infrastructure. | Run deterministic fixtures on Linux x86-64 and Apple Silicon. Exercise both loaders using recorded or synthetic public fixtures. Test malformed data, process failures and the installed distribution. Isolate optional live-service checks from reproducible tests. |
| QA-03 | Require at least 90% executable line coverage for the scientific core and 80% overall for project-owned production code. Include native code if selected. | Publish per-language and combined covered and executable line counts. Include physical parameterizations, downscaling and numerical solvers in the core. Document exclusions for generated and vendored code. High coverage cannot waive a failed scientific test. |
| QA-04 | Lock development and build environments, automate dependency update proposals, and check licences and known vulnerabilities across the selected stacks. | Recreate the build from versioned inputs. Review the dependency and redistribution report before release. Resolve incompatible terms and document the disposition of findings. Verify that no private data, paths or credentials ship. |

### Documentation

- **DOC-01.** Maintain English installation instructions, a quick start, user and developer guides, configuration and API references, CLI help, a data dictionary, architecture decisions, scientific documentation, verification reports, known limitations and a changelog. Document all supported variables, units, flags, defaults, provenance, attribution and version compatibility. Build documentation in CI and check the references against executable interfaces.
- **DOC-02.** Provide runnable examples for a point, a regional subset, a national run and a controlled scientific experiment. Use small public fixtures to execute the quick start and representative workflows in CI. Validate the full-size configuration in CI and record actual hardware for any full-scale benchmark. Document expected inputs, resource needs and results for each example.

### Ownership, compatibility and releases

| ID | Requirement | Acceptance check |
|---|---|---|
| REL-02 | Use the personal GitHub repository `ofuhrer/stradacast`. License original project software under [BSD-3-Clause](https://spdx.org/licenses/BSD-3-Clause.html). Preserve applicable data attribution and third-party notices separately. | Check the licence text, confirmed copyright holder, package metadata, source archive and wheels. Document which data must be acquired separately. Do not redistribute restricted inputs. |
| REL-03 | Apply semantic versioning, starting with experimental 0.x releases. Version configuration, forecast and restart schemas, model equations, classification rules and physical parameter sets independently. | A release records the compatibility matrix, changes affecting scientific results, migration instructions and archived reference configurations and benchmark results. Readers reject unsupported schema versions with an actionable diagnostic. |
| REL-04 | Allow tested breaking changes on main without a deprecation period, including during personal deployment. Remove obsolete paths and document changes in the changelog. Revisit when forecasters or external consumers need stability. | Update affected clients and tests. Version incompatible persisted formats and document migration or regeneration. |
| REL-05 | Distribute via GitHub releases and PyPI. Provide tagged sources, a source distribution and prebuilt wheels installable on supported Apple Silicon and Linux x86-64 environments. | Build from a version tag. Install the exact artifacts in clean environments, verify imports, CLI help and a small forecast, record checksums and link release notes to scientific status. The initial distribution excludes container images and conda-forge. |

## Decisions that require evidence

The requirements above define the target. The [roadmap](ROADMAP.md) schedules the remaining decisions before their results are used for acceptance.

| Decision | Evidence and deadline |
|---|---|
| Validation data and access | Phase 0 inventories historical coverage and usage rights. Phase 6 fixes eligible samples, comparison metrics and minimum event support before scoring. |
| Solver language and dynamic storage | Phase 1 compares compiled implementations and Parquet versus Zarr using common workloads. Rust is preferred. Record timing, correctness, memory and maintenance trade-offs. |
| Numerical and physical settings | Phase 4 specifies material and traffic defaults, transfer closures, classification thresholds, integration settings and per-variable tolerances. Document their sources before verification. |
| Output settings | Phase 5 freezes output defaults, probability conventions, quantile interpolation and tie handling in the versioned schema. |
| Performance evidence | Phase 0 defines representative subsets and the benchmark protocol. Phase 7 records the final network and hardware inventory and tests both national targets. |

## Background

The [literature review](docs/road-weather-review.md) and [open-data audit](docs/icon-audit.md) record evidence available during discovery. Where the earlier review and this baseline differ, the baseline governs. In particular, offline historical learning is permitted, required inputs are strict, and the two ICON forecasts stay independent.
