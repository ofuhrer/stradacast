"""Compare lossless Zarr writers on whole spatial blocks of an existing forecast."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

import numpy as np
import zarr

from stradacast.config import Output
from stradacast.ogd import checksum
from stradacast.storage import Result, Writer, current


def trial(
    run: Path, scratch: Path, blocks: int = 2, workers: int | None = None
) -> dict:
    """Measure array writes only, alternating order between blocks."""
    src = Result(current(run) if (run / "CURRENT").exists() else run)
    meta = src.metadata
    size = meta["resources"]["block_points"]
    times = meta["config"]["output"]["block_times"]
    n = min(meta["samples"], blocks * size)
    if blocks < 1 or (blocks - 1) * size >= n:
        raise ValueError("Require at least one block and no more than the source has")
    modes: tuple[Literal["gzip", "zstd"], ...] = ("gzip", "zstd")
    if workers is not None and not 1 <= workers <= 32:
        raise ValueError("Choose 1 to 32 workers for the parallel comparison")
    report = {}
    with TemporaryDirectory(dir=scratch) as tmp:
        writers = {}
        for mode in modes:
            opts = Output(
                checkpoint=False,
                block_points=size,
                block_times=times,
                compression=mode,
            )
            for limit in [None, workers] if workers is not None else [None]:
                label = mode if limit is None else f"{mode}-parallel"
                target = Path(tmp) / label
                target.mkdir()
                writers[label] = Writer(target, n, opts, workers=limit)
        elapsed = {label: [0.0] * blocks for label in writers}
        reference = {}
        for i, start in enumerate(range(0, n, size)):
            for group in meta["groups"]:
                with src.open(group) as data:
                    batch = data.isel(sample=slice(start, start + size)).load()
                for name, arr in batch.data_vars.items():
                    reference.setdefault(f"{group}/{name}", hashlib.sha256()).update(
                        np.ascontiguousarray(arr.values)
                    )
                for label in list(writers)[:: 1 if i % 2 == 0 else -1]:
                    began = perf_counter()
                    writers[label].write(group, start, batch)
                    elapsed[label][i] += perf_counter() - began
                del batch
        for label, writer in writers.items():
            writer.finish(dict(stage_seconds={}, processing_seconds=0))
            target = writer.path
            readback = Result(target).metadata
            files = target / "SHA256SUMS"
            if checksum(files) != readback["checksums_digest"]:
                raise ValueError("Damaged checksum listing")
            count = total = 0
            for line in files.read_text().splitlines():
                expected, relative = line.split("  ", 1)
                path = target / relative
                if checksum(path) != expected:
                    raise ValueError(f"Checksum mismatch in {relative}")
                count += 1
                total += path.stat().st_size
            if count != sum(p.is_file() for p in target.rglob("*")) - 2:
                raise ValueError("Incomplete file listing")
            for key, expected_hash in reference.items():
                array = zarr.open_array(str(target / key), mode="r")
                if array.compressors[0].to_dict()["name"] != writer.options.compression:
                    raise ValueError(f"Unexpected compression for {key}")
                actual = hashlib.sha256()
                for start in range(0, n, size):
                    actual.update(np.ascontiguousarray(array[start : start + size]))
                if actual.digest() != expected_hash.digest():
                    raise ValueError(f"Value mismatch in {key}")
            report[label] = dict(
                write_s=elapsed[label],
                finish_s=readback["stage_seconds"]["integrity"],
                listed_bytes=total,
                listed_files=count,
            )
    return dict(
        source_digest=meta["checksums_digest"],
        model=meta["model"],
        network=meta["network_version"],
        samples=n,
        workers=workers,
        block_points=size,
        block_times=times,
        fields=len(reference),
        decoded_fields_sha256=hashlib.sha256(
            json.dumps(
                {key: value.hexdigest() for key, value in reference.items()},
                sort_keys=True,
            ).encode()
        ).hexdigest(),
        results=report,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--blocks", type=int, default=2)
    parser.add_argument("--workers", type=int)
    args = parser.parse_args()
    print(
        json.dumps(trial(args.run, args.scratch, args.blocks, args.workers), indent=2)
    )
