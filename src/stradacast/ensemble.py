"""Balanced v1 and v2. Explicit physical draws crossed with weather members."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import product
from math import prod
from typing import ClassVar

import geopandas as gp
import numpy as np
import xarray as xr

from . import _core
from .config import Material, Physics, Scenario, utc
from .downscaling import _solar, downscale, sunshine
from .exposure import AZIMUTHS
from .grib import GRID, INSTANT, INTERVAL
from .physics import STATE, ColumnModel, _ColumnBatch
from .products import classify
from .sampling import ROTATION, WEATHER_IDS

HOUR = timedelta(hours=1)
_PREFETCH_VALUES = 32768
RAYS = [f"horizon_{d:03}" for d in AZIMUTHS]
DESIGN = {
    "".join("H" if x > 0 else "L" for x in signs) + str(stir): (*signs, stir)
    for signs in product((-1, 1), repeat=4)
    if prod(signs) == 1
    for stir in (0, 3)
}
VERSION = "column-3/balanced-1"
ADAPTIVE_SUFFIX = "/adaptive-snow-2"
ADAPTIVE_VERSION = VERSION + ADAPTIVE_SUFFIX
V2 = "column-3/balanced-2"


def _column(traffic, pavement):
    # Upper two layers change effusivity while preserving diffusivity.
    k = 2.0 + 0.5 * pavement
    c = 1.2e6 + 0.5 * (2e6 + 4e5 * pavement)
    target = (np.sqrt(3e6) + np.sqrt(6e6)) / 2 + pavement * 600.0
    scale = target / np.sqrt(k * c)
    asphalt = Material(
        conductivity=(k * scale, k * scale, 2.0, 1.6),
        heat_capacity=(c * scale, c * scale, 2.2e6, 2e6),
    )
    return ColumnModel(
        Physics(engine="column-3", cold_profile="damped", asphalt=asphalt),
        traffic_scale=1 + 0.75 * traffic,
    )


def _signal(stir, rows, offset, count, first):
    """Six-hour telegraph process. Absolute row and UTC hour fix every sign.

    Each 1440-hour window has a separate stream. The final sign carries
    forward. Iterate windows so memory does not grow with the epoch age.
    """
    width = 1440
    flip = (1 - np.exp(-1 / 6)) / 2
    out = np.empty((rows, 1, count), dtype=np.int8)
    last = np.ones((rows, 1), dtype=np.int8)
    end = offset + count + 1
    for block in range((end - 1) // width + 1):
        stream = np.random.PCG64([20261220, stir, block])
        stream.advance(first * width)
        rng = np.random.Generator(stream)
        u = rng.random((rows, width))
        if block == 0:
            u[:, 0] = 1
        z = np.cumprod(np.where(u < flip, -1, 1), axis=1, dtype=np.int8) * last
        last = z[:, -1:]
        origin = block * width
        left = max(origin, offset + 1)
        right = min(origin + width, end)
        if left < right:
            out[:, 0, left - offset - 1 : right - offset - 1] = z[
                :, left - origin : right - origin
            ]
    return out


def _skyline(points, sign):
    """Both limits of the existing half-filled azimuthal gaps."""
    if sign not in (-1, 1):
        raise ValueError("Invalid shelter sign")
    p = points.copy()
    h = p[RAYS].to_numpy(float)
    if not np.isfinite(h).all() or (h < 0).any() or (h > 90).any():
        raise ValueError("Invalid skyline")
    if sign > 0:
        h = np.maximum.reduce([h, np.roll(h, 1, 1), np.roll(h, -1, 1)])
    p[RAYS] = h
    p["sky_view"] = np.mean(np.cos(np.radians(h)) ** 2, axis=1)
    return p


def _clear_limit(points, start, hours):
    g, _, _, _, sine = _solar(points, start, hours)
    limit = 0.8 * 1361 * (1 + 0.033 * np.cos(g)) * np.maximum(sine, 0)
    # Quantize well below GRIB precision so a restart cannot change the last bit.
    return limit.reshape(len(points), 1, hours, 12).mean(-1).round(6)


def _balance(d, b, c, limit, sign):
    g = d + b
    sun = np.clip((g - 5) / 95, 0, 1) * np.clip(limit / 100, 0, 1)
    weight = sun * (0.22 + 0.32 * 4 * c * (1 - c))
    amplitude = np.minimum(weight * g, 0.85 * np.maximum(limit - g, 0))
    w = np.divide(amplitude, g, out=np.zeros_like(amplitude), where=g > 0)
    beam = np.minimum(1.6 * w * d, amplitude + 0.65 * b)
    dc = sign * w * np.minimum(c, 1 - c)
    direct = d - sign * beam
    diffuse = b + sign * (beam - amplitude)
    if (direct < 0).any() or (diffuse < 0).any() or not np.isfinite(w + dc).all():
        raise ValueError("Invalid centred radiation")
    return direct, diffuse, c + dc, 55 * dc


def _hourly_sun(f, points, start, count):
    """Anchor geometry to each UTC hour, including across leap years."""
    for i in range(count):
        flag, factor = sunshine(points, start + i * HOUR, 1)
        f.sun.values[:, i * 12 : (i + 1) * 12] = flag
        f.beam_factor.values[:, i * 12 : (i + 1) * 12] = factor


class _DrawWeather:
    """Block-local terms shared by draws, before applying the local skyline."""

    def __init__(
        self, native: xr.Dataset, cells: np.ndarray, limit: np.ndarray
    ) -> None:
        ix = native.indexes["cell"].get_indexer(cells)
        if (ix < 0).any():
            raise ValueError("Missing native cell")
        self.limit = limit
        self.diffuse = native.ASWDIFD_S.values[ix, :, 1:]
        self.lw = native.ATHD_S.values[ix]
        weight = np.clip(1 - native.ASOD_S.values[ix] / 50, 0, 1)
        self.amplitude = 0.05 + 0.04 * weight
        self.unit = native.CLCT.attrs.get("units")
        if self.unit not in ("%", "1"):
            raise ValueError("Specify CLCT units as % or 1")
        self.radiation = {}
        self.wind = {}
        self.longwave = {}

    def apply(
        self,
        points: gp.GeoDataFrame,
        draw: tuple[int, ...],
        base: xr.Dataset,
        signal: np.ndarray,
    ) -> xr.Dataset:
        traffic, _, exchange, initial, stir = draw
        # Direct beam, native cloud and unshaded diffuse flux do not depend
        # on the horizon. The signal for each stir is fixed within the block.
        key = (traffic * exchange, stir)
        if key not in self.radiation:
            cloud = base.cloud_cover.values[:, :, 1:]
            if self.unit == "%":
                cloud = cloud / 100.0
            if np.any((cloud < 0) | (cloud > 1)):
                raise ValueError("Cloud cover outside physical bounds")
            self.radiation[key] = _balance(
                base.direct.values[:, :, 1:],
                self.diffuse,
                cloud,
                self.limit,
                traffic * exchange * signal,
            )
        d, b, c, delta = self.radiation[key]
        if (stir, exchange) not in self.wind:
            speed = base.wind_speed.values
            if stir:
                speed = np.hypot(speed, stir)
            self.wind[stir, exchange] = speed * (1 + 0.4 * exchange)
        if initial not in self.longwave:
            changed = self.lw * (1 + initial * self.amplitude)
            self.longwave[initial] = changed - self.lw
        sky = points.sky_view.to_numpy()[:, None, None]
        # xarray shallow copies own their Variable objects but share the data.
        # Detach only arrays updated in-place, keeping their original dtype.
        f = base.copy(deep=False)
        f.wind_speed.data = self.wind[stir, exchange]
        for name in ("longwave", "direct", "diffuse", "reflected", "cloud_cover"):
            f[name].data = base[name].values.copy()
        f.longwave.values[:] += sky * self.longwave[initial]
        f.direct.values[:, :, 1:] = d
        f.diffuse.values[:, :, 1:] = b * sky
        f.reflected.values[:, :, 1:] = 0.2 * (1 - sky) * (d + b)
        f.cloud_cover.values[:, :, 1:] = c * 100.0 if self.unit == "%" else c
        f.longwave.values[:, :, 1:] += sky * delta
        return f


def _hour(value):
    t = utc(value)
    if t.minute or t.second or t.microsecond:
        raise ValueError("Expected integral UTC hour")
    return t


def _ordered(native: xr.Dataset) -> xr.Dataset:
    """Normalize named axes before any positional numpy indexing."""
    dims = ("cell", "member", "hour")
    for axis in dims:
        index = native.indexes.get(axis)
        if index is None or not len(index) or not index.is_unique or index.hasnans:
            raise ValueError(f"Missing or duplicate {axis} labels")
    result = native.transpose(*dims, "level", "interface", ..., missing_dims="ignore")
    expected: dict[str, tuple[str, ...]] = {name: ("cell",) for name in GRID}
    dynamic = (
        *INSTANT,
        *INTERVAL,
        "direct_adjustment",
        "unresolved",
        "precipitation_residual",
    )
    expected.update({name: dims for name in dynamic})
    if any(k in native for k in ("HHL", "T", "QV", "P")):
        expected["HHL"] = ("cell", "interface")
        expected.update({name: (*dims, "level") for name in ("T", "QV", "P")})
        n = native.sizes.get("level", 0)
        if n < 5 or native.sizes.get("interface") != n + 1:
            raise ValueError("Invalid vertical profile dimensions")
    for name, axes in expected.items():
        if name not in result or result[name].dims != axes:
            raise ValueError(
                f"Invalid or missing {name} field, expected dimensions {axes}"
            )
    return result


def _identity(points, settings):
    columns = [
        "sky_view",
        "sample_id",
        "structure",
        "category",
        "lon",
        "lat",
        "elevation",
        *RAYS,
    ]
    return sha256(
        json.dumps(
            [settings, points[columns].to_dict("list")],
            allow_nan=False,
        ).encode()
    ).hexdigest()


def _digest(state):
    h = sha256(
        json.dumps(
            [
                state.attrs["identity"],
                state.attrs["valid"],
                state.physical.values.tolist(),
                state["sample"].values.tolist(),
            ]
        ).encode()
    )
    h.update(np.ascontiguousarray(state.values, dtype="<f8").tobytes())
    return h.hexdigest()


def _prefetch(batches):
    """Consume a single iterator in order, including errors from preparation."""
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(next, batches, None)
        while (batch := pending.result()) is not None:
            pending = executor.submit(next, batches, None)
            yield batch


@dataclass(frozen=True)
class _Driver:
    design: str = field(init=False)
    adaptive_snow: bool = field(default=False, init=False)
    scenario: Scenario = field(default="representative", init=False)
    threads: int = field(default=1, kw_only=True)
    draws: tuple[str, ...] = field(default=("base",), init=False)

    def _settings(self):
        raise NotImplementedError

    def _inputs(self, native, points, cells, start, history):
        raise NotImplementedError

    def _trajectories(
        self,
        native,
        points,
        cells,
        start,
        history,
        minutes,
        initial,
        keep=None,
        *,
        rotate=False,
    ):
        # Release one worker from a large pool to prepare the next draw while
        # the GIL is released by the solver. At most two packed draws are live.
        overlap = (
            keep is not None
            and self.threads >= 8
            and len(points) * native.sizes["member"] * native.sizes["hour"]
            >= _PREFETCH_VALUES
        )
        threads = self.threads - int(overlap)
        workers = _core.Workers(threads)
        inputs = self._inputs(native, points, cells, start, history)
        batches = (
            _ColumnBatch(
                model,
                weather.isel(member=list(ROTATION[i])) if rotate else weather,
                local,
                minutes,
                threads,
            )
            for i, (model, local, weather) in enumerate(inputs)
        )
        ready = _prefetch(batches) if overlap else batches
        for i, (label, batch) in enumerate(zip(self.draws, ready, strict=True)):
            state = None if initial is None else initial[:, i]
            if rotate and state is not None:
                # Each sparse path inherits the corresponding deterministic
                # analysis draw. No full Cartesian forecast state is allocated.
                state = np.broadcast_to(
                    state[:, None, :], (len(points), len(ROTATION[i]), len(STATE))
                )
            ds, end = batch.run(
                self.scenario,
                state,
                keep=keep,
                workers=workers,
                adaptive_snow=self.adaptive_snow and not history,
            )
            yield label, ds, end

    def _validate_state(self, state, points, start):
        if (
            state.dims != ("sample", "physical", "field")
            or tuple(state.field.values) != STATE
            or tuple(state.physical.values) != self.draws
            or not np.array_equal(state["sample"], points.sample_id.astype(str))
            or state.attrs.get("valid") != start.isoformat()
            or state.attrs.get("identity") != _identity(points, self._settings())
            or state.attrs.get("digest") != _digest(state)
            or state.dtype != np.dtype("float64")
            or not np.isfinite(state.values).all()
            or np.any(state.values[..., 4:10] < 0)
            or np.any(state.values[..., 8] != 0)
        ):
            raise ValueError("Incompatible, damaged or mistimed checkpoint")

    def checkpoint(self, history: xr.Dataset, valid: datetime) -> xr.DataArray:
        """Take all eleven float64 stores and temperatures from a deterministic history."""
        if (
            history.attrs.get("kind") != "history"
            or history.attrs.get("design") != self._settings()["design"]
            or tuple(history.physical.values) != self.draws
            or history.sizes["member"] != 1
        ):
            raise ValueError("Require deterministic road history")
        t = _hour(valid)
        selected = history.sel(time=np.datetime64(t.replace(tzinfo=None), "ns")).isel(
            member=0, drop=True
        )
        state = (
            selected[list(STATE)]
            .to_dataarray("field")
            .transpose("sample", "physical", "field")
            .drop_vars("time")
        )
        state.attrs = dict(identity=history.attrs["identity"], valid=t.isoformat())
        state.attrs["digest"] = _digest(state)
        return state

    def history(
        self,
        native: xr.Dataset,
        points: gp.GeoDataFrame,
        cells: np.ndarray,
        state: xr.DataArray | None = None,
    ) -> xr.Dataset:
        """Advance one deterministic normalized weather series, returning all hourly endpoints."""
        return self._run(native, points, cells, state, True, 60)

    def advance(
        self,
        native: xr.Dataset,
        points: gp.GeoDataFrame,
        cells: np.ndarray,
        state: xr.DataArray | None = None,
    ) -> xr.DataArray:
        """Return only the next checkpoint. Adjacent chunks share one weather endpoint."""
        result = self.history(native, points, cells, state)
        end = (
            datetime.fromisoformat(native.attrs["cycle"])
            + (native.sizes["hour"] - 1) * HOUR
        )
        return self.checkpoint(result, end)

    def forecast(
        self,
        native: xr.Dataset,
        points: gp.GeoDataFrame,
        cells: np.ndarray,
        state: xr.DataArray | None = None,
        *,
        minutes: int = 60,
    ) -> xr.Dataset:
        """Fork a history to all weather members. Without state, use the configured dry start."""
        return self._run(native, points, cells, state, False, minutes)

    def _run(self, native, points, cells, state, history, minutes):
        start = _hour(datetime.fromisoformat(native.attrs["cycle"]))
        native = _ordered(native).assign_attrs(cycle=start.isoformat())
        if native.sizes["hour"] < 2 or not np.array_equal(
            native.hour, np.arange(native.sizes["hour"])
        ):
            raise ValueError(
                "Require contiguous hourly forcing from or after the epoch"
            )
        if history and native.sizes["member"] != 1:
            raise ValueError("History requires one deterministic member")
        if (
            len(points) != len(cells)
            or not len(points)
            or not points.sample_id.astype(str).is_unique
            or not points.supported.all()
        ):
            raise ValueError("Require distinct supported samples and one cell per row")
        settings = self._settings()
        if not history:
            settings["design"] = self.design
        identity = _identity(points, settings)
        initial = None
        if state is not None:
            self._validate_state(state, points, start)
            initial = np.broadcast_to(
                state.values[:, :, None, :],
                (len(points), len(self.draws), native.sizes["member"], len(STATE)),
            )
        pieces = []
        for label, ds, _ in self._trajectories(
            native, points, cells, start, history, minutes, initial
        ):
            if not history:
                ds.update(
                    classify(
                        ds,
                        points.supported.to_numpy(),
                        frozenset(("state", "conditions")),
                    )
                )
            pieces.append(ds.expand_dims(physical=[label]))
        result = xr.concat(pieces, "physical", join="exact").transpose(
            "sample", "physical", "member", "time"
        )
        result.attrs.update(
            identity=identity,
            **settings,
            cycle=start.isoformat(),
            kind="history" if history else "forecast",
        )
        if not history and isinstance(self, Balanced):
            result.attrs["model_version"] = self.design
        return result


@dataclass(frozen=True)
class RoadDriver(_Driver):
    """Single physical configuration with a deterministic history and ensemble forks."""

    physics: Physics = Physics()
    scenario: Scenario = field(default="representative", kw_only=True)
    design: str = field(default="single-1", init=False)

    def __post_init__(self):
        if (
            self.scenario not in ("natural", "representative")
            or self.physics.actions
            or self.threads < 1
        ):
            raise ValueError("Select an untreated scenario and positive threads")

    def _settings(self):
        return dict(
            design=self.design,
            scenario=self.scenario,
            physics=self.physics.model_dump_json(),
        )

    def _inputs(self, native, points, cells, start, history):
        f = downscale(native, points, cells)
        if history:
            _hourly_sun(f, points, start, native.sizes["hour"] - 1)
        yield ColumnModel(self.physics), points, f


@dataclass(frozen=True)
class Balanced(_Driver):
    """Untreated representative traffic. Epoch and row order define the draw streams."""

    analysis_version: ClassVar[str] = VERSION
    design: str = field(default=ADAPTIVE_VERSION, init=False)
    adaptive_snow: bool = field(default=True, kw_only=True)
    epoch: datetime
    draws: tuple[str, ...] = field(default=tuple(DESIGN), kw_only=True)
    first_row: int = 0

    def __post_init__(self):
        _hour(self.epoch)
        if type(self.adaptive_snow) is not bool:
            raise ValueError("Expected a boolean adaptive_snow")
        if not self.adaptive_snow:
            object.__setattr__(self, "design", self.analysis_version)
        if (
            not isinstance(self.draws, tuple)
            or not self.draws
            or len(set(self.draws)) != len(self.draws)
            or set(self.draws) - DESIGN.keys()
        ):
            raise ValueError("Select distinct Balanced physical draws")
        if (
            type(self.first_row) is not int
            or type(self.threads) is not int
            or self.first_row < 0
            or self.threads < 1
        ):
            raise ValueError("Invalid row offset or thread count")

    def _settings(self):
        return dict(
            # Deterministic analysis always uses the original five-second limit.
            design=self.analysis_version,
            epoch=_hour(self.epoch).isoformat(),
            first_row=self.first_row,
        )

    def _inputs(self, native, points, cells, start, history):
        epoch = _hour(self.epoch)
        if start < epoch:
            raise ValueError("Forcing precedes the draw epoch")
        count = native.sizes["hour"] - 1
        limit = _clear_limit(points, start, count)
        if history and start.year != (start + (count - 1) * HOUR).year:
            limit = np.concatenate(
                [_clear_limit(points, start + i * HOUR, 1) for i in range(count)],
                axis=-1,
            )
        # Two skyline geometries and two radiation streams serve all 16 draws.
        # Cache only inside this block, never across issues or forecast products.
        terms = _DrawWeather(native, cells, limit)
        bases = {}
        signals = {}
        for label in self.draws:
            draw = DESIGN[label]
            traffic, pavement, _, _, stir = draw
            shelter = traffic * pavement
            if shelter not in bases:
                local = _skyline(points, shelter)
                base = downscale(native, local, cells)
                if history:
                    _hourly_sun(base, local, start, count)
                bases[shelter] = local, base
            if stir not in signals:
                signals[stir] = _signal(
                    stir, len(points), (start - epoch) // HOUR, count, self.first_row
                )
            local, base = bases[shelter]
            weather = terms.apply(local, draw, base, signals[stir])
            yield self._model(draw), local, weather

    @staticmethod
    def _model(draw):
        return _column(*draw[:2])

    def _batch(self, native, points, cells, state, minutes, fields, *, rotate=False):
        """Continue one state per physical × weather path, including across spin-up."""
        start = _hour(datetime.fromisoformat(native.attrs["cycle"]))
        members = native.sizes["member"]
        if rotate and (
            type(self) is not BalancedV2
            or self.draws != tuple(DESIGN)
            or not np.array_equal(native.member.values, np.arange(21))
        ):
            raise ValueError(
                "Rotating draws require the complete ordered Balanced v2 CH2 ensemble"
            )
        count = len(WEATHER_IDS) if rotate else len(self.draws) * members
        state_count = len(self.draws) if rotate else count
        if state is not None and (
            state.shape != (len(points), state_count, len(STATE))
            or np.any(state[..., 8] != 0)
        ):
            raise ValueError("Invalid untreated Balanced state")
        # Retain only selected products and the raw inputs needed for classification.
        # Copy into field-major buffers so the other solver diagnostics can be freed
        # after each draw. Spin-up cycles need only the continuation state.
        keep = set(fields) | {"water"}
        if keep.intersection(("conditions", "state")):
            keep.update(("snow", "ice", "frost"))
        if "snow_depth" in keep:
            keep.update(("snow", "snow_density"))
        if "salt_fraction" in keep:
            keep.add("salt")
        capacities = np.empty((len(points), count))
        buffers = {}
        result = xr.Dataset()
        final = np.empty((len(points), count, len(STATE)))
        initial = state
        if state is not None and not rotate:
            initial = state.reshape(len(points), len(self.draws), members, len(STATE))
        offset = 0
        for i, (_, road, end) in enumerate(
            self._trajectories(
                native,
                points,
                cells,
                start,
                False,
                minutes,
                initial,
                keep,
                rotate=rotate,
            )
        ):
            if rotate and not np.array_equal(road.member.values, ROTATION[i]):
                raise ValueError("Rotating forecast changed weather identity")
            stop = offset + road.sizes["member"]
            block = slice(offset, stop)
            offset = stop
            final[:, block] = end
            if i == 0:
                result = xr.Dataset(
                    coords={
                        "sample": road["sample"],
                        "member": np.arange(count),
                        "time": road.time,
                    },
                    attrs=road.attrs,
                )
                # Preserve the capacity of each draw through product reduction.
                result["retention_capacity"] = (("sample", "member"), capacities)
                for name in road.data_vars:
                    if name in keep:
                        buf = np.empty(
                            (len(points), count, road.sizes["time"]),
                            dtype=road[name].dtype,
                        )
                        buffers[name] = buf
                        result[name] = (("sample", "member", "time"), buf)
            capacities[:, block] = road.retention_capacity.values[:, None]
            for name, buf in buffers.items():
                buf[:, block] = road[name].values
        result.attrs.update(
            model_version=self.design, epoch=_hour(self.epoch).isoformat()
        )
        return result, final


@dataclass(frozen=True)
class BalancedV2(Balanced):
    """Stratify liquid retention and bridge properties over the same 16 draws."""

    analysis_version: ClassVar[str] = V2
    design: str = field(default=V2 + ADAPTIVE_SUFFIX, init=False)

    @staticmethod
    def _model(draw):
        traffic, pavement, exchange, _, stir = draw
        model = _column(traffic, pavement)
        wind = 1 if stir else -1
        # Each capacity appears four times and each deck depth eight times.
        retention = {
            (False, False): 0.08,
            (False, True): 0.15,
            (True, False): 0.18,
            (True, True): 0.30,
        }[exchange * wind < 0, traffic * exchange > 0]
        asphalt = model.cfg.asphalt.model_copy(update={"retention_mm": retention})
        deck = model.cfg.deck
        lower = (0.16, 0.30) if pavement * exchange * wind > 0 else (0.10, 0.16)
        deck = deck.model_copy(
            update=dict(
                thickness_m=(0.02, 0.04, *lower),
                conductivity=asphalt.conductivity[:2] + deck.conductivity[2:],
                heat_capacity=asphalt.heat_capacity[:2] + deck.heat_capacity[2:],
                retention_mm=retention,
            )
        )
        physics = model.cfg.model_copy(update=dict(asphalt=asphalt, deck=deck))
        return ColumnModel(physics, traffic_scale=model.traffic_scale)


DRIVERS = {"balanced": Balanced, "balanced-v2": BalancedV2}


def member_axes(
    data: xr.Dataset, members: range, selected: tuple[int, ...] | None
) -> xr.Dataset:
    """Restore the physical and native member coordinates after joint reductions."""
    labels = np.array(list(DESIGN), dtype=np.dtypes.StringDType())
    result = xr.Dataset(
        coords={
            "sample": data["sample"],
            "physical": labels,
            "member": list(members),
            "time": data.time,
        },
        attrs=data.attrs,
    )
    for name, variable in data.data_vars.items():
        result[name] = (
            ("sample", "physical", "member", "time"),
            variable.values.reshape(len(data["sample"]), len(labels), len(members), -1),
            variable.attrs,
        )
    return result.sel(member=list(selected)) if selected else result
