"""Member diagnostics and raw, equal-weight marginal and joint distributions."""

import operator
from typing import Protocol

import numpy as np
import xarray as xr

from .config import Output, Reduction, Statistics
from .metadata import (
    CODE_LABELS,
    COVERAGE,
    LAYER_FIELDS,
    MET_DIAGNOSTICS,
    STANDARD_NAMES,
    time_support,
)
from .physics import DIAGNOSTICS, DIMS, EXTRA_DIAGNOSTICS, OUTPUT, THERMAL_FLUX

STATES = (
    "unknown",
    "dry",
    "damp",
    "wet",
    "standing_water",
    "snow",
    "slush",
    "frost",
    "ice",
    "mixed_snow_ice",
)
FLAGS = ("damp", "wet", "standing_water", "has_frost", "has_ice", "has_snow", "slush")
PROCESSES = ("refreezing", "deposition", "freezing_rain_contact", "snow_accumulation")
CODES = ("state", "phase", "snowfall_limit_flag", "sun", "process", "conditions")
INTERVAL = {
    "precipitation",
    "rain",
    "solid",
    "unresolved",
    "precipitation_residual",
    "precipitation_intensity",
    "phase",
    "direct_adjustment",
    "direct",
    "diffuse",
    "reflected",
    "longwave",
    "gust",
    "process",
    *DIAGNOSTICS,
    *EXTRA_DIAGNOSTICS,
}
OPS = {
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
    "eq": operator.eq,
}


WEATHER_FIELDS = frozenset(
    (
        "air_temperature",
        "ground_temperature",
        "dew_point",
        "wet_bulb",
        "relative_humidity",
        "pressure",
        "specific_humidity",
        "wind_u",
        "wind_v",
        "wind_speed",
        "wind_direction",
        "gust",
        "crosswind",
        "cloud_cover",
        "visibility",
        "snowfall_limit",
        "snowfall_limit_flag",
        "precipitation",
        "rain",
        "solid",
        "unresolved",
        "precipitation_residual",
        "phase",
        "direct_adjustment",
        "direct",
        "diffuse",
        "reflected",
        "longwave",
        "sun",
        "precipitation_intensity",
        *MET_DIAGNOSTICS,
    )
)
ROAD_FIELDS = frozenset(
    (
        *OUTPUT,
        "state",
        "conditions",
        "retained_water",
        "free_water",
        "snow_depth",
        "salt_fraction",
    )
)


def validate_output(options: Output) -> None:
    """Check product requests before geography, weather or simulation is accessed."""
    selected = set(options.export_variables or ())
    overrides = {item.variable for item in options.by_variable}
    predicate_fields = {p.variable for rule in options.reductions for p in rule.all_of}
    unknown = (selected | overrides | predicate_fields) - WEATHER_FIELDS - ROAD_FIELDS
    if unknown:
        raise ValueError(f"Unknown variables {sorted(unknown)}")
    if not options.diagnostics and (selected | overrides).intersection(
        DIAGNOSTICS + EXTRA_DIAGNOSTICS + MET_DIAGNOSTICS
    ):
        raise ValueError("Enable output.diagnostics for requested diagnostic fields")
    if selected and not overrides.issubset(selected):
        raise ValueError("A statistics override targets an excluded variable")
    if overrides.intersection((*CODES, "wind_direction")):
        raise ValueError(
            "Request categorical probabilities or wind components instead of scalar statistics"
        )
    if predicate_fields.intersection(CODES):
        raise ValueError("Threshold predicates require continuous variables")
    if any(
        rule.name in {"sample", "time", "physical", "member", "class_id"}
        for rule in options.reductions
    ):
        raise ValueError("Event name conflicts with an array dimension")


def road_fields(options: Output) -> frozenset[str]:
    """Include hidden inputs to joint events even when only codes are exported."""
    names = options.export_variables
    if names is None:
        fields = (
            ROAD_FIELDS
            if options.diagnostics
            else ROAD_FIELDS.difference(DIAGNOSTICS, EXTRA_DIAGNOSTICS)
        )
    else:
        fields = ROAD_FIELDS.intersection(names)
    predicates = (p.variable for event in options.reductions for p in event.all_of)
    return fields | ROAD_FIELDS.intersection(predicates)


def classify(
    road: xr.Dataset,
    supported: np.ndarray,
    fields: frozenset[str] = ROAD_FIELDS,
    *,
    _owned_native: bool = False,
) -> xr.Dataset:
    """Apply display precedence and mask selected fields before reduction.

    Only the executor can surrender a fresh ColumnModel result. The native
    integrator checks every emitted value before writing its private buffer.
    Public callers and plugins retain ownership and may have missing data.
    """
    # Keep the coordinates even when only weather variables were requested.
    x = road.drop_vars([k for k in road.data_vars if k not in fields])
    if not fields:
        return x
    film = road.water.values
    valid = supported[:, None, None]
    if not _owned_native:
        valid = valid & np.isfinite(
            film
            + road.surface_temperature.values
            + road.ice.values
            + road.snow.values
            + road.frost.values
        )
    if fields.intersection(("state", "conditions")):
        frost = road.frost.values >= 0.01
        ice = road.ice.values >= 0.01
        snow = road.snow.values >= 0.1
        damp = film >= 0.01
        wet = film >= 0.1
        standing = film >= 1.0
        slush = snow & wet
        if "state" in fields:
            state = np.select(
                [~valid, snow & ice, ice, frost, slush, snow, standing, wet, damp],
                np.array([0, 9, 8, 7, 6, 5, 4, 3, 2], dtype="u1"),
                default=np.uint8(1),
            )
            x["state"] = (DIMS, state)
        if "conditions" in fields:
            bits = np.zeros(film.shape, dtype="u1")
            for j, flag in enumerate((damp, wet, standing, frost, ice, snow, slush)):
                bits |= flag.astype("u1") << j
            x["conditions"] = (DIMS, np.where(valid, bits, 0))
    if fields.intersection(("retained_water", "free_water")):
        cap = road.retention_capacity.values.reshape(len(film), -1, 1)
        if "retained_water" in fields:
            x["retained_water"] = (DIMS, np.minimum(film, cap))
        if "free_water" in fields:
            x["free_water"] = (DIMS, np.maximum(0, film - cap))
    if "snow_depth" in fields:
        x["snow_depth"] = 100 * road.snow / road.snow_density
    if "salt_fraction" in fields:
        x["salt_fraction"] = (
            100 * road.salt / (road.water + road.salt).where(road.water > 1e-8)
        )
    if "freezing_temperature" in fields:
        x["freezing_temperature"] = road.freezing_temperature.where(road.water > 1e-8)
    for name in ("salt", "salt_added", "salt_removed"):
        if name in fields:
            x[name] = road[name] * 1000
    if not valid.all():
        for name, field in x.data_vars.items():
            if name not in ("state", "conditions"):
                fill = 0 if name in CODES else np.nan
                if _owned_native:
                    field.values[~supported] = fill
                else:
                    field.data = np.where(valid, field.values, fill)
    return x


def weather_products(
    forcing: xr.Dataset, times: xr.DataArray, minutes: int, supported: np.ndarray
) -> xr.Dataset:
    """Interpolate endpoints. Convert hourly extensive quantities to output amounts."""
    out = xr.Dataset(
        coords={"sample": forcing["sample"], "member": forcing.member, "time": times}
    )
    ratio = 60 // minutes
    hi = np.repeat(np.arange(1, forcing.sizes["hour"]), ratio)
    fraction = (np.arange(len(hi)) % ratio + 1) / ratio
    for name, arr in forcing.data_vars.items():
        if arr.dims != ("sample", "member", "hour"):
            continue
        # Derive wind diagnostics once from the output components below.
        if name in ("wind_speed", "wind_direction", "crosswind"):
            continue
        v = arr.values
        if ratio == 1 and name != "direct":
            # Every hourly endpoint already exists. Avoid advanced indexing
            # and allocating two interpolants for each meteorological field.
            y = v[..., 1:]
        elif name in (
            "precipitation",
            "rain",
            "solid",
            "unresolved",
            "precipitation_residual",
        ):
            y = v[..., hi] / ratio
        elif name == "direct":
            y = v[..., hi] * forcing.beam_factor.values.reshape(
                len(supported), 1, len(hi), -1
            ).mean(axis=-1)
        elif name in INTERVAL:
            y = v[..., hi]
        elif name in ("snowfall_limit", "snowfall_limit_flag"):
            y = v[..., np.where(fraction < 0.5, hi - 1, hi)]
        else:
            y = v[..., hi - 1] * (1 - fraction) + v[..., hi] * fraction
        out[name] = (DIMS, y)
    out["precipitation_intensity"] = out.precipitation * ratio
    out["wind_speed"] = np.hypot(out.wind_u, out.wind_v)
    out["crosswind"] = abs(
        out.wind_u * np.cos(forcing.bearing_rad)
        - out.wind_v * np.sin(forcing.bearing_rad)
    )
    out["wind_direction"] = (
        np.degrees(np.arctan2(-out.wind_u, -out.wind_v)) % 360
    ).where(out.wind_speed >= 0.1)
    flags = forcing.sun.values[:, minutes // 5 - 1 :: minutes // 5]
    out["sun"] = (DIMS, np.broadcast_to(flags[:, None, :], out.wind_speed.shape))
    if not supported.all():
        for name, field in out.data_vars.items():
            field.data = np.where(
                supported[:, None, None], field.values, 255 if name in CODES else np.nan
            )
    return out


def units(name: str) -> str:
    if name == "temperature_correction":
        return "K"
    if name == "local_lapse_rate":
        return "K m-1"
    if name in ("wet_bulb", "dew_point") or "temperature" in name:
        return "degC"
    if name in ("salt", "salt_added", "salt_removed"):
        return "g m-2"
    if name in ("salt_fraction", "relative_humidity", "cloud_cover"):
        return "%"
    if name in ("wind_speed", "wind_u", "wind_v", "gust", "crosswind"):
        return "m s-1"
    if name in ("visibility", "snowfall_limit"):
        return "m"
    if name in (
        "direct_adjustment",
        "direct",
        "diffuse",
        "reflected",
        "longwave",
        *DIAGNOSTICS[:7],
        *THERMAL_FLUX,
    ):
        return "W m-2"
    return {
        "precipitation_intensity": "mm h-1",
        "snow_depth": "cm",
        "snow_density": "kg m-3",
        "snow_age": "s",
        "wind_direction": "degree",
        "pressure": "Pa",
        "specific_humidity": "kg kg-1",
        "energy_error": "J m-2",
        "salt_error": "kg m-2",
        "water_error": "kg m-2",
    }.get(name, "1" if name in CODES else "mm")


class MemberPolicy(Protocol):
    """All reductions operate on native member axis 1 before export selection."""

    def description(self) -> dict[str, object]: ...
    def fraction(self, event: np.ndarray, valid: np.ndarray) -> np.ndarray: ...
    def statistics(
        self, values: np.ndarray, valid: np.ndarray, spec: Output | Statistics
    ) -> dict[str, np.ndarray]: ...


class EqualMembers:
    """The sole policy used in published forecasts. No fitted parameters."""

    def description(self) -> dict[str, object]:
        return dict(
            probability="raw equal-weight fractions including control",
            std_ddof=0,
            quantile_method="linear",
        )

    def fraction(self, event: np.ndarray, valid: np.ndarray) -> np.ndarray:
        n = valid.sum(axis=1)
        return np.divide(
            (event & valid).sum(axis=1), n, out=np.full(n.shape, np.nan), where=n > 0
        )

    def statistics(
        self, values: np.ndarray, valid: np.ndarray, spec: Output | Statistics
    ) -> dict[str, np.ndarray]:
        x = np.where(valid, values, np.nan)
        # A reduction over an all-missing row would emit a warning. Do
        # not change process-wide warning filters from a section worker.
        empty = ~valid.any(axis=1)
        np.copyto(x[:, 0], 0.0, where=empty)
        result: dict[str, np.ndarray] = {
            stat: getattr(np, "nan" + stat)(x, axis=1) for stat in spec.statistics
        }
        if spec.quantiles:
            q = np.nanquantile(x, spec.quantiles, axis=1, method="linear")
            result.update(
                {
                    f"q{str(level).replace('.', '_')}": v
                    for level, v in zip(spec.quantiles, q, strict=True)
                }
            )
        for reduced in result.values():
            reduced[empty] = np.nan
        return result


RAW_MEMBERS = EqualMembers()


def check_members(data: xr.Dataset) -> None:
    m = data.coords.get("member")
    if (
        m is None
        or not data.sizes["member"]
        or not np.array_equal(m.values, np.arange(data.sizes["member"]))
    ):
        raise ValueError("Require ordered native member IDs starting with control 0")


def joint(
    data: xr.Dataset, reduction: Reduction, *, policy: MemberPolicy = RAW_MEMBERS
) -> tuple[np.ndarray, np.ndarray]:
    """Predicates align within a member and share a complete-case denominator."""
    check_members(data)
    shape = tuple(data.sizes[k] for k in DIMS)
    valid = np.ones(shape, dtype=bool)
    event = valid.copy()
    for p in reduction.all_of:
        if p.variable not in data or p.variable in CODES:
            raise ValueError(f"Expected continuous predicate variable {p.variable}")
        x = data[p.variable].transpose(*DIMS).values
        valid &= np.isfinite(x)
        event &= OPS[p.operator](x, p.threshold)
    return policy.fraction(event, valid), valid.sum(axis=1).astype("u2")


def summarize(
    data: xr.Dataset,
    options: Output,
    supported: np.ndarray,
    *,
    policy: MemberPolicy = RAW_MEMBERS,
) -> xr.Dataset:
    check_members(data)
    axes = ("sample", "time")
    out = xr.Dataset(coords={"sample": data["sample"], "time": data.time})
    count = data.sizes["member"]
    out.attrs.update(expected_members=count, **policy.description())
    prefs = {item.variable: item for item in options.by_variable}
    for name, arr in data.data_vars.items():
        if not isinstance(name, str):
            continue
        previous = set(out.data_vars)
        x = arr.values
        valid = np.isfinite(x) & supported[:, None, None]
        if name == "state":
            valid &= x != 0
        n = valid.sum(axis=1)
        out[f"{name}_count"] = (axes, n.astype("u2"))
        out[f"{name}_coverage"] = (
            axes,
            np.where(n == count, 2, np.where(n > 0, 1, 0)).astype("u1"),
        )
        if name == "state":
            probs = np.stack(
                [policy.fraction(x == i, valid) for i in range(1, len(STATES))], axis=-1
            )
            out["state_probability"] = ((*axes, "class_id"), probs)
            out["class_id"] = np.arange(1, len(STATES), dtype="u1")
            out["most_likely_state"] = (
                axes,
                np.where(
                    n > 0, len(STATES) - 1 - np.argmax(probs[..., ::-1], axis=-1), 0
                ).astype("u1"),
            )
            out["most_likely_probability"] = (axes, np.max(probs, axis=-1))
        elif name in ("process", "conditions"):
            for bit, label in enumerate(PROCESSES if name == "process" else FLAGS):
                out[f"probability_{label}"] = (
                    axes,
                    policy.fraction((x & (1 << bit)) != 0, valid),
                )
        elif name in ("phase", "snowfall_limit_flag", "sun"):
            for value in range({"phase": 5, "snowfall_limit_flag": 4, "sun": 3}[name]):
                out[f"probability_{name}_{value}"] = (
                    axes,
                    policy.fraction(x == value, valid),
                )
        elif name != "wind_direction":
            spec = prefs.get(name, options)
            for suffix, values in policy.statistics(x, valid, spec).items():
                key = f"{name}_{suffix}"
                out[key] = (axes, values)
                out[key].attrs["units"] = units(name)
                if suffix.startswith("q"):
                    out[key].attrs["quantile"] = float(suffix[1:].replace("_", "."))
        for key in set(out.data_vars) - previous:
            attrs = out[key].attrs
            attrs.update(
                source_variable=name, **time_support(name, options.interval_minutes)
            )
            attrs.setdefault("units", "1")
            if key == name + "_coverage":
                attrs.update(COVERAGE)
            elif key != name + "_count":
                attrs.update(
                    denominator=name + "_count",
                    coverage=name + "_coverage",
                    expected_members=count,
                )
    return out


def event_products(
    data: xr.Dataset, options: Output, *, policy: MemberPolicy = RAW_MEMBERS
) -> xr.Dataset:
    """Evaluate each predicate on full precision values before member export."""
    axes = ("sample", "time")
    events = xr.Dataset(coords={"sample": data["sample"], "time": data.time})
    n = data.sizes["member"]
    events.attrs.update(expected_members=n, **policy.description())
    for rule in options.reductions:
        prob, count = joint(data, rule, policy=policy)
        events[rule.name] = (axes, prob)
        events[rule.name].attrs.update(
            units="1",
            expected_members=n,
            denominator=rule.name + "_count",
            coverage=rule.name + "_coverage",
            predicate=[
                dict(
                    v.model_dump(),
                    units=units(v.variable),
                    **time_support(v.variable, options.interval_minutes),
                )
                for v in rule.all_of
            ],
        )
        events[rule.name + "_count"] = (axes, count, {"units": "1"})
        events[rule.name + "_coverage"] = (
            axes,
            np.where(count == n, 2, np.where(count > 0, 1, 0)).astype("u1"),
            COVERAGE,
        )
    return events


def member_metadata(name: str, minutes: int) -> dict:
    attrs = dict(units=units(name), **time_support(name, minutes))
    if name.startswith("native_"):
        attrs.update(
            origin="ICON native cell",
            subhourly="interpolated between forecast hours, first prediction held in hour one",
        )
    if name in STANDARD_NAMES:
        attrs.update(standard_name=STANDARD_NAMES[name])
    if name in LAYER_FIELDS:
        attrs.update(
            layer=LAYER_FIELDS.index(name) + 1, depth_array="quality/layer_depth"
        )
    if name in CODE_LABELS:
        labels = CODE_LABELS[name]
        attrs.update(
            flag_values=list(range(len(labels.split()))),
            flag_meanings=labels,
            unavailable_code=255,
        )
    elif name == "state":
        attrs.update(
            flag_values=list(range(len(STATES))), flag_meanings=" ".join(STATES)
        )
    elif name in ("process", "conditions"):
        meanings = PROCESSES if name == "process" else FLAGS
        attrs.update(
            flag_masks=[1 << i for i in range(len(meanings))],
            flag_meanings=" ".join(meanings),
            valid_if="quality/supported",
        )
    return attrs


def select(
    data: xr.Dataset,
    options: Output,
    supported: np.ndarray,
    *,
    policy: MemberPolicy = RAW_MEMBERS,
) -> dict[str, xr.Dataset]:
    check_members(data)
    names = [
        k
        for k in data.data_vars
        if isinstance(k, str)
        and (
            k not in DIAGNOSTICS + EXTRA_DIAGNOSTICS + MET_DIAGNOSTICS
            or options.diagnostics
        )
        and (options.export_variables is None or k in options.export_variables)
    ]
    if not names:
        return {}
    subset = data[names]
    for k in names:
        subset[k].attrs.update(member_metadata(k, options.interval_minutes))
    result = {}
    if options.products != "summaries":
        result["members"] = (
            subset.sel(member=list(options.members)) if options.members else subset
        )
    if options.products != "members":
        result["summaries"] = summarize(subset, options, supported, policy=policy)
    return result


def product_bytes(
    options: Output, samples: int, steps: int, members: int, draws: int, scenarios: int
) -> int:
    """Estimate logical time-varying payload before compression, excluding coordinates."""
    names = set(options.export_variables or (ROAD_FIELDS | WEATHER_FIELDS))
    if not options.diagnostics:
        names.difference_update(DIAGNOSTICS, EXTRA_DIAGNOSTICS, MET_DIAGNOSTICS)
    weather = len(options.members) if options.members else members
    # One float32 probability, uint16 count and byte coverage per joint event.
    total = 7 * len(options.reductions) * scenarios
    prefs = {item.variable: item for item in options.by_variable}
    code_bytes = {
        "state": 4 * len(STATES) + 1,
        "process": 4 * len(PROCESSES),
        "conditions": 4 * len(FLAGS),
        "phase": 20,
        "sun": 12,
        "snowfall_limit_flag": 16,
        "wind_direction": 0,
    }
    for name in names:
        road = name in ROAD_FIELDS
        per = 0
        if options.products != "summaries":
            per += weather * (draws if road else 1) * (1 if name in CODES else 4)
        if options.products != "members":
            spec = prefs.get(name, options)
            per += 3 + code_bytes.get(
                name, 4 * (len(spec.statistics) + len(spec.quantiles))
            )
        total += per * (scenarios if road else 1)
    return total * samples * steps


def planned_products(
    output: Output, scenarios: tuple[str, ...], members: range
) -> dict:
    """Resolve product inputs and map compatibility without touching weather or disk."""
    names = set(output.export_variables or (ROAD_FIELDS | WEATHER_FIELDS))
    if not output.diagnostics:
        names.difference_update(DIAGNOSTICS, EXTRA_DIAGNOSTICS, MET_DIAGNOSTICS)
    kinds = (
        ("members", "summaries") if output.products == "both" else (output.products,)
    )
    groups = ["quality"]
    for group in scenarios:
        if names & ROAD_FIELDS:
            groups.extend(f"{group}/{k}" for k in kinds)
        if output.reductions:
            groups.append(f"{group}/events")
    if names & WEATHER_FIELDS:
        groups.extend(f"weather/{k}" for k in kinds)
    fields = {"surface_temperature", "state"} <= names
    stats = next(
        (
            v.statistics
            for v in output.by_variable
            if v.variable == "surface_temperature"
        ),
        output.statistics,
    )
    quantiles = next(
        (
            v.quantiles
            for v in output.by_variable
            if v.variable == "surface_temperature"
        ),
        output.quantiles,
    )
    summary = "summaries" in kinds and bool(
        {"mean", "median"}.intersection(stats) or 0.5 in quantiles
    )
    complete = "members" in kinds and set(output.members or members) == set(members)
    return dict(
        groups=groups,
        variables=sorted(names),
        products=output.products,
        profile=output.profile,
        statistics=list(output.statistics),
        quantiles=list(output.quantiles),
        by_variable=[s.model_dump(mode="json") for s in output.by_variable],
        events=[s.model_dump(mode="json") for s in output.reductions],
        exported_members=list(output.members or members) if "members" in kinds else [],
        checkpoint=output.checkpoint,
        interval_minutes=output.interval_minutes,
        viewer_compatible=fields and (summary or complete),
    )
