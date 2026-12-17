"""Contiguous batch adapter to the native road column model."""

from datetime import datetime
from typing import Protocol

import geopandas as gp
import numpy as np
import xarray as xr

from . import _core
from .config import Material, Physics, Scenario

STATE = (
    "pavement_temperature",
    "temperature_l2",
    "temperature_l3",
    "temperature_l4",
    "water",
    "ice",
    "frost",
    "snow",
    "salt",
    "snow_age",
    "surface_temperature",
)
DIAGNOSTICS = (
    "net_flux",
    "net_radiation",
    "sensible_heat",
    "latent_heat",
    "precipitation_heat",
    "traffic_heat",
    "deck_heat",
    "precipitation_input",
    "vapour_transfer",
    "runoff",
    "spray",
    "ploughed",
    "salt_added",
    "salt_removed",
    "melt_net",
    "energy_error",
    "water_error",
    "salt_error",
)
OUTPUT = (*STATE, *DIAGNOSTICS, "process", "freezing_temperature", "snow_density")
MET = (
    "air_temperature",
    "specific_humidity",
    "pressure",
    "wind_speed",
    "rain",
    "solid",
    "direct",
    "diffuse",
    "longwave",
    "wet_bulb",
)
DIMS = ("sample", "member", "time")


class SimulationError(RuntimeError):
    """Invalid numerical state or conservation violation."""


class Model(Protocol):
    version: str

    def simulate(
        self,
        forcing: xr.Dataset,
        points: gp.GeoDataFrame,
        scenario: Scenario,
        initial: np.ndarray | None,
        minutes: int,
        threads: int,
    ) -> tuple[xr.Dataset, np.ndarray]: ...


def parameters(profile: Material, deck: bool, dt: int) -> np.ndarray:
    thickness = np.asarray(profile.thickness_m)
    c = thickness * np.asarray(profile.heat_capacity)
    r = 0.5 * thickness / np.asarray(profile.conductivity)
    g = 1 / (r[:-1] + r[1:])
    if np.any(dt * (np.r_[150.0, g] + np.r_[g, 8.0]) / c >= 1):
        raise ValueError("Explicit step unstable for material. Reduce step_seconds.")
    return np.array(
        [
            *c,
            *g,
            profile.emissivity,
            profile.albedo,
            profile.roughness_m,
            profile.retention_mm,
            float(deck),
            0.0,
        ]
    )


def schedule(
    cfg: Physics, scenario: Scenario, start: datetime, hours: int
) -> np.ndarray:
    dt = cfg.step_seconds
    actions = np.zeros((hours * 3600 // dt, 2))
    for action in cfg.actions:
        k = int((action.time - start).total_seconds() // dt)
        if 0 <= k < len(actions):
            if scenario in ("winter_maintenance", "preventive_salting"):
                actions[k, 0] += action.salt_g_m2 / 1000
            if scenario == "winter_maintenance":
                actions[k, 1] = 1 - (1 - actions[k, 1]) * (1 - action.plough_fraction)
    return actions


def cold_start(forcing: xr.Dataset) -> np.ndarray:
    """Dry, salt-free equal-depth profile initialized from local ICON T_G."""
    t = forcing.ground_temperature.values[..., 0]
    x = np.zeros((*t.shape, len(STATE)))
    x[..., :4] = t[..., None]
    x[..., 10] = t
    return x


class ColumnModel:
    version = _core.MODEL_VERSION

    def __init__(self, physics: Physics):
        self.cfg = physics

    def simulate(
        self,
        forcing: xr.Dataset,
        points: gp.GeoDataFrame,
        scenario: Scenario,
        initial: np.ndarray | None,
        minutes: int,
        threads: int,
    ) -> tuple[xr.Dataset, np.ndarray]:
        cfg = self.cfg
        start = datetime.fromisoformat(forcing.attrs["cycle"])
        n, m, h = (forcing.sizes[d] for d in ("sample", "member", "hour"))
        if not np.array_equal(forcing["sample"].values, points.sample_id):
            raise ValueError("Forcing and sample order differ")
        if minutes not in (10, 15, 30, 60):
            raise ValueError("Unsupported cadence")
        dt = cfg.step_seconds
        kt = (h - 1) * 60 // minutes
        state = (
            cold_start(forcing)
            if initial is None
            else np.array(initial, dtype=float, order="C", copy=True)
        )
        if (
            state.shape != (n, m, len(STATE))
            or not np.isfinite(state).all()
            or np.any(state[..., 4:10] < 0)
        ):
            raise ValueError("Invalid initial road state")
        met = np.zeros((n, m, h, len(MET) + 1), dtype=float)
        for j, k in enumerate(MET):
            met[..., j] = forcing[k].values
        met[..., 7] += forcing.reflected.values
        met[:, :, 0, 4:9] = 0
        hour = (start.hour + np.arange(h) - 1) % 24
        met[..., -1] = np.where((hour >= 5) & (hour < 20), 1.0, 0.15)
        if not np.isfinite(met).all():
            raise SimulationError("Nonfinite required forcing")
        beam = np.repeat(forcing.beam_factor.values, m, axis=0).astype(float, order="C")
        actions = schedule(cfg, scenario, start, h - 1)
        deck = points.structure.to_numpy() == "bridge"
        normal = parameters(getattr(cfg, cfg.material), cfg.material == "deck", dt)
        materials = np.where(deck[:, None], parameters(cfg.deck, True, dt), normal)
        if scenario != "natural":
            materials[:, -1] = np.where(
                points.category.isin(
                    ["Autobahn", "Autostrasse", "10m Strasse", "8m Strasse"]
                ),
                1.5,
                0.6,
            )
        results = np.empty((n * m, kt, len(OUTPUT)))
        _core.advance(
            state.reshape(n * m, -1),
            met.reshape(n * m, h, -1),
            beam,
            np.repeat(materials, m, axis=0),
            actions,
            results,
            dt,
            minutes * 60 // dt,
            threads,
        )
        if (
            not np.isfinite(results).all()
            or np.any(results[..., 4:10] < 0)
            or np.any(results[..., 26:29] > [1.0e-5, 1.0e-10, 1.0e-12])
        ):
            raise SimulationError(
                "Nonphysical store, nonfinite result or excessive balance residual"
            )
        raw = results.reshape(n, m, kt, -1)
        times = np.datetime64(start.replace(tzinfo=None), "ns") + np.arange(
            1, kt + 1
        ) * np.timedelta64(minutes, "m")
        ds = xr.Dataset(
            {k: (DIMS, raw[..., j]) for j, k in enumerate(OUTPUT)},
            coords={
                "sample": forcing["sample"],
                "member": forcing.member,
                "time": times,
            },
        )
        ds["process"] = ds.process.astype("uint8")
        ds["retention_capacity"] = ("sample", materials[:, 10])
        ds.attrs.update(
            model_version=self.version, scenario=scenario, interval_minutes=minutes
        )
        return ds, state
