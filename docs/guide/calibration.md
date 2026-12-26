# Temperature calibration

A frozen fit can adjust the distribution of pavement temperature after a forecast.
The optional Python API reports the raw ensemble and a Gaussian distribution for
the same samples and hours. It leaves the run, state, film, road classification and
alert rules unchanged. No coefficients are installed by default.

## Try it offline

Start with the [installed demo](installed.md) in the same directory. These
invented coefficients demonstrate the interface. They carry no skill claim.

```python
from datetime import UTC, datetime
from stradacast import Result, TemperatureCalibration

run = Result.latest("valley/runs")
fit = TemperatureCalibration(
    schema_version=1,
    system="ch1",
    initialization="cold",
    input_kind="labelled",
    build_id=run.metadata["provenance"]["build_id"],
    fit_sha256="a" * 64,
    cutoff=datetime(2025, 12, 1, tzinfo=UTC),
    intercept=0.2,
    slope=0.9,
    bridge_offset=-1.0,
    floor=0.7,
    scale=1.1,
)
diagnostics = fit.apply(run, "valley/network", ["valley"])
assert diagnostics.sizes["time"] == 2
print(diagnostics[["raw_subzero", "calibrated_subzero"]])
```

For a real study obtain a frozen JSON file from the calibration provider and
check its file digest against an independently registered copy before loading it.

```python
from pathlib import Path
from stradacast import TemperatureCalibration

fit = TemperatureCalibration.model_validate_json(Path("temperature.json").read_bytes())
diagnostics = fit.apply(run, network, sample_ids)
```

## Fit schema 1

The file contains exactly the fields in the first example. The two 64-character
lowercase hexadecimal fields identify the original forecast build and the SHA-256
of the training manifest. Use the build recorded when fitting. The cutoff must
include a time zone and precede the new forecast issue. The system, input kind
and initialization must match the training design. Keep the deployment record
and approved use population with the fit. A digest cannot authenticate a provider.

Let m and s denote the equally weighted mean and population standard deviation
of all published pavement members. The adjusted mean is
`intercept + slope * m + bridge_offset * is_bridge` in °C. The adjusted standard
deviation is `hypot(floor, scale * s)` in °C. Both offsets are in [−10, 10],
the slope in [0, 2], the floor in [0.05, 10] and the scale in [0, 5].
The subzero diagnostic uses the raw fraction strictly below zero and the
Gaussian cumulative probability at zero.

## Data boundaries

Use the complete unassisted Balanced v2 ensemble with adaptive snow, equal
weights and representative member output. The reader verifies the result and
network, preserves sample order and quality flags, and selects available exact
hourly leads 1–24. Shorter runs return the available subset. Control runs,
observation-assisted forecasts and summary-only products are ineligible.
The returned xarray dataset contains `raw_mean`, `raw_spread`, `raw_subzero`
and corresponding `calibrated_*` fields. Unsupported rows remain missing.
The attributes record hourly output and the original sampling interval, the run identity, build, cutoff, training manifest digest
and SHA-256 of the normalized calibration JSON.

Fitting, QC and held-out scoring belong in a separate evaluation environment.
Freeze a fit on earlier outcomes, assess later issues and distinct sites, and
evaluate probability scores and threshold decisions separately. Keep unassisted
forecast trajectories for independent comparison. No live validation or
operational suitability is implied.
