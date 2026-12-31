"""Immutable execution plans. Lists replace earlier lists. Tables merge recursively."""

import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationInfo,
    field_validator,
    model_validator,
)

from .grib import MODELS, Request

Scenario = Literal[
    "natural", "representative", "preventive_salting", "winter_maintenance"
]
SCENARIOS: tuple[Scenario, ...] = (
    "natural",
    "representative",
    "preventive_salting",
    "winter_maintenance",
)


class Settings(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", allow_inf_nan=False, validate_default=True
    )


class Point(Settings):
    id: str = Field(min_length=1)
    lon: float = Field(ge=5.8, le=10.7)
    lat: float = Field(ge=45.7, le=47.9)
    elevation: float = Field(ge=0, le=5000)
    bearing: float | None = Field(default=None, ge=0, lt=360)
    structure: Literal["open", "bridge", "tunnel", "covered"] = "open"


class Geography(Settings):
    network: Path = Path("network")
    points: tuple[Point, ...] = ()
    bbox: tuple[float, float, float, float] | None = None
    polygon: Path | None = None
    cantons: tuple[str, ...] = ()
    municipalities: tuple[int, ...] = ()
    categories: tuple[str, ...] = ()
    road_ids: tuple[str, ...] = ()
    road_plan: Path | None = Field(None, exclude_if=lambda v: v is None)
    road_plan_sha256: str | None = Field(
        None, pattern="^[a-f0-9]{64}$", exclude_if=lambda v: v is None
    )
    elevation: tuple[float, float] | None = None
    spacing_m: float = Field(100, gt=0, le=1000)
    exposure: Literal["terrain", "surface", "open"] = "surface"

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if (self.road_plan is None) != (self.road_plan_sha256 is None):
            raise ValueError("Supply road_plan and road_plan_sha256 together")
        if self.road_plan is not None and (
            self.points
            or self.bbox
            or self.polygon
            or self.cantons
            or self.municipalities
            or self.categories
            or self.road_ids
            or self.elevation
            or self.spacing_m != 100
        ):
            raise ValueError(
                "The road plan supplies the complete selection and spacing"
            )
        if self.bbox:
            w, s, e, n = self.bbox
            if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
                raise ValueError("Expected west, south, east, north in WGS84")
        if self.elevation and self.elevation[0] > self.elevation[1]:
            raise ValueError("Inverted elevation bounds")
        if len({p.id for p in self.points}) != len(self.points):
            raise ValueError("Duplicate point IDs")
        return self


class Weather(Settings):
    loader: Literal["ogd", "directory"] = "ogd"
    path: Path = Path("weather")
    pattern: str = "**/*"
    synthetic: bool = Field(False, strict=True)
    cache: bool | Literal["cells"] = False

    @model_validator(mode="after")
    def check_cell_cache(self) -> Self:
        if self.synthetic and self.loader != "directory":
            raise ValueError("Synthetic weather requires the directory loader")
        if self.cache == "cells" and self.loader != "ogd":
            raise ValueError("The cells cache requires the built-in OGD loader")
        return self


class Action(Settings):
    time: datetime
    salt_g_m2: float = Field(0, ge=0, le=200)
    plough_fraction: float = Field(0, ge=0, le=1)

    @field_validator("time")
    @classmethod
    def check_time(cls, v: datetime) -> datetime:
        return utc(v)


Four = tuple[float, float, float, float]


class Material(Settings):
    thickness_m: Four = (0.02, 0.06, 0.14, 0.36)
    conductivity: Four = (1.5, 1.5, 1.6, 1.6)
    heat_capacity: Four = (2e6, 2e6, 2e6, 2e6)
    emissivity: float = Field(0.95, gt=0, le=1)
    albedo: float = Field(0.12, ge=0, le=1)
    roughness_m: float = Field(0.005, gt=0, lt=0.5)
    retention_mm: float = Field(0.3, ge=0)

    @model_validator(mode="after")
    def positive(self) -> Self:
        if min(*self.thickness_m, *self.conductivity, *self.heat_capacity) <= 0:
            raise ValueError("Thermal coefficients must be positive")
        return self


class Physics(Settings):
    engine: Literal["column-3"] = "column-3"
    asphalt: Material = Material()
    heavy_asphalt: Material = Material(
        thickness_m=(0.03, 0.09, 0.2, 0.45), conductivity=(1.7, 1.7, 1.6, 1.6)
    )
    concrete: Material = Material(conductivity=(2.0, 2.0, 2.0, 1.6), albedo=0.28)
    deck: Material = Material(
        thickness_m=(0.02, 0.04, 0.06, 0.08), conductivity=(1.5, 1.5, 2.0, 2.0)
    )

    @field_validator("asphalt", "heavy_asphalt", "concrete", "deck", mode="before")
    @classmethod
    def inherit_profile(cls, value: Any, info: ValidationInfo) -> Any:
        """Sparse mappings override the named profile. Material objects replace it."""
        if isinstance(value, dict) and info.field_name:
            default = cls.model_fields[info.field_name].default
            if isinstance(default, Material):
                return {**default.model_dump(), **value}
        return value

    mode: Literal["standard", "advanced"] = "standard"
    cold_profile: Literal["ground", "damped"] = "damped"
    material: Literal["asphalt", "heavy_asphalt", "concrete", "deck"] = "asphalt"
    step_seconds: int = Field(60, ge=1, le=60, strict=True)
    actions: tuple[Action, ...] = ()


class Execution(Settings):
    control: bool = False
    ch2_sampling: Literal["full", "rotating-4-v1"] = Field(
        "full", exclude_if=lambda v: v == "full"
    )
    hours: int | None = Field(default=None, ge=1, le=120, strict=True)
    ensemble: Literal["balanced-v2", "balanced", "single"] = "balanced-v2"
    adaptive_snow: bool = Field(
        default_factory=lambda data: (
            data.get("ensemble") in ("balanced-v2", "balanced")
        ),
        strict=True,
    )
    epoch: datetime | None = None
    scenarios: tuple[Scenario, ...] = ("representative",)
    initialization: Literal["cold", "restart", "spinup", "analysis"] = "cold"
    restart: Path | None = None
    analysis: Path | None = None
    history: tuple[datetime, ...] = ()
    forcing_memory_mib: int = Field(512, ge=1, strict=True)
    memory_mib: int = Field(4096, ge=1, strict=True)
    threads: int | None = Field(None, ge=1, strict=True)
    spatial_workers: int | None = Field(None, ge=1, le=16, strict=True)
    overlap_writes: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class Predicate(Settings):
    variable: str
    operator: Literal["lt", "le", "gt", "ge", "eq"]
    threshold: float


class Reduction(Settings):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    all_of: tuple[Predicate, ...] = Field(min_length=1)


class Statistics(Settings):
    variable: str
    statistics: tuple[Literal["mean", "std", "min", "max", "median"], ...] = ()
    quantiles: tuple[float, ...] = ()


ROAD_EXPORT = (
    "pavement_temperature",
    "surface_temperature",
    "state",
    "conditions",
    "water",
    "snow",
    "ice",
    "freezing_temperature",
)


class Output(Settings):
    profile: Literal[
        "road", "full", "compact", "probabilistic", "members", "research", "diagnostic"
    ] = "road"

    @model_validator(mode="before")
    @classmethod
    def _preset(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        profile = values.get("profile")
        defaults: dict[str, Any] = {}
        if profile in ("compact", "probabilistic"):
            freezing = dict(
                variable="pavement_temperature", operator="lt", threshold=0.0
            )
            wet = dict(variable="water", operator="ge", threshold=0.1)
            defaults.update(
                products="summaries",
                checkpoint=False,
                statistics=["mean"],
                quantiles=[],
                variables=["pavement_temperature"],
                reductions=[
                    dict(name="subzero", all_of=[freezing]),
                    dict(name="wet_subzero", all_of=[freezing, wet]),
                ],
            )
            if profile == "probabilistic":
                defaults.update(
                    statistics=["mean", "median", "std"],
                    quantiles=[0.05, 0.1, 0.25, 0.75, 0.9, 0.95],
                    variables=[
                        "pavement_temperature",
                        "surface_temperature",
                        "state",
                        "conditions",
                    ],
                )
        if profile == "research":
            defaults.update(
                products="both",
                diagnostics=True,
                variables=[
                    "native_air_temperature",
                    "native_ground_temperature",
                    *ROAD_EXPORT,
                    "frost",
                    "air_temperature",
                    "ground_temperature",
                    "precipitation",
                    "wind_speed",
                    "direct",
                    "diffuse",
                    "longwave",
                ],
            )
        if profile == "diagnostic":
            defaults["diagnostics"] = True
        return {**defaults, **values}

    compression: Literal["gzip", "zstd"] = "gzip"
    checkpoint: bool = True
    reductions: tuple[Reduction, ...] = ()
    by_variable: tuple[Statistics, ...] = ()
    path: Path = Path("forecasts")
    interval_minutes: Literal[10, 15, 30, 60] = 60
    products: Literal["members", "summaries", "both"] = "members"
    members: tuple[StrictInt, ...] | None = None
    variables: tuple[str, ...] | None = None
    statistics: tuple[Literal["mean", "std", "min", "max", "median"], ...] = (
        "mean",
        "std",
    )
    quantiles: tuple[float, ...] = (0.1, 0.25, 0.75, 0.9)
    block_points: int = Field(256, gt=0, strict=True)
    block_times: int = Field(4, gt=0, strict=True)
    diagnostics: bool = False

    @property
    def export_variables(self) -> tuple[str, ...] | None:
        if self.variables is not None or self.diagnostics or self.profile == "full":
            return self.variables
        return ROAD_EXPORT


def utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Supply an explicit time zone")
    return value.astimezone(UTC)


def _merge(base: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    for k, v in values.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def _schema_version(value: Any) -> int:
    if type(value) is not int or value != 1:
        raise ValueError(
            "Unsupported schema_version. Use configuration version 1 or migrate the plan."
        )
    return value


def _load(path: Path, chain: tuple[Path, ...]) -> dict[str, Any]:
    path = path.resolve()
    if path in chain:
        raise ValueError(f"Cyclic TOML include at {path.name}")
    with path.open("rb") as f:
        data = tomllib.load(f)
    for group, fields in {
        "weather": ["path"],
        "execution": ["restart", "analysis"],
        "observations": ["path", "previous_analysis"],
        "output": ["path"],
        "geography": ["network", "polygon", "road_plan"],
        "": ["cache"],
    }.items():
        section = data.get(group, {}) if group else data
        if isinstance(section, dict):
            for name in fields:
                if isinstance(section.get(name), str):
                    section[name] = (path.parent / section[name]).resolve()
    if "schema_version" in data:
        _schema_version(data["schema_version"])
    sources = data.pop("include", [])
    if not isinstance(sources, list) or not all(isinstance(x, str) for x in sources):
        raise ValueError("include must be a list of TOML paths")
    base = {}
    for s in sources:
        _merge(base, _load(path.parent / s, (*chain, path)))
    return _merge(base, data)


class ObservationOptions(Settings):
    """An explicit opt-in. Omit path only for a packet supplied to Forecast."""

    mode: Literal["measured", "nearby", "both"]
    previous_analysis: Path
    path: Path | None = None
    radius_km: float | None = Field(None, gt=0, le=500, strict=True)

    @model_validator(mode="after")
    def locality(self) -> Self:
        if (self.mode != "measured") != (self.radius_km is not None):
            raise ValueError("Supply radius_km only and always for nearby or both")
        return self


class Config(Settings):
    schema_version: Literal[1] = 1
    _check_schema = field_validator("schema_version", mode="before")(_schema_version)
    weather: Weather = Weather()
    geography: Geography = Geography()
    physics: Physics = Physics()
    execution: Execution = Execution()
    observations: ObservationOptions | None = Field(
        None, exclude_if=lambda v: v is None
    )
    output: Output = Output()
    cache: Path = Path("static")

    @classmethod
    def load(cls, path: Path | str, **overrides: Any) -> Self:
        """Resolve paths per declaring file, and defaults and overrides at the root."""
        file = Path(path).resolve()
        config = cls.model_validate(_merge(_load(file, ()), overrides))

        def absolute(v):
            if isinstance(v, dict):
                return {k: absolute(x) for k, x in v.items()}
            if isinstance(v, Path):
                return (file.parent / v).resolve()
            return v

        return cls.model_validate(absolute(config.model_dump()))

    @model_validator(mode="after")
    def consistent(self) -> Self:
        e, o = self.execution, self.output
        if e.ensemble != "single":
            if e.scenarios != ("representative",) or self.physics != Physics(
                mode=self.physics.mode
            ):
                raise ValueError(
                    "Balanced uses untreated representative traffic and fixed physics. "
                    "Set execution.ensemble='single' for other scenarios or parameters."
                )
            if e.epoch is not None:
                t = utc(e.epoch)
                if t.minute or t.second or t.microsecond:
                    raise ValueError("Expected an integral UTC epoch hour")
        elif e.adaptive_snow:
            raise ValueError("Only Balanced accepts adaptive_snow")
        elif e.epoch is not None:
            raise ValueError("Only Balanced accepts an epoch")
        if not e.scenarios or len(set(e.scenarios)) != len(e.scenarios):
            raise ValueError("Supply distinct scenarios")
        if (
            e.control
            and e.ensemble == "single"
            and (o.products != "members" or o.reductions)
        ):
            raise ValueError("Control-only runs are deterministic")
        if (e.initialization == "analysis") != (e.analysis is not None) or (
            e.analysis is not None and e.ensemble == "single"
        ):
            raise ValueError(
                "Only Balanced analysis mode accepts and requires execution.analysis"
            )
        if self.observations is not None and (
            e.initialization != "analysis" or e.ensemble != "balanced-v2"
        ):
            raise ValueError("Observations require balanced-v2 analysis initialization")
        if (e.initialization == "restart") != (e.restart is not None):
            raise ValueError("Only restart mode requires a restart path")
        if (e.initialization == "spinup") != bool(e.history):
            raise ValueError("Only spinup mode requires history")
        if len(
            {
                k
                for r in o.reductions
                for k in (r.name, r.name + "_count", r.name + "_coverage")
            }
        ) != 3 * len(o.reductions):
            raise ValueError("Duplicate reduction")
        if len({r.variable for r in o.by_variable}) != len(o.by_variable):
            raise ValueError("Duplicate statistic target")
        if any(
            not 0 <= v <= 1
            for options in (o, *o.by_variable)
            for v in options.quantiles
        ):
            raise ValueError("Quantiles outside [0,1]")
        if any(
            v is not None and (not v or len(set(v)) != len(v))
            for v in (o.members, o.variables)
        ):
            raise ValueError("Empty or duplicate export selection")
        if 300 % self.physics.step_seconds:
            raise ValueError("Integration step must divide 300 seconds")
        if any(
            t.time.microsecond
            or (60 * t.time.minute + t.time.second) % self.physics.step_seconds
            for t in self.physics.actions
        ):
            raise ValueError("Action time must align to a solver step")
        return self

    def plan(self, model: str, init_time: datetime) -> Request:
        name = {"icon-ch1-eps": "ch1", "icon-ch2-eps": "ch2"}.get(model, model)
        if name not in MODELS:
            raise ValueError("Expected icon-ch1-eps or icon-ch2-eps")
        req = Request(
            name,
            utc(init_time),
            self.execution.hours or MODELS[name][2],
            self.execution.control,
            self.physics.mode == "advanced",
        )
        if name == "ch2" and self.execution.ch2_sampling == "rotating-4-v1":
            e, o = self.execution, self.output
            if (
                e.control
                or e.ensemble != "balanced-v2"
                or e.initialization not in ("analysis", "cold")
                or self.observations is not None
                or o.checkpoint
                or o.products != "summaries"
                or o.members
            ):
                raise ValueError(
                    "CH2 rotating-4-v1 requires all weather members, Balanced v2, "
                    "unassisted analysis or cold initialization, summaries only and checkpoint=false"
                )
        if self.output.members and not set(self.output.members).issubset(req.members):
            raise ValueError("Requested export member not in execution")
        previous = None
        for t in (*self.execution.history, req.cycle):
            cycle = utc(t)
            if previous is not None:
                hours = (cycle - previous).total_seconds() / 3600
                if not hours.is_integer() or not 1 <= hours <= MODELS[name][2]:
                    raise ValueError("History out of order or discontinuous")
            previous = cycle
        return req
