"""Time one distributed sample of road rows through computation and hashing."""

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import zarr

from stradacast import Forecast
from stradacast.config import Config
from stradacast.execution import Cycle, _Checksums, _write_batch
from stradacast.ogd import checksum
from stradacast.physics import STATE
from stradacast.resources import Resources
from stradacast.storage import Result, Writer, checkpoint, current, new_id, publication


def sample_rows(count: int, strips: int, width: int) -> np.ndarray:
    """Evenly space contiguous, non-overlapping strips in network row order."""
    if min(strips, width) < 1 or strips * width > count:
        raise ValueError("Strips must be positive and fit the network")
    starts = np.linspace(0, count - width, strips, dtype=int)
    return (starts[:, None] + np.arange(width)).ravel()


def publish_block(root, cfg, model, cycles, block, state, final, threads):
    """Publish into an isolated trial directory, then read back all fields."""
    if not cfg.output.checkpoint:
        raise ValueError("Publication trial requires a checkpoint")
    times = defaultdict(float)
    start = perf_counter()
    with publication(root, new_id(), final.nbytes + 2**20) as stage:
        writer = Writer(stage, len(block), cfg.output, workers=threads)
        with checkpoint(stage / "state.npy", final.shape) as stream:
            _write_batch(
                writer, cfg, model, cycles, block, 0, state, final, threads, times
            )
            stream.write(memoryview(final).cast("B"))
        writer.finish(
            dict(stage_seconds=times, processing_seconds=perf_counter() - start)
        )
    elapsed = perf_counter() - start
    saved = Result(current(root))
    meta = saved.metadata
    listing = saved.path / "SHA256SUMS"
    if checksum(listing) != meta["checksums_digest"]:
        raise ValueError("Invalid file listing")
    size = 0
    for line in listing.read_text().splitlines():
        digest, name = line.split("  ", 1)
        path = saved.path / name
        if checksum(path) != digest:
            raise ValueError(f"Checksum mismatch for {name}")
        size += path.stat().st_size
    hashes = {}
    logical = 0
    for group, fields in meta["groups"].items():
        arrays = zarr.open_group(saved.path / group, mode="r")
        for name in fields:
            values = np.ascontiguousarray(arrays[name][:])
            hashes[f"{group}/{name}"] = hashlib.sha256(values).hexdigest()
            logical += values.nbytes
    data = np.load(saved.path / "state.npy", allow_pickle=False)
    if data.shape != final.shape or data.tobytes() != final.tobytes():
        raise ValueError("Stored state changed during publication")
    return dict(
        fields=len(hashes),
        elapsed_s=elapsed,
        stages=dict(times),
        bytes=logical,
        files_sha256=meta["checksums_digest"],
        stored_bytes=size,
        digest=hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
        state=hashlib.sha256(data).hexdigest(),
    )


def trial(
    api: Forecast,
    model: str,
    init: datetime,
    strips: int,
    width: int,
    *,
    publish: bool = False,
) -> dict:
    """Exercise the same model, scenarios, filters and field hashes as compute-only."""
    cfg = api.config
    req = cfg.plan(model, init)
    with api._validated(req) as (points, cycles, contract, initial):
        resources = Resources.plan(
            cfg,
            [cycle.request for cycle in cycles],
            len(points),
            int(points.memory_usage(deep=True).sum()),
        )
        if strips * width > resources.block_points:
            raise ValueError("Sample exceeds the planned block size")
        rows = sample_rows(len(points), strips, width)
        block = points.iloc[rows]
        state = None if initial is None else initial[rows]
        final = np.empty(
            (len(rows), len(cfg.execution.scenarios), len(req.members), len(STATE))
        )
        times = defaultdict(float)
        writer = _Checksums()
        cfg.output.path.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=cfg.output.path) as scratch:
            selected = []
            for i, cycle in enumerate(cycles):
                part = Cycle(cycle.request, cycle.inventory, cycle.mapping[rows])
                part.decode(resources.forcing_bytes_per_cycle, Path(scratch) / str(i))
                selected.append(part)
            info = dict(
                model=req.model,
                cycle=req.cycle.isoformat(),
                network=contract["network"],
                samples=len(rows),
                strips=strips,
                width=width,
                threads=resources.threads,
                hours=req.hours,
                members=len(req.members),
            )
            if publish:
                measured = publish_block(
                    Path(scratch) / "trial",
                    cfg,
                    api.model,
                    selected,
                    block,
                    state,
                    final,
                    resources.threads,
                )
                return {**info, **measured}
            start = perf_counter()
            _write_batch(
                writer,
                cfg,
                api.model,
                selected,
                block,
                0,
                state,
                final,
                resources.threads,
                times,
            )
            elapsed = perf_counter() - start
        hashes = {k: h.hexdigest() for k, h in writer.hashes.items()}
        return dict(
            **info,
            fields=len(hashes),
            elapsed_s=elapsed,
            stages=dict(times),
            bytes=writer.logical_bytes,
            digest=hashlib.sha256(
                json.dumps(hashes, sort_keys=True).encode()
            ).hexdigest(),
            state=hashlib.sha256(memoryview(final).cast("B")).hexdigest(),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--model", choices=["ch1", "ch2"], required=True)
    parser.add_argument("--init-time", type=datetime.fromisoformat, required=True)
    parser.add_argument("--strips", type=int, default=16)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--threads", type=int)
    parser.add_argument("--spatial-workers", type=int)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Write, verify and discard a temporary forecast including a checkpoint",
    )
    args = parser.parse_args()
    overrides = {} if args.threads is None else {"threads": args.threads}
    if args.spatial_workers is not None:
        overrides["spatial_workers"] = args.spatial_workers
    result = trial(
        Forecast(Config.load(args.config, execution=overrides)),
        args.model,
        args.init_time,
        args.strips,
        args.width,
        publish=args.publish,
    )
    print(json.dumps(result, indent=2))
