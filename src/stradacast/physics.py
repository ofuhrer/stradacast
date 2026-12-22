"""Contiguous batch adapter to the native road column model."""

from collections.abc import Callable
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
PRODUCT_FIELDS = (
    *STATE,
    *DIAGNOSTICS,
    "process",
    "freezing_temperature",
    "snow_density",
)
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
OUTPUT = (
    *PRODUCT_FIELDS,
    "solid_export",
    "snow_to_ice",
    "traffic_bare",
    "traffic_snow",
    "traffic_ice",
    "traffic_untapped",
    "skin_melt",
    "evaporation",
    "snow_sublimation",
    "ice_sublimation",
    "frost_sublimation",
    "condensation",
    "frost_deposition",
    "warm_snow_input",
    "contact_melt",
    "contact_freeze",
    "mobile_evaporation",
)
EXTRA_DIAGNOSTICS = OUTPUT[len(PRODUCT_FIELDS) :]
THERMAL_FLUX = EXTRA_DIAGNOSTICS[2:6]
MAINTENANCE = frozenset(("preventive_salting", "winter_maintenance"))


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
            if scenario in MAINTENANCE:
                actions[k, 0] += action.salt_g_m2 / 1000
            if scenario == "winter_maintenance":
                actions[k, 1] = 1 - (1 - actions[k, 1]) * (1 - action.plough_fraction)
    return actions


def cold_start(forcing: xr.Dataset) -> np.ndarray:
    """Dry, salt-free isothermal profile initialized from local ICON T_G."""
    t = forcing.ground_temperature.values[..., 0]
    x = np.zeros((*t.shape, len(STATE)))
    x[..., :4] = t[..., None]
    x[..., 10] = t
    return x


def _attenuation(material: Material) -> np.ndarray:
    """Decay of a daily temperature wave between the first and deeper centres."""
    diffusivity = np.asarray(material.conductivity) / material.heat_capacity
    depth = np.sqrt(diffusivity * (86400.0 / np.pi))
    scaled = np.asarray(material.thickness_m) / depth
    return np.exp(-np.cumsum(0.5 * (scaled[:-1] + scaled[1:])))


def _damp_layers(
    state: np.ndarray, points: gp.GeoDataFrame, cfg: Physics, background: np.ndarray
) -> None:
    """Set only layers 2–4, using a background per sample and optionally per member."""
    deck = points.structure.to_numpy() == "bridge"
    weights = np.where(
        deck[:, None],
        _attenuation(cfg.deck),
        _attenuation(getattr(cfg, cfg.material)),
    )
    air = background[..., None]
    state[..., 1:4] = air + (state[..., :1] - air) * weights[:, None, :]


class ColumnModel:
    version = _core.MODEL_VERSION

    def __init__(self, physics: Physics, *, traffic_scale: float = 1.0):
        if (
            not np.isfinite(traffic_scale)
            or traffic_scale < 0
            or 300 % physics.step_seconds
        ):
            raise ValueError("Invalid traffic or time step")
        self.traffic_scale = traffic_scale
        self.cfg = physics

    def initial_state(self, forcing: xr.Dataset, points: gp.GeoDataFrame) -> np.ndarray:
        """Construct the configured dry profile once, at the first cycle only."""
        if not np.array_equal(forcing["sample"].values, points.sample_id):
            raise ValueError("Forcing and sample order differ")
        state = cold_start(forcing)
        if self.cfg.cold_profile == "damped":
            # Air is a proxy for the background, not an observed deep temperature.
            # Keep the skin, upper pavement and all stores exactly as initialized.
            _damp_layers(
                state, points, self.cfg, forcing.air_temperature.values[..., 0]
            )
        return state

    def simulate(
        self,
        forcing: xr.Dataset,
        points: gp.GeoDataFrame,
        scenario: Scenario,
        initial: np.ndarray | None,
        minutes: int,
        threads: int,
    ) -> tuple[xr.Dataset, np.ndarray]:
        batch = _ColumnBatch(self, forcing, points, minutes, threads)
        return batch.run(scenario, initial)


def _traffic(scenario: Scenario) -> bool:
    return scenario != "natural"


def _same_state(a: np.ndarray | None, b: np.ndarray | None) -> bool:
    if a is b:
        return True
    if a is None or b is None or a.dtype != np.float64 or b.dtype != np.float64:
        return False
    # A tiny difference, even the sign of a zero, must survive a restart.
    return np.array_equal(a.view(np.uint64), b.view(np.uint64))


def scenario_groups(
    model: Model,
    scenarios: tuple[Scenario, ...],
    states: list[np.ndarray | None],
    start: datetime,
    hours: int,
) -> list[list[int]]:
    """Share adjacent native runs only for identical inputs in this block and cycle."""
    if type(model) is not ColumnModel or len(scenarios) == 1:
        return [[j] for j in range(len(scenarios))]
    groups: list[list[int]] = []
    previous = None
    for j, scenario in enumerate(scenarios):
        key = (
            _traffic(scenario),
            schedule(model.cfg, scenario, start, hours).tobytes(),
        )
        if key == previous and _same_state(states[j - 1], states[j]):
            groups[-1].append(j)
        else:
            groups.append([j])
        previous = key
    return groups


def bind_scenarios(
    model: Model,
    forcing: xr.Dataset,
    points: gp.GeoDataFrame,
    minutes: int,
    threads: int,
    *,
    recycle_output: bool = False,
) -> Callable[[Scenario, np.ndarray | None], tuple[xr.Dataset, np.ndarray]]:
    """Prepare one block and cycle. Only recycle after consuming all previous views."""
    if type(model) is ColumnModel:
        return _ColumnBatch(
            model, forcing, points, minutes, threads, recycle_output
        ).run

    def run(scenario: Scenario, initial: np.ndarray | None):
        return model.simulate(forcing, points, scenario, initial, minutes, threads)

    return run


def _plough_reuse(
    previous: np.ndarray,
    initial: np.ndarray,
    actions: np.ndarray,
    other: np.ndarray,
    stride: int,
    supported: np.ndarray,
) -> np.ndarray | None:
    """Certify no change for each native trajectory at every differing plough pass."""
    if not np.array_equal(actions[:, 0], other[:, 0]):
        return None
    passes = np.flatnonzero(actions[:, 1] != other[:, 1])
    if np.any(passes % stride):
        return None  # No exact pre-action state between output endpoints.
    # Masking may have modified the previous output at unsupported samples.
    keep = np.repeat(supported, initial.shape[1])
    snow = STATE.index("snow")
    for step in passes:
        # Ploughing precedes precipitation. The previous endpoint is the
        # unrounded snow store before the action, even if snow falls this step.
        before = (
            initial[..., snow].reshape(-1)
            if step == 0
            else previous[:, snow, step // stride - 1]
        )
        keep &= before == 0.0
    return keep


class _ColumnBatch:
    """Inputs shared only across scenarios of the same spatial block and cycle."""

    def __init__(
        self,
        model: ColumnModel,
        forcing: xr.Dataset,
        points: gp.GeoDataFrame,
        minutes: int,
        threads: int,
        recycle_output: bool = False,
    ):
        self.model = model
        self.recycle_output = recycle_output
        self.prior: tuple[np.ndarray | None, np.ndarray, np.ndarray] | None = None
        self.forcing = forcing
        self.minutes = minutes
        self.threads = threads
        cfg = model.cfg
        start = datetime.fromisoformat(forcing.attrs["cycle"])
        n, m, h = (forcing.sizes[d] for d in ("sample", "member", "hour"))
        if not np.array_equal(forcing["sample"].values, points.sample_id):
            raise ValueError("Forcing and sample order differ")
        if minutes not in (10, 15, 30, 60):
            raise ValueError("Unsupported cadence")
        dt = cfg.step_seconds
        kt = (h - 1) * 60 // minutes
        met = np.empty((n, m, h, len(MET) + 1), dtype=float)
        for j, k in enumerate(MET):
            met[..., j] = forcing[k].values
        met[..., 7] += forcing.reflected.values
        met[:, :, 0, 4:9] = 0
        hour = (start.hour + np.arange(h) - 1) % 24
        met[..., -1] = np.where((hour >= 5) & (hour < 20), 1.0, 0.15)
        if not np.isfinite(met).all():
            raise SimulationError("Nonfinite required forcing")
        self.beam = np.ascontiguousarray(forcing.beam_factor.values, dtype=float)
        deck = points.structure.to_numpy() == "bridge"
        normal = parameters(getattr(cfg, cfg.material), cfg.material == "deck", dt)
        self.materials = np.where(deck[:, None], parameters(cfg.deck, True, dt), normal)
        self.times = np.datetime64(start.replace(tzinfo=None), "ns") + np.arange(
            1, kt + 1
        ) * np.timedelta64(minutes, "m")
        self.start = start
        self.met = met.reshape(n * m, h, -1)
        self.points = points

    def run(
        self,
        scenario: Scenario,
        initial: np.ndarray | None,
        *,
        keep: set[str] | None = None,
        workers: _core.Workers | None = None,
        adaptive_snow: bool = False,
    ) -> tuple[xr.Dataset, np.ndarray]:
        cfg = self.model.cfg
        names = OUTPUT if keep is None else tuple(k for k in OUTPUT if k in keep)
        indices = None if keep is None else [OUTPUT.index(k) for k in names]
        if keep is not None and self.recycle_output:
            raise ValueError("Projected output cannot reuse a previous trajectory")
        forcing = self.forcing
        n, m, h = (forcing.sizes[d] for d in ("sample", "member", "hour"))
        state = (
            self.model.initial_state(forcing, self.points)
            if initial is None
            else np.array(initial, dtype=float, order="C", copy=True)
        )
        if (
            state.shape != (n, m, len(STATE))
            or not np.isfinite(state).all()
            or np.any(state[..., 4:10] < 0)
        ):
            raise ValueError("Invalid initial road state")
        actions = schedule(cfg, scenario, self.start, h - 1)
        materials = self.materials.copy()
        if _traffic(scenario):
            materials[:, -1] = self.model.traffic_scale * np.where(
                self.points.category.isin(
                    ["Autobahn", "Autostrasse", "10m Strasse", "8m Strasse"]
                ),
                1.5,
                0.6,
            )
        kt = len(self.times)
        stride = self.minutes * 60 // cfg.step_seconds
        reuse = None
        maintenance = scenario in MAINTENANCE
        if self.prior is not None and maintenance:
            old_initial, old_actions, results = self.prior
            if _same_state(old_initial, initial):
                reuse = _plough_reuse(
                    results,
                    state,
                    actions,
                    old_actions,
                    stride,
                    self.points.supported.to_numpy(),
                )
        else:
            self.prior = None
            results = np.empty((n * m, len(names), kt))
        valid = _core.advance_fields(
            state.reshape(n * m, -1),
            self.met,
            self.beam,
            materials,
            actions,
            results,
            cfg.step_seconds,
            stride,
            self.threads,
            reuse,
            indices,
            workers,
            adaptive_snow,
        )
        if not valid:
            raise SimulationError(
                "Nonphysical store, nonfinite result or excessive balance residual"
            )
        if self.recycle_output and maintenance:
            self.prior = initial, actions, results
        raw = results.reshape(n, m, len(names), kt)
        ds = xr.Dataset(
            {k: (DIMS, raw[:, :, j, :]) for j, k in enumerate(names)},
            coords={
                "sample": forcing["sample"],
                "member": forcing.member,
                "time": self.times,
            },
        )
        if "process" in ds:
            ds["process"] = ds.process.astype("uint8")
        ds["retention_capacity"] = ("sample", materials[:, 10])
        ds.attrs.update(
            model_version=self.model.version,
            scenario=scenario,
            interval_minutes=self.minutes,
        )
        return ds, state
