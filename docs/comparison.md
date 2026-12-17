# Six-hour independent model comparison

The [experiment](evidence/comparator.csv) uses constant synthetic hourly weather, 60 s integration, an open horizontal site at 47° N 8° E, midnight UTC on 1 January 2026, no solar radiation and wind 2 m/s. Initial pavement is nominally dry. Compare natural StradaCast, a fixed-capacity slab (120 kJ m⁻² K⁻¹, 12 W m⁻² K⁻¹ sensible conductance, 0.95 emissivity) and [FMI RoadSurf](https://github.com/fmidev/RoadSurf/tree/9920437ce82653d495a7ff6b7fd5c6d9a0544a91). Slab and StradaCast start at air temperature throughout. RoadSurf initializes its own 15-layer profile, uses its climatological base, its own storage and wear rules, and zero output depth. Its coupling, observation forcing, relaxation and frictional traffic heat are disabled. Input surface observations are all missing. Weather details are in [compare.py](../verification/roadsurf/compare.py). No fitting or observational scoring was performed.

| Case | Air °C | Rate mm/h | Slab °C | Exposed StradaCast °C | RoadSurf °C | Mean absolute hourly difference between road models, K |
|---|---:|---:|---:|---:|---:|---:|
| Dry cooling | 6 | 0 | 1.96 | 2.53 | 2.69 | 0.25 |
| Rain | 4 | 1 | 3.21 | 3.41 | 3.15 | 0.31 |
| Liquid on cold surface | −4 | 0.4 | −5.53 | −3.77 | −4.77 | 0.95 |
| Snow | −5 | 1 | −6.29 | −6.49 | −5.69 | 0.70 |

Temperatures in the middle three columns are hour six. Snow insulates the pavement, which reaches −5.43 °C in StradaCast. RoadSurf reports 2.06 mm water equivalent of snow and 1.29 mm of primary ice, while StradaCast retains 6.00 mm as snow. RoadSurf has separate storage, compaction and wear treatments. Its secondary ice is reported separately in the CSV. Avoid summing these fields or interpreting the spread as an observed error. The model differences warrant investigation with pavement sensors, snow cover and treatment metadata. An initial driver unit mismatch in the wet-bulb argument was corrected before producing the CSV. An input check now bounds wet bulb between dew point and air temperature within 0.2 K.

## Reproduce

Use the pinned upstream source unpacked in a dedicated directory. Its code and MIT notice remain upstream. With gfortran (tested 16.2.0) and the project environment installed, run

```sh
uv run python verification/roadsurf/build.py .work/fmi
uv run python verification/roadsurf/compare.py .work/fmi/build/compare .work/comparator.csv
```

The build reads default parameter values from the upstream example header and checks them against Fortran type definitions. The independent driver calls the Fortran example routine directly. Model-to-model agreement cannot validate either model.
