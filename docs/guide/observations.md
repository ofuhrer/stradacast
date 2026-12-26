# Optional road temperatures

StradaCast runs observation-free by default. Omit the `observations` table to keep that behaviour. There is no automatic search, provider client or network request for observations.

The experimental option uses untreated Balanced v2 and two [deterministic analyses](history.md). Keep the analyses independent of all road measurements. The caller handles sensor matching, permissions, quality control, clock accuracy and availability. A forecast with observations must be identified separately in evaluations. Temperature agreement alone cannot establish ice or wetness skill.

## Choose a mode

| Mode | Installed sample with eligible surface reading | Ungauged sample |
| --- | --- | --- |
| `measured` | Initialize the physical column | Ordinary forecast |
| `nearby` | Contribute an innovation while retaining the original column | Separate pavement temperature estimate |
| `both` | Initialize the column and contribute its **pre-update** innovation | Same separate estimate |

An active installation with no usable reading always keeps the ordinary forecast. Include deployments even during outages. Otherwise the sample can appear ungauged. Withhold both the installation and its readings when testing genuinely ungauged targets.

## Try it offline

From a source checkout, run the following commands with the installed package.

```sh
uv run --locked python examples/synthetic.py
uv run --locked python examples/observations.py
```

The example builds a temporary network with three donors, an ungauged target, a bridge, a sensor outage and an unsupported tunnel. It fabricates a two-hour history and writes an observation packet. For your own run, prepare your network and create compatible checkpoints from independent weather. Use the same network order, mask, analysis design and epoch for both. In an existing forecast TOML, set these options for a 00 UTC start.

```toml
[execution]
ensemble = "balanced-v2"
initialization = "analysis"
analysis = "analysis/20260101T0000Z"

[observations]
mode = "both"
previous_analysis = "analysis/20251231T2300Z"
path = "packet.json"
radius_km = 30
```

Paths are relative to the file declaring them. Choose a maximum distance in (0, 500] km for `nearby` or `both`. Omit `radius_km` for `measured`. The example radius illustrates the setting. Choose and evaluate the radius for your own network. Cold starts, spin-up, forecast restarts and other designs cannot supply the two analyses.

```sh
stradacast plan --config run.toml --model ch1 --init-time 2026-01-01T00:00Z
stradacast validate --config run.toml --model ch1 --init-time 2026-01-01T00:00Z
stradacast forecast --config run.toml --model ch1 --init-time 2026-01-01T00:00Z
stradacast inspect --config run.toml --verify
```

Planning is offline. Validation and execution each check the packet and both checkpoints. Freeze these inputs between commands. A missing or unreadable file fails the run. Use an empty `readings` list to represent a known outage.

## Local packet schema 1

Use a single JSON object. This abbreviated example supplies just one gauge, sufficient for measured initialization. Use the exact string `sample_id` from the prepared `samples.parquet`. Verify the deployment against that network version and road level before creating the packet.

```json
{
  "schema_version": 1,
  "installations": [
    {"sensor": "s1", "sample": "a", "structure": "open",
     "start": "2025-12-01T00:00:00Z", "end": "2026-02-01T00:00:00Z"}
  ],
  "readings": [
    {"sensor": "s1", "observed": "2025-12-31T23:40:00Z",
     "received": "2025-12-31T23:55:00Z", "depth": 0.0,
     "degrees_c": 1.3, "quality": 4}
  ]
}
```

- Use offset-aware timestamps. The cutoff is the requested UTC initialization time, even on delayed runs. `received` is the first time this value and quality decision were available. Keep actual receipts or document any assumed delays externally.
- One sensor per sample and one sample per sensor at any instant in the reporting window. Active means `start <= cutoff < end`. Unknown active samples, structure mismatches, ambiguous deployments and malformed records fail validation. Structures are `open` or `bridge`.
- Require `start <= observed <= received <= cutoff` and age at most 60 minutes. Accept finite Celsius temperatures from −80 through 80 with integer quality 4 (externally accepted). Null is missing. Depth in metres is 0, 0.07 or 0.30. Unknown or inactive sensors and ineligible reports are ignored.
- Reject every as-of duplicate for the same site, depth and measurement instant before quality selection. An older unique report within the window can qualify. Use the newest eligible value at each depth. Subsurface readings alone cannot start an update. Unsupported samples never contribute.

## Python and output

Use `Forecast.from_config("run.toml")` for the same file path. To provide data in memory, omit `observations.path` and pass a `RoadObservations` object. Create it directly with tuples of `Installation` and `Reading` or parse a packet.

```python
from datetime import UTC, datetime
from pathlib import Path
from stradacast import Config, Forecast, RoadObservations

cfg = Config.load("run.toml", observations={"path": None})
packet = RoadObservations.model_validate_json(Path("packet.json").read_bytes())
forecast = Forecast(cfg, observations=packet)
result = forecast.run("ch1", datetime(2026, 1, 1, tzinfo=UTC))
print(result.verify()["observations"])
with result.open("observations") as audit:
    print(audit.initialized.sum().compute())
estimate = result.series(
    cfg.geography.network,
    ["target"],
    ["pavement_temperature_estimate", "nearby_applied"],
    group="observations",
)
```

Use a target ID present in the prepared network. The last call requires `both` or `nearby`. The optional `observations` group has its own schema 1 within forecast schema 2. It uses the ordinary sample index, time endpoints and physical draw labels. It is independent of member export filters.

| Field | Meaning |
| --- | --- |
| `deployed`, `initialized` | Active installation and physical update flags per sample |
| `age_minutes` | Eligible profile age per sample and `depth_m`, NaN where unused or unavailable. Only the surface contributes to nearby transfer. |
| `heat_j_m2` | Signed heat added to four layers by initialization per sample and draw, zero without an update |
| `donor_count`, `nearest_km`, `third_km` | For ungauged samples, eligible count capped at three, nearest distance within radius and third distance when applied. Missing distances are NaN. |
| `nearby_applied` | Whether the spatial correction was used at this sample and time |
| `pavement_temperature_estimate` | Full physical × weather median in °C plus any nearby correction. Unsupported rows are NaN. |

The last three rows apply only to nearby modes. The manifest records mode, radius, cutoff, normalized packet digest, both analysis manifest digests, site counts and report rejection counts. The digest covers the entire packet in supplied order, including rejected rows. Keep the original inputs under separate access controls. Diagnostics omit raw temperatures and sensor identifiers. Treat derived fields and local run paths as potentially sensitive.

## Numerical contract and limitations

For each depth, linearly interpolate the preceding and current simulated profiles to the observation time. Interpolate by depth between layer centres in each draw, using the top cell for the surface. Ignore depths below the deepest centre in any draw. Subtract the ensemble median from the reading, clip the difference to ±8 °C and multiply by `exp(−age_hours / 4)`.

For a measured update, linearly interpolate these increments between the top centre and accepted depths. Below the last point, damp exponentially with a 0.10 m scale. Add the increments to each draw before replicating it across weather members. Liquid water limits the top temperature to at least 0 °C. Ice, frost or snow limit it to at most 0 °C. Preserve snow skin temperature under snow, otherwise use the updated top layer. Keep all masses and snow age unchanged at initialization. Sum layer thickness times volumetric heat capacity times actual temperature change for the separate heat ledger. Later fluxes, stores and hazard products can change.

For an ungauged road, use the three nearest eligible surface donors of the same structure within the radius, across all blocks. Compute distance on prepared coordinates with 111.2 km per degree and longitude scaled by cosine of mean latitude. Break ties by sample ID. Use the inverse-square weighted mean of surface innovations times `exp(−lead_hours / 4)` through +24 h. Fall back to the original local median beyond +24 h, with fewer than three donors or with a co-located donor. Never propagate this estimate into the column, weather, classifications, events or checkpoint. Distance alone cannot account for shading, exposure, elevation, traffic or treatment differences.

The search uses bounded tiles. Work grows with targets times donors. The normalized packet must fit in memory. Check `validate` and benchmark a representative subset before scaling up.

## Restart and rollback

Each forecast forks immutable, unassisted history. If any physical update occurred, its saved endpoints are terminal and rejected for restart. Nearby-only and complete-fallback states follow the ordinary restart contract. To roll back, remove the `observations` table and the Python packet argument and rerun from the same original analysis into a fresh output directory. Pin prior results by run ID for comparison.
