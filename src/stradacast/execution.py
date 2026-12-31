"""One explicit ICON cycle, fully preflighted before the first physics batch."""

import hashlib
import logging
import shutil
import subprocess
from collections import defaultdict
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

import geopandas as gp
import numpy as np
import xarray as xr

from .config import Config, utc
from .downscaling import downscale
from .ensemble import DESIGN, DRIVERS, Balanced, member_axes
from .exposure import network_manifest, prepare
from .forcing import Inventory, Loader, inputs, normalized
from .geography import grid_map
from .grib import Request
from .identity import build_id
from .labelled import normalize
from .metadata import quality
from .observations import ObservationPlan, RoadObservations
from .ogd import checksum
from .physics import (
    MAINTENANCE,
    STATE,
    ColumnModel,
    Model,
    bind_scenarios,
    parameters,
    scenario_groups,
)
from .products import (
    FLAGS,
    PROCESSES,
    STATES,
    WEATHER_FIELDS,
    classify,
    event_products,
    planned_products,
    product_bytes,
    road_fields,
    select,
    validate_output,
    weather_products,
)
from .resources import Resources
from .sampling import WEATHER_IDS, rotating, sampling_metadata
from .state import AnalysisState
from .storage import (
    BufferedWriter,
    Result,
    StorageError,
    Writer,
    checkpoint,
    current,
    new_id,
    publication,
    require_versions,
)
from .subset import project

LOG = logging.getLogger("stradacast")


@dataclass
class Cycle:
    request: Request
    inventory: Inventory
    mapping: np.ndarray
    decoded: xr.Dataset | None = None
    streamed_assets: list[dict] | None = None
    projected_bytes: int = 0
    projection_reused: bool = False

    @property
    def grid(self) -> str:
        if self.decoded is not None and not self.inventory:
            return self.decoded.attrs["grid"]
        return self.inventory["CLON", 0, 0].grid

    def selection(self) -> dict:
        return dict(
            grid_cells=self.inventory["CLON", 0, 0].cells
            if self.inventory
            else len(np.unique(self.mapping)),
            selected_cells=len(np.unique(self.mapping)),
            projected_bytes=self.projected_bytes,
            streamed=bool(self.inventory)
            and self.streamed_assets is not None
            and not self.projection_reused,
            projection_reused=self.projection_reused,
        )

    def bytes_per_cell(self) -> int:
        fields = 360 if self.request.advanced else 28
        return 8 * fields * len(self.request.members) * (self.request.hours + 1)

    def decode(self, budget: int, scratch: Path) -> None:
        """Normalize native cells once, spilling large selections into local arrays."""
        if self.decoded is not None and not self.inventory:
            return
        selected = np.unique(self.mapping)
        unit = self.bytes_per_cell()
        batch = max(1, budget // unit)
        if len(selected) <= batch:
            self.decoded = normalized(self.request, self.inventory, selected)
            return
        scratch.mkdir()
        required = unit * len(selected)
        if shutil.disk_usage(scratch).free < required:
            raise StorageError(
                f"Allow {required} bytes for temporary forcing on output volume"
            )
        LOG.info("spilling %d native cells in batches of %d", len(selected), batch)
        arrays = {}
        for i in range(0, len(selected), batch):
            region = slice(i, i + batch)
            piece = normalized(self.request, self.inventory, selected[region])
            if not i:
                self.decoded = xr.Dataset(
                    coords={
                        "cell": selected,
                        "member": piece.member,
                        "hour": piece.hour,
                    },
                    attrs=piece.attrs,
                )
                for name, arr in piece.data_vars.items():
                    dst = np.memmap(
                        scratch / str(name),
                        mode="w+",
                        dtype=arr.dtype,
                        shape=(len(selected), *arr.shape[1:]),
                    )
                    arrays[name] = dst
                    self.decoded[name] = (arr.dims, dst, arr.attrs)
            for name, dst in arrays.items():
                dst[region] = piece[name].values
            del piece
        for dst in arrays.values():
            dst.flush()

    def read(self, region: slice) -> xr.Dataset:
        if self.decoded is None:
            raise RuntimeError("Native fields have not been decoded")
        if self.request.advanced:
            # Profile diagnostics would otherwise expand the entire memory map.
            return self.decoded.sel(cell=np.unique(self.mapping[region]))
        return self.decoded


def _source() -> str | None:
    repo = Path(__file__).resolve().parents[2]
    if not (repo / ".git").is_dir():
        return None
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=repo,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _cycles(req: Request, config: Config) -> list[Request]:
    dates = [utc(t) for t in config.execution.history] + [req.cycle]
    return [
        replace(req, cycle=a, hours=int((b - a).total_seconds() / 3600))
        for a, b in zip(dates[:-1], dates[1:], strict=True)
    ] + [req]


def _driver(cfg: Config, epoch: datetime, first_row=0, threads=None):
    e = cfg.execution
    if e.ensemble == "single":
        raise ValueError("Select a Balanced ensemble")
    return DRIVERS[e.ensemble](
        epoch,
        first_row=first_row,
        threads=threads or e.threads or 1,
        adaptive_snow=e.adaptive_snow,
    )


def _epoch(cfg: Config, request: Request):
    first = utc((cfg.execution.history or (request.cycle,))[0])
    epoch = (
        utc(cfg.execution.epoch)
        if cfg.execution.epoch
        else first.replace(month=1, day=1, hour=0)
    )
    if epoch > first:
        raise ValueError("Forcing precedes the draw epoch")
    return epoch


def _compatibility(cfg: Config, last: Cycle, network: str, model: Model) -> dict:
    physics = cfg.physics.model_dump(mode="json")
    balanced = cfg.execution.ensemble != "single"
    engine = model.version
    if balanced:
        epoch = _epoch(cfg, last.request)
        physics.update(epoch=epoch.isoformat(), physical=list(DESIGN))
        if rotating(cfg.execution, last.request):
            physics["sampling"] = cfg.execution.ch2_sampling
        engine = _driver(cfg, epoch).design
    return dict(
        version=1,
        network=network,
        model=last.request.model,
        grid=last.grid,
        mapping=hashlib.sha256(last.mapping.tobytes()).hexdigest(),
        engine=engine,
        forcing_version=2,
        physics=physics,
        scenarios=list(cfg.execution.scenarios),
        members=list(last.request.members),
        fields=list(STATE),
    )


def _restart(cfg: Config, key: dict, start: datetime) -> np.ndarray | None:
    source = cfg.execution.restart
    if source is None:
        return None
    if (source / "CURRENT").exists():
        source = current(source)
    meta = Result(source).metadata
    if meta.get("observations", {}).get("initialized"):
        raise StorageError(
            "Cannot restart an observation-initialized forecast. Use unassisted analysis."
        )
    require_versions(meta, "state", "parameters", restart=True)
    file = source / "state.npy"
    contract = meta.get("restart_contract")
    if (
        cfg.execution.ensemble != "single"
        and cfg.execution.epoch is None
        and isinstance(contract, dict)
        and isinstance(contract.get("physics"), dict)
    ):
        # Carry the original radiation stream across calendar years.
        try:
            epoch = utc(datetime.fromisoformat(contract["physics"]["epoch"]))
        except (KeyError, ValueError, TypeError) as exc:
            raise StorageError("Invalid restart epoch") from exc
        if epoch > start or epoch.minute or epoch.second or epoch.microsecond:
            raise StorageError("Invalid restart epoch")
        key["physics"]["epoch"] = epoch.isoformat()
    if (
        not isinstance(contract, dict)
        or any(type(contract.get(k)) is not int for k in ("version", "forcing_version"))
        or contract != key
        or meta.get("state_time") != start.isoformat()
        or not meta.get("state_digest")
        or not file.is_file()
        or checksum(file) != meta["state_digest"]
    ):
        raise StorageError(
            "Incompatible restart. Check valid time, network, cycle product, members, scenarios, state and parameters."
        )
    return np.load(file, mmap_mode="r", allow_pickle=False)


class _Checksums:
    """Hash the same row-major, storage-precision data fields across batch boundaries."""

    def __init__(self):
        self.hashes: dict[str, Any] = {}
        self.logical_bytes = 0

    def write(self, name: str, start: int, ds: xr.Dataset) -> None:
        for field, arr in ds.data_vars.items():
            key = f"{name}/{field}"
            dtype = np.dtype("f4") if arr.dtype.kind == "f" else arr.dtype
            values = np.ascontiguousarray(arr.values, dtype=dtype)
            self.hashes.setdefault(key, hashlib.sha256()).update(
                memoryview(values).cast("B")
            )
            self.logical_bytes += values.nbytes


def _section_count(config: Config, model: Model, samples: int, workers: int) -> int:
    # The native model is stateless across spatial sections. Plugins need
    # not be thread-safe, and may depend on receiving a whole batch.
    if type(model) is not ColumnModel:
        return 1
    requested = config.execution.spatial_workers
    if requested is None:
        return 4 if workers >= 32 and samples >= 4096 else 1
    return min(workers, samples, requested)


def _write_batch(
    writer: Writer | _Checksums,
    config: Config,
    model: Model,
    cycles: list[Cycle],
    points: gp.GeoDataFrame,
    start: int,
    restart: np.ndarray | None,
    final: np.ndarray | None,
    workers: int,
    times: dict[str, float],
    observations: ObservationPlan | None = None,
) -> None:
    count = _section_count(config, model, len(points), workers)
    buffered = writer if isinstance(writer, BufferedWriter) else None
    if count == 1:
        for name, ds in _groups(
            config,
            model,
            cycles,
            points,
            start,
            restart,
            final,
            workers,
            times,
            buffered,
            observations,
        ):
            mark = perf_counter()
            writer.write(name, start, ds)
            times["serialization"] += perf_counter() - mark
            del ds
        return

    # Each section yields one group at a time. Submit complete groups in
    # order. The optional background writer has a separate worker budget.
    began = perf_counter()
    clocks: list[dict[str, float]] = [defaultdict(float) for _ in range(count)]
    sections = []
    per_section, extra = divmod(workers, count)
    bounds = [i * len(points) // count for i in range(count + 1)]
    for i in range(count):
        left, right = bounds[i : i + 2]
        sections.append(
            _groups(
                config,
                model,
                cycles,
                points.iloc[left:right],
                start + left,
                restart,
                None if final is None else final[left:right],
                per_section + int(i < extra),
                clocks[i],
                buffered,
                observations,
            )
        )
    writing = 0.0
    with ThreadPoolExecutor(max_workers=count) as pool:
        while True:
            group = list(pool.map(_next_group, sections))
            if all(item is None for item in group):
                break
            if any(item is None for item in group):
                raise StorageError("Inconsistent number of groups across road sections")
            values = [item for item in group if item is not None]
            name = values[0][0]
            if any(
                k != name or ds.sizes["sample"] != bounds[i + 1] - bounds[i]
                for i, (k, ds) in enumerate(values)
            ):
                raise StorageError("Inconsistent output across road sections")
            mark = perf_counter()
            if isinstance(writer, Writer):
                writer.write_sections(name, start, tuple(ds for _, ds in values))
            else:
                for i, (_, ds) in enumerate(values):
                    writer.write(name, start + bounds[i], ds)
                del ds
            writing += perf_counter() - mark
            del group, values
    elapsed = perf_counter() - began
    mean_work = 0.0
    for clock in clocks:
        for stage, seconds in clock.items():
            times[stage] += seconds / count
            mean_work += seconds / count
    times["serialization"] += writing
    times["section_wait"] = times.get("section_wait", 0.0) + max(
        0.0, elapsed - mean_work - writing
    )


def _next_group(
    groups: Generator[tuple[str, xr.Dataset]],
) -> tuple[str, xr.Dataset] | None:
    return next(groups, None)


def _groups(
    config: Config,
    model: Model,
    cycles: list[Cycle],
    points: gp.GeoDataFrame,
    start: int,
    restart: np.ndarray | None,
    final: np.ndarray | None,
    workers: int,
    times: dict[str, float],
    buffered: BufferedWriter | None = None,
    observations: ObservationPlan | None = None,
) -> Generator[tuple[str, xr.Dataset]]:
    output = config.output
    balanced = config.execution.ensemble != "single"
    members = cycles[-1].request.members
    rotate = rotating(config.execution, cycles[-1].request)
    needed = road_fields(output)
    simulated = needed
    if observations is not None and observations.donors is not None:
        simulated |= {"pavement_temperature"}
    names = output.export_variables
    need_weather = (
        names is None
        or not WEATHER_FIELDS.isdisjoint(names)
        or any(
            p.variable in WEATHER_FIELDS
            for event in output.reductions
            for p in event.all_of
        )
    )
    met = None

    def reduce_fields(data, *, joint=False):
        mark = perf_counter()
        options = output.model_copy(update={"members": None}) if joint else output
        result = select(data, options, supported)
        if joint and "members" in result:
            result["members"] = member_axes(result["members"], members, output.members)
        times["selection_and_statistics"] += perf_counter() - mark
        return result

    scenarios = config.execution.scenarios

    def write_road(road, group):
        # Keep views of this trajectory local so no product retains the
        # native output buffer when the next scenario starts.
        mark = perf_counter()
        diagnosis = classify(
            road, supported, needed, _owned_native=type(model) is ColumnModel
        )
        times["road_products"] += perf_counter() - mark
        products = reduce_fields(diagnosis, joint=balanced)
        if output.reductions:
            mark = perf_counter()
            weather = met
            if balanced and weather is not None:
                # Align each road path with its own unperturbed meteorological member.
                weather = weather.isel(
                    member=list(WEATHER_IDS)
                    if rotate
                    else np.tile(members, len(DESIGN))
                ).assign_coords(member=road.member)
            fields = (
                diagnosis
                if weather is None
                else xr.merge((weather, diagnosis), join="exact", compat="no_conflicts")
            )
            events = event_products(fields, output)
            times["selection_and_statistics"] += perf_counter() - mark
            products["events"] = events
        for index in group:
            scenario = scenarios[index]
            for name, ds in products.items():
                output_ds = ds
                if index != group[0] and "scenario" in ds.attrs:
                    output_ds = ds.assign_attrs(scenario=scenario)
                yield f"{scenario}/{name}", output_ds

    region = slice(start, start + len(points))
    supported = points.supported.to_numpy()
    states: list[np.ndarray | None]
    if config.execution.analysis is not None:
        assert restart is not None
        # Fork each deterministic draw to all native members only for this block.
        initial = restart[region]
        if observations is not None:
            initial = observations.fork(start, initial)
        states = [initial if rotate else np.repeat(initial, len(members), axis=1)]
    else:
        states = [
            None if restart is None else restart[region, j]
            for j in range(len(scenarios))
        ]
    for c in cycles:
        mark = perf_counter()
        cells = c.mapping[region]
        native = c.read(region)
        forcing = downscale(native, points, cells)
        times["downscaling"] += perf_counter() - mark
        mark = perf_counter()
        simulate = (
            None
            if balanced
            else bind_scenarios(
                model,
                forcing,
                points,
                output.interval_minutes,
                workers,
                recycle_output=True,
            )
        )
        groups = scenario_groups(
            model, scenarios, states, c.request.cycle, c.request.hours
        )
        times["simulation"] += perf_counter() - mark
        previous_maintenance = False
        for group in groups:
            j = group[0]
            maintenance = scenarios[j] in MAINTENANCE
            if buffered is not None and previous_maintenance and maintenance:
                # The native model can overwrite its preceding trajectory.
                # Wait for every output view of that group to be consumed.
                mark = perf_counter()
                buffered.wait()
                times["serialization"] += perf_counter() - mark
            previous_maintenance = maintenance
            mark = perf_counter()
            if simulate is None:
                assert config.execution.epoch is not None
                driver = _driver(config, config.execution.epoch, start, workers)
                road, end_state = driver._batch(
                    native,
                    points,
                    cells,
                    states[j],
                    output.interval_minutes,
                    simulated if c is cycles[-1] else frozenset(),
                    rotate=rotate,
                )
            else:
                road, end_state = simulate(scenarios[j], states[j])
            for index in group:
                states[index] = end_state
            if not np.array_equal(
                road.member.values,
                np.arange(len(WEATHER_IDS) if rotate else len(DESIGN) * len(members))
                if balanced
                else c.request.members,
            ) or not np.array_equal(road["sample"].values, points.sample_id):
                raise ValueError("Model changed sample or native member identity")
            times["simulation"] += perf_counter() - mark
            if c is not cycles[-1]:
                continue
            if final is not None:
                mark = perf_counter()
                for index in group:
                    final[: len(points), index] = end_state
                times["serialization"] += perf_counter() - mark
            if j == 0:
                mark = perf_counter()
                flags = quality(points, config.physics, forcing, cells)
                times["quality"] += perf_counter() - mark
                yield "quality", flags
                if observations is not None:
                    mark = perf_counter()
                    diagnostics = observations.diagnostics(start, points, road)
                    times["observations"] += perf_counter() - mark
                    yield "observations", diagnostics
                if need_weather:
                    mark = perf_counter()
                    met = weather_products(
                        forcing, road.time, output.interval_minutes, supported
                    )
                    times["weather_products"] += perf_counter() - mark
                    for name, ds in reduce_fields(met).items():
                        yield f"weather/{name}", ds
            yield from write_road(road, group)
            del road
        del simulate  # Release packed weather before decoding the next cycle.


def _disk_plan(
    cfg: Config,
    cycles: list[Cycle],
    resources: Resources,
    count: int,
    *,
    compute_only: bool = False,
) -> dict[str, int]:
    """Account for simultaneous forcing spills and final state before any integration."""
    volume = cfg.output.path
    while not volume.exists() and volume.parent != volume:
        volume = volume.parent
    if not volume.is_dir():
        raise StorageError("Output path must be a local directory")
    available = shutil.disk_usage(volume).free
    state = (
        count
        * len(cfg.execution.scenarios)
        * len(cycles[-1].request.members)
        * (len(DESIGN) if cfg.execution.ensemble != "single" else 1)
        * len(STATE)
        * 8
    )
    if compute_only or not cfg.output.checkpoint:
        state = 0
    spill = 0
    for cycle in cycles:
        size = cycle.bytes_per_cell() * len(np.unique(cycle.mapping))
        if cycle.inventory and size > resources.forcing_bytes_per_cycle:
            spill += size
    steps = cycles[-1].request.hours * (60 // cfg.output.interval_minutes)
    extra = 0
    if cfg.observations is not None:
        extra = count * (2 + 4 * (3 + len(DESIGN)))
        if cfg.observations.mode != "measured":
            extra += count * (9 + 5 * steps)
    required = state + spill + 1024**2
    if required > available:
        raise StorageError(
            f"Insufficient disk space on output volume. Need {required} bytes for checkpoint, spill allowance and staging, have {available}. Forecast arrays require extra space."
        )
    return dict(
        available_bytes=available,
        checkpoint_bytes=state,
        estimated_uncompressed_product_bytes=0
        if compute_only
        else extra
        + product_bytes(
            cfg.output,
            count,
            steps,
            len(cycles[-1].request.members),
            len(DESIGN) if cfg.execution.ensemble != "single" else 1,
            len(cfg.execution.scenarios),
        ),
        estimated_spill_bytes=spill,
        staging_reserve_bytes=1024**2,
    )


class Forecast:
    """Forecast entry point. A custom loader or model is optional."""

    def __init__(
        self,
        config: Config,
        loader: Loader | None = None,
        model: Model | None = None,
        *,
        observations: RoadObservations | None = None,
    ):
        if observations is not None and config.observations is None:
            raise ValueError("Enable observations in the configuration first")
        self.observations = observations
        validate_output(config.output)
        if model is not None and config.execution.ensemble != "single":
            raise ValueError("Custom models require execution.ensemble='single'")
        if model is None:
            physical = config.physics
            parameters(
                getattr(physical, physical.material),
                physical.material == "deck",
                physical.step_seconds,
            )
            parameters(physical.deck, True, physical.step_seconds)
        self.config = config
        if loader is not None and config.weather.cache == "cells":
            raise ValueError("The cells cache requires the built-in OGD loader")
        self.loader = loader
        self.model = model or ColumnModel(config.physics)

    @classmethod
    def from_config(cls, path: Path | str, **overrides: Any) -> "Forecast":
        return cls(Config.load(path, **overrides))

    def driver(self, epoch: datetime, *, first_row: int = 0) -> Balanced:
        """Use the configured Balanced design for deterministic analysis and direct experiments."""
        return _driver(self.config, utc(epoch), first_row)

    def plan(self, model: str, init_time: datetime) -> dict:
        """Offline preview. No guesses about actual network size, acquisition or checkpoint validity."""
        req = self.config.plan(model, init_time)
        cfg = self.config
        e = cfg.execution
        balanced = e.ensemble != "single"
        epoch = _epoch(cfg, req) if balanced else None
        rotate = rotating(e, req)
        paths = (
            len(WEATHER_IDS)
            if rotate
            else len(req.members) * (len(DESIGN) if balanced else 1)
        )
        pending = e.initialization in ("analysis", "restart") and e.epoch is None
        output = planned_products(cfg.output, e.scenarios, req.members)
        if cfg.observations is not None:
            output["groups"].append("observations")
            output["observations"] = cfg.observations.mode
        return dict(
            package_version=version("stradacast"),
            build_id=build_id(),
            model=req.model,
            init_time=req.cycle.isoformat(),
            hours=req.hours,
            initialization=e.initialization,
            epoch=epoch.isoformat() if epoch and not pending else None,
            engine=_driver(cfg, epoch).design if epoch else self.model.version,
            ensemble=e.ensemble,
            adaptive_snow=e.adaptive_snow,
            weather_members=list(req.members),
            physical_draws=list(DESIGN) if balanced else [],
            road_trajectories=paths,
            **(sampling_metadata() if rotate else {}),
            trajectory_hours_per_sample=paths
            * sum(c.hours for c in _cycles(req, cfg))
            * len(e.scenarios),
            output=output,
        )

    def prepare(self) -> Path:
        return prepare(self.config.geography, self.config.cache)

    def download(self, model: str, init_time: datetime) -> dict[str, str]:
        r = self.config.plan(model, init_time)
        if self.config.weather.loader != "ogd":
            raise ValueError("Download requires the OGD source")
        return {
            path.name: checksum(path)
            for c in _cycles(r, self.config)
            for path in c.download(self.config.weather.path)
        }

    @contextmanager
    def _validated(
        self, request: Request, weather: xr.Dataset | None = None
    ) -> Generator[
        tuple[gp.GeoDataFrame, list[Cycle], dict, np.ndarray | None], None, None
    ]:
        cfg = self.config
        network = current(cfg.geography.network)
        info = network_manifest(network)
        selection = cfg.geography.model_dump(
            mode="json", exclude={"network", "polygon", "road_plan"}
        )
        if cfg.geography.polygon:
            selection["polygon_digest"] = checksum(cfg.geography.polygon)
        if (
            info["schema"] != 1
            or info["selection"] != selection
            or info["version"] != network.name
        ):
            raise StorageError("Network configuration changed. Run prepare.")
        points = gp.read_parquet(network / "samples.parquet")
        # Carry provenance from the verified version even if CURRENT changes.
        points.attrs["network_attribution"] = info["attribution"]
        with ExitStack() as stack:
            cycles = []
            if weather is not None:
                if self.loader is not None or cfg.execution.history:
                    raise ValueError(
                        "Pass one labelled cycle without a loader or spinup history"
                    )
                native, cells, digest = normalize(weather, request, points)
                cycles.append(
                    Cycle(
                        request,
                        {},
                        cells,
                        decoded=native,
                        streamed_assets=[
                            dict(
                                file="hourly-weather",
                                sha256=digest,
                                bytes=native.nbytes,
                            )
                        ],
                    )
                )
            for r in [] if weather is not None else _cycles(request, cfg):
                if (
                    cfg.weather.loader == "ogd"
                    and cfg.weather.cache is not True
                    and self.loader is None
                ):
                    subset = stack.enter_context(
                        project(
                            r,
                            points,
                            cfg.cache,
                            cfg.weather.path,
                            retain_for=network.name
                            if cfg.weather.cache == "cells"
                            else None,
                        )
                    )
                    cycles.append(
                        Cycle(
                            r,
                            subset.inventory,
                            subset.mapping,
                            streamed_assets=subset.assets,
                            projected_bytes=subset.projected_bytes,
                            projection_reused=subset.reused,
                        )
                    )
                    continue
                inventory = stack.enter_context(inputs(r, cfg.weather, self.loader))
                mapping = grid_map(points, inventory, cfg.cache)
                cycles.append(Cycle(r, inventory, mapping))
            key = _compatibility(cfg, cycles[-1], network.name, self.model)
            if cfg.execution.analysis is not None:
                prior, driver = AnalysisState(cfg.execution.analysis)._open(
                    points, request.cycle, cfg.execution.epoch
                )
                if type(driver) is not DRIVERS[cfg.execution.ensemble]:
                    raise StorageError("Incompatible analysis checkpoint ensemble")
                key["physics"]["epoch"] = driver.epoch.isoformat()
            else:
                prior = _restart(cfg, key, request.cycle)
            yield points, cycles, key, prior

    def _observation_plan(self, points, cycles, key, initial):
        options = self.config.observations
        if options is None:
            return None
        assert self.config.execution.analysis is not None
        issue = cycles[-1].request.cycle
        driver = self.driver(datetime.fromisoformat(key["physics"]["epoch"]))
        plan = ObservationPlan.prepare(
            options,
            self.observations,
            points,
            issue,
            driver,
            initial,
            self.config.execution.analysis,
        )
        if plan.metadata["initialized"]:
            # An assisted fork is terminal, even for readers predating this option.
            key["observation_update"] = plan.metadata["packet_sha256"]
        return plan

    def _resource_report(self, resources: Resources) -> dict:
        return dict(
            **asdict(resources),
            compute_threads=resources.compute_threads,
            spatial_workers=_section_count(
                self.config,
                self.model,
                resources.block_points,
                resources.compute_threads,
            ),
        )

    def validate(
        self, model: str, init_time: datetime, *, weather: xr.Dataset | None = None
    ) -> dict:
        with self._validated(self.config.plan(model, init_time), weather) as (
            points,
            cycles,
            key,
            initial,
        ):
            observations = self._observation_plan(points, cycles, key, initial)
            resources = Resources.plan(
                self.config,
                [c.request for c in cycles],
                len(points),
                int(points.memory_usage(deep=True).sum()),
                native=type(self.model) is ColumnModel,
                observation_bytes=observations.resident_bytes if observations else 0,
            )
            return dict(
                resources=self._resource_report(resources),
                disk=_disk_plan(self.config, cycles, resources, len(points)),
                samples=len(points),
                messages=[len(c.inventory) for c in cycles],
                native_selection=[c.selection() for c in cycles],
                contract=key,
                **({"observations": observations.metadata} if observations else {}),
                plan={
                    **self.plan(model, init_time),
                    "epoch": key["physics"].get("epoch"),
                },
            )

    def forcing_blocks(
        self, model: str, init_time: datetime, *, block_points: int = 32
    ) -> Generator[tuple[int, gp.GeoDataFrame, xr.Dataset, np.ndarray]]:
        """Yield ordered offset, road rows, normalized weather and cell IDs.

        Uses only the weather and road preparation path. Consumers control
        integration, initial state and output. Each block owns its weather.
        """
        cfg = self.config
        if block_points < 1 or cfg.execution.initialization != "cold":
            raise ValueError(
                "Supply positive block_points and manage history outside the loader"
            )
        request = cfg.plan(model, init_time)
        with (
            self._validated(request) as (points, cycles, _, _),
            TemporaryDirectory() as scratch,
        ):
            (cycle,) = cycles
            cycle.decode(
                cfg.execution.forcing_memory_mib * 1024**2, Path(scratch) / "forcing"
            )
            for offset in range(0, len(points), block_points):
                sl = slice(offset, offset + block_points)
                cells = cycle.mapping[sl].copy()
                native = cycle.read(sl).sel(cell=np.unique(cells)).copy(deep=True)
                native.CLCT.attrs["units"] = "%"
                yield offset, points.iloc[sl].copy(), native, cells

    def benchmark_compute(self, model: str, init_time: datetime) -> dict:
        """Hash selected fields without publishing a forecast or restart file."""
        report = self._execute(model, init_time, compute_only=True)
        assert isinstance(report, dict)
        return report

    def run(
        self, model: str, init_time: datetime, *, weather: xr.Dataset | None = None
    ) -> Result:
        result = self._execute(model, init_time, compute_only=False, weather=weather)
        assert isinstance(result, Result)
        return result

    def _execute(
        self,
        model: str,
        init_time: datetime,
        *,
        compute_only: bool,
        weather: xr.Dataset | None = None,
    ) -> Result | dict:
        cfg = self.config
        r = cfg.plan(model, init_time)
        start = datetime.now(UTC)
        tic = perf_counter()
        root = cfg.output.path
        identifier = new_id()
        LOG.info("validating model=%s cycle=%s", r.model, r.cycle.isoformat())
        with self._validated(r, weather) as (points, cycles, key, restart):
            observations = self._observation_plan(points, cycles, key, restart)
            info = {"observations": observations.metadata} if observations else {}
            balanced = cfg.execution.ensemble != "single"
            rotate = rotating(cfg.execution, r)
            if balanced:
                execution = cfg.execution.model_copy(
                    update={"epoch": datetime.fromisoformat(key["physics"]["epoch"])}
                )
                cfg = cfg.model_copy(update={"execution": execution})
            assets = sorted(
                {
                    message.path
                    for c in cycles
                    if c.streamed_assets is None
                    for message in c.inventory.values()
                }
            )
            hashes = [
                dict(file=p.name, sha256=checksum(p), bytes=p.stat().st_size)
                for p in assets
            ]
            hashes.extend(
                sorted(
                    (item for c in cycles for item in c.streamed_assets or []),
                    key=lambda item: item["file"],
                )
            )
            resources = Resources.plan(
                cfg,
                [c.request for c in cycles],
                len(points),
                int(points.memory_usage(deep=True).sum()),
                compute_only=compute_only,
                native=type(self.model) is ColumnModel,
                observation_bytes=observations.resident_bytes if observations else 0,
            )
            disk = _disk_plan(
                cfg, cycles, resources, len(points), compute_only=compute_only
            )
            times = dict(
                downscaling=0.0,
                simulation=0.0,
                quality=0.0,
                **({"observations": 0.0} if observations else {}),
                road_products=0.0,
                weather_products=0.0,
                serialization=0.0,
                selection_and_statistics=0.0,
            )
            checked = perf_counter()
            shape = (
                len(points),
                len(cfg.execution.scenarios),
                len(WEATHER_IDS)
                if rotate
                else len(r.members) * (len(DESIGN) if balanced else 1),
                len(STATE),
            )
            root.mkdir(parents=True, exist_ok=True)
            with (
                (
                    nullcontext(None)
                    if compute_only
                    else publication(
                        root, identifier, disk["checkpoint_bytes"] + 1024**2
                    )
                ) as stage,
                TemporaryDirectory(dir=root, prefix=".forcing-") as scratch,
                ExitStack() as background,
            ):
                budget = resources.forcing_bytes_per_cycle
                mark = perf_counter()
                for n, c in enumerate(cycles):
                    c.decode(budget, Path(scratch) / str(n))
                times["decode"] = perf_counter() - mark
                size = resources.block_points
                if stage is None:
                    writer = _Checksums()
                elif resources.compression_workers:
                    writer = BufferedWriter(
                        stage,
                        len(points),
                        cfg.output.model_copy(update={"block_points": size}),
                        workers=resources.compression_workers,
                        executor=background.enter_context(
                            ThreadPoolExecutor(max_workers=1)
                        ),
                    )
                else:
                    writer = Writer(
                        stage,
                        len(points),
                        cfg.output.model_copy(update={"block_points": size}),
                        workers=resources.threads,
                    )
                with (
                    checkpoint(stage / "state.npy", shape)
                    if stage is not None and cfg.output.checkpoint
                    else nullcontext(None)
                ) as stream:
                    final = (
                        np.empty((size, *shape[1:]), dtype="<f8")
                        if stream is not None
                        else None
                    )
                    started_batches = perf_counter()
                    for i in range(0, len(points), size):
                        LOG.info(
                            "processing samples %d through %d",
                            i,
                            min(len(points), i + size) - 1,
                        )
                        _write_batch(
                            writer,
                            cfg,
                            self.model,
                            cycles,
                            points.iloc[i : i + size],
                            i,
                            restart,
                            final,
                            resources.compute_threads,
                            times,
                            observations,
                        )
                        if stream is not None and final is not None:
                            mark = perf_counter()
                            rows = min(size, len(points) - i)
                            stream.write(memoryview(final[:rows]).cast("B"))
                            times["serialization"] += perf_counter() - mark
                        completed = min(i + size, len(points))
                        elapsed = perf_counter() - started_batches
                        LOG.info(
                            "completed %d/%d samples, estimated %.1f s of batch work remaining",
                            completed,
                            len(points),
                            elapsed * (len(points) - completed) / completed,
                        )
                if isinstance(writer, BufferedWriter):
                    mark = perf_counter()
                    writer.wait()
                    times["serialization"] += perf_counter() - mark
                if isinstance(writer, _Checksums):
                    times["checksum"] = times.pop("serialization")
                    return dict(
                        benchmark="compute_only",
                        model=r.model,
                        init_time=r.cycle.isoformat(),
                        samples=len(points),
                        network_version=key["network"],
                        engine=key["engine"],
                        native_selection=[c.selection() for c in cycles],
                        settings=cfg.model_dump(mode="json", exclude={"observations"}),
                        **info,
                        inputs=hashes,
                        resources=self._resource_report(resources),
                        disk=disk,
                        validation_seconds=checked - tic,
                        stage_seconds=times,
                        logical_bytes=writer.logical_bytes,
                        field_sha256={
                            k: v.hexdigest() for k, v in writer.hashes.items()
                        },
                    )
                assert stage is not None
                end = r.cycle + timedelta(hours=r.hours)
                if weather is not None:
                    weather_source = (
                        "Synthetic hourly weather"
                        if cfg.weather.synthetic
                        else "User-supplied hourly weather"
                    )
                elif self.loader is not None:
                    weather_source = "Custom weather loader"
                elif cfg.weather.synthetic:
                    weather_source = "Synthetic GRIB"
                elif cfg.weather.loader == "directory":
                    weather_source = "User-supplied GRIB"
                else:
                    weather_source = "MeteoSwiss ICON-CH open data"
                writer.finish(
                    dict(
                        id=identifier,
                        experimental=True,
                        package_version=version("stradacast"),
                        disk=disk,
                        revision=_source(),
                        provenance=dict(
                            schema=2 if rotate else 1,
                            **(sampling_metadata() if rotate else {}),
                            build_id=build_id(),
                            input_kind="labelled" if weather is not None else "grib",
                            engine=key["engine"],
                            ensemble=cfg.execution.ensemble,
                            epoch=key["physics"].get("epoch"),
                            adaptive_snow=cfg.execution.adaptive_snow,
                            weather_count=len(r.members),
                            physical_count=len(DESIGN) if balanced else 1,
                            weighting="equal",
                            initialization=cfg.execution.initialization,
                        ),
                        init_time=r.cycle.isoformat(),
                        model=r.model,
                        forcing_version=2,
                        spatial_coverage_wgs84=[
                            float(points.lon.min()),
                            float(points.lat.min()),
                            float(points.lon.max()),
                            float(points.lat.max()),
                        ],
                        grid_resolution_m=None
                        if weather is not None
                        else 1000
                        if r.model == "ch1"
                        else 2100,
                        horizontal_mapping="supplied source_cell"
                        if weather is not None
                        else "land-v1: minimise horizontal distance + twice absolute altitude mismatch + 4000 m water penalty among 8 nearest cells",
                        elevation_correction="profile gradient clipped to +/-0.01 K/m, limited to +/-5 K"
                        if r.advanced
                        else "-0.0065 K/m, limited to +/-5 K",
                        radiation_correction="24 horizon sectors, sky view and 5-minute beam geometry",
                        time_axis=dict(
                            first=(
                                r.cycle + timedelta(minutes=cfg.output.interval_minutes)
                            ).isoformat(),
                            last=end.isoformat(),
                            interval_minutes=cfg.output.interval_minutes,
                            timezone="UTC",
                        ),
                        initialization=dict(
                            method=cfg.execution.initialization,
                            state_time=r.cycle.isoformat(),
                            history=[
                                dict(
                                    cycle=c.request.cycle.isoformat(),
                                    hours=c.request.hours,
                                    grid=c.inventory["CLAT", 0, 0].grid,
                                )
                                for c in cycles[:-1]
                            ],
                            restart_id=Path(restart.filename).parent.name
                            if isinstance(restart, np.memmap) and restart.filename
                            else None,
                            restart_sha256=checksum(Path(restart.filename))
                            if isinstance(restart, np.memmap) and restart.filename
                            else None,
                        ),
                        raw_ensemble_policy="equal weights over 84 rotating paths, no calibration"
                        if rotate
                        else "equal physical × weather weights, no calibration"
                        if balanced
                        else "equal weights, control included once, no calibration"
                        if not r.control
                        else None,
                        issue_time_status="unknown",
                        missing_values=dict(
                            continuous="NaN",
                            weather_codes=255,
                            state=0,
                            bits="consult quality/supported",
                        ),
                        first_hour="supplied initial instantaneous fields"
                        if weather is not None and weather.sizes["time"] == r.hours + 1
                        else "hold +1 h instantaneous fields, retain original interval fields",
                        mode="balanced"
                        if balanced
                        else "deterministic"
                        if r.control
                        else "raw_ensemble",
                        physical_draws=list(DESIGN) if balanced else [],
                        road_trajectories=shape[2],
                        expected_members=list(r.members),
                        exported_members=[]
                        if cfg.output.products == "summaries"
                        else list(cfg.output.members or r.members),
                        network_version=key["network"],
                        samples=len(points),
                        masked=int((~points.supported).sum()),
                        generated=start.isoformat(),
                        issue_time=None,
                        state_time=end.isoformat(),
                        restart_contract=key,
                        config=cfg.model_dump(mode="json", exclude={"observations"}),
                        **info,
                        input_assets=hashes,
                        native_selection=[c.selection() for c in cycles],
                        states=STATES,
                        condition_bits=FLAGS,
                        process_bits=PROCESSES,
                        derived_subhourly=cfg.output.interval_minutes < 60,
                        source=f"{weather_source} / {points.attrs['network_attribution']}",
                        validation_seconds=checked - tic,
                        resources=self._resource_report(resources),
                        stage_seconds=times,
                        processing_seconds=perf_counter() - checked,
                        warnings=["initial stores and temperatures uncertain"]
                        if cfg.execution.initialization == "cold"
                        else [],
                    )
                )
        return Result(root / identifier)
