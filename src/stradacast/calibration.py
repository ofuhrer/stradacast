"""Explicit postprocessing of a pinned Balanced v2 publication."""

from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pandas as pd
import xarray as xr
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from scipy.special import ndtr

from .ensemble import BalancedV2
from .storage import Result

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class TemperatureCalibration(BaseModel):
    """A frozen Gaussian fit for one forecast design and hourly leads 1–24.

    Load a trusted schema 1 JSON file with model_validate_json. No fit is
    bundled. The forecast and all checkpoint files remain unchanged.
    """

    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, allow_inf_nan=False
    )

    schema_version: Literal[1]
    system: Literal["ch1", "ch2"]
    initialization: Literal["cold", "restart", "spinup", "analysis"]
    input_kind: Literal["labelled", "grib"]
    build_id: Digest
    fit_sha256: Digest
    cutoff: AwareDatetime
    intercept: float = Field(ge=-10, le=10)
    slope: float = Field(ge=0, le=2)
    bridge_offset: float = Field(ge=-10, le=10)
    floor: float = Field(ge=0.05, le=10)
    scale: float = Field(ge=0, le=5)

    def apply(
        self, result: Result, network: str | Path, samples: list[str]
    ) -> xr.Dataset:
        """Return raw and calibrated temperature diagnostics at exact hourly endpoints."""
        meta = result.verify()
        provenance = meta.get("provenance", {})
        cycle = datetime.fromisoformat(meta["init_time"])
        members = list(range(11 if self.system == "ch1" else 21))
        required = {
            "schema": 1,
            "engine": BalancedV2.design,
            "ensemble": "balanced-v2",
            "weighting": "equal",
            "adaptive_snow": True,
            "physical_count": 16,
            "build_id": self.build_id,
            "initialization": self.initialization,
            "input_kind": self.input_kind,
        }
        if (
            meta["model"] != self.system
            or "observations" in meta
            or any(provenance.get(k) != v for k, v in required.items())
            or meta["expected_members"] != members
            or meta["road_trajectories"] != 16 * len(members)
        ):
            raise ValueError(
                "Calibration requires a matching full unassisted Balanced v2 run"
            )
        if cycle <= self.cutoff:
            raise ValueError("Forecast issue must follow the calibration cutoff")
        data = result.series(
            network,
            samples,
            ["pavement_temperature"],
            start=cycle + timedelta(hours=1),
            end=cycle + timedelta(hours=24),
        )
        t = data.pavement_temperature
        if (
            t.attrs["units"] != "degC"
            or list(t.member.values) != members
            or list(t.physical.values) != meta["physical_draws"]
        ):
            raise ValueError("Unexpected temperature units or trajectory axes")
        leads = pd.DatetimeIndex(t.time.values, tz="UTC") - cycle
        hourly = leads.isin(pd.timedelta_range("1h", periods=24, freq="h"))
        if not hourly.any() or not leads.is_unique:
            raise ValueError("Require unique hourly forecast endpoints")
        data = data.isel(time=hourly)
        folder = Path(network)
        if not (folder / "network.json").is_file():
            folder = folder / meta["network_version"]
        structures = (
            pd.read_parquet(
                folder / "samples.parquet", columns=["sample_id", "structure"]
            )
            .set_index("sample_id")
            .loc[samples, "structure"]
        )
        supported = data.supported.values.astype(bool)
        if not structures[supported].isin(["open", "bridge"]).all():
            raise ValueError("Unknown supported road structure")
        x = data.pavement_temperature.transpose(
            "sample_id", "time", "physical", "member"
        ).values.astype(float)
        if not np.isfinite(x[supported]).all():
            raise ValueError("Incomplete supported temperature ensemble")
        x[~supported] = np.nan
        mean = x.mean(axis=(2, 3))
        spread = x.std(axis=(2, 3))
        mu = (
            self.intercept
            + self.slope * mean
            + self.bridge_offset * structures.eq("bridge").to_numpy()[:, None]
        )
        sd = np.hypot(self.floor, self.scale * spread)
        out = data.drop_vars("pavement_temperature")
        for key, values, unit in [
            ("raw_mean", mean, "degC"),
            ("raw_spread", spread, "degC"),
            ("raw_subzero", (x < 0).mean(axis=(2, 3)), "1"),
            ("calibrated_mean", mu, "degC"),
            ("calibrated_spread", sd, "degC"),
            ("calibrated_subzero", ndtr(-mu / sd), "1"),
        ]:
            out[key] = (
                ("sample_id", "time"),
                np.where(supported[:, None], values, np.nan),
                {"units": unit},
            )
        out.attrs.update(
            source_interval_minutes=data.attrs["interval_minutes"],
            interval_minutes=60,
            calibration_sha256=sha256(self.model_dump_json().encode()).hexdigest(),
            fit_sha256=self.fit_sha256,
            calibration_cutoff=self.cutoff.isoformat(),
            build_id=self.build_id,
            system=self.system,
        )
        return out
