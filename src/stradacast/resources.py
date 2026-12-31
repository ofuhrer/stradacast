"""Size batches before allocating dynamic forcing and trajectory arrays."""

import os
from dataclasses import dataclass

from .config import Config
from .ensemble import DESIGN
from .grib import Request
from .sampling import rotating

MIB = 1024**2


def available_workers() -> int:
    if hasattr(os, "sched_getaffinity"):
        return max(1, len(os.sched_getaffinity(0)))
    return os.cpu_count() or 1


@dataclass(frozen=True)
class Resources:
    threads: int
    block_points: int
    forcing_bytes_per_cycle: int
    fixed_bytes: int
    bytes_per_point: int
    compression_workers: int = 0

    @property
    def compute_threads(self) -> int:
        # One coordinator owns the writer while the next group is computing.
        return (
            self.threads - self.compression_workers - int(self.compression_workers > 0)
        )

    @classmethod
    def plan(
        cls,
        config: Config,
        requests: list[Request],
        samples: int,
        network_bytes: int,
        *,
        compute_only: bool = False,
        native: bool = True,
        observation_bytes: int = 0,
    ) -> "Resources":
        """Estimate peak in-flight arrays, not a process-wide RSS guarantee."""
        execution = config.execution
        output = config.output
        available = available_workers()
        threads = min(available, execution.threads or available)
        compression = 0
        if execution.overlap_writes and not compute_only and native and threads >= 4:
            compression = min(32, max(1, threads // 8))
        members = len(requests[-1].members)
        analysis_draws = len(DESIGN) if execution.ensemble != "single" else 1
        draws = 4 if rotating(execution, requests[-1]) else analysis_draws
        hours = max(r.hours for r in requests)
        steps = hours * (60 // output.interval_minutes)
        # Fixed allowance includes loaded libraries, GRIB handles, grid indices,
        # checkpoint pages and the resident geometry. Scenarios execute in order.
        state_bytes = 8 * 11 * members * draws * len(execution.scenarios)
        skip_state = compute_only or not output.checkpoint
        resident_state = 0 if execution.restart is None else state_bytes
        if execution.analysis is not None:
            resident_state = 8 * 11 * analysis_draws
        fixed = (
            256 * MIB + network_bytes + samples * (8 * len(requests) + resident_state)
        )
        if config.observations is not None:
            # The previous checkpoint closes after computing sparse increments.
            fixed += observation_bytes
            if config.observations.mode != "measured":
                fixed += min(threads, execution.spatial_workers or 4) * 4 * MIB
        spare = execution.memory_mib * MIB - fixed
        forcing = min(execution.forcing_memory_mib * MIB, max(0, spare // 3))
        # Include hourly weather, optional 80-level profile temporaries, model
        # state, emitted weather/road arrays, classification and reduction copies.
        hourly = 80 + (1200 if requests[-1].advanced else 0)
        trajectory = 197 * draws
        statistics = max(
            len(item.statistics) + len(item.quantiles)
            for item in (output, *output.by_variable)
        )
        summaries = 0 if output.products == "members" else 96 * (statistics + 3)
        point = 8 * (
            members * (hourly * (hours + 1) + trajectory * steps)
            + steps * (summaries + 2 * len(output.reductions))
        )
        if compression:
            # One extra group can retain native output, derived arrays and
            # reductions while the next group is computed.
            point += (
                8
                * steps
                * (80 * members * draws + summaries + 2 * len(output.reductions))
            )
        # Per-scenario simulation state and, when requested, a contiguous
        # output block. Only the incoming restart may span the whole network.
        point += state_bytes * (1 if skip_state else 2)
        if config.observations is not None:
            point += resident_state + 256
            if config.observations.mode != "measured":
                point += 8 * steps * (2 * members * draws + 6)
        batch = min(samples, output.block_points, (spare - forcing) // point)
        per_cycle = forcing // len(requests)
        if batch < 1 or per_cycle < 8 * (
            360 if requests[-1].advanced else 28
        ) * members * (hours + 1):
            raise ValueError(
                "Infeasible execution.memory_mib or forcing_memory_mib. Increase the budget or reduce the selection."
            )
        return cls(threads, batch, per_cycle, fixed, point, compression)
