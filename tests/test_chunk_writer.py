"""Cross-check the complete-chunk encoder with the standard Zarr assignment path."""

from pathlib import Path

import numpy as np
import pytest
import xarray as xr
import zarr

from stradacast.config import Output
from stradacast.ogd import checksum
from stradacast.storage import Result, StorageError, Writer, current, publication


def fields():
    # Time is not the last axis. Float64 values are strided, with signed
    # zero, missing values, and a chunk filled entirely with NaNs.
    t = np.arange(7 * 3 * 5, dtype=float).reshape(7, 3, 5).transpose(0, 2, 1) / 7.1
    t[0, 1, 1] = -0.0
    t[:3, 2:4] = np.nan
    t[-1, -1, 1] = np.nan
    return xr.Dataset(
        {
            "temperature": (("sample", "time", "member"), t),
            "state": (("sample", "time"), np.arange(35, dtype="u1").reshape(7, 5)),
            "quality": ("sample", np.arange(7, dtype="i4")),
            "empty": ("sample", np.zeros(7, dtype="u2")),
            "flag": ("sample", np.arange(7) % 2 == 0),
        },
        coords={"time": np.arange(5).astype("datetime64[h]")},
    )


@pytest.mark.parametrize("mode", ["gzip", "zstd"])
@pytest.mark.parametrize("sizes", [(3, 3, 1), (3, 1, 3)])
def test_parallel_and_reference_chunks(tmp_path, mode, sizes):
    source = fields()
    opts = Output(block_points=3, block_times=2, compression=mode, checkpoint=False)
    paths = []
    for workers in (None, 1, 4):
        root = tmp_path / str(workers)
        root.mkdir()
        writer = Writer(root, 7, opts, workers=workers)
        start = 0
        for count in sizes:
            writer.write("road", start, source.isel(sample=slice(start, start + count)))
            start += count
        writer.finish(dict(processing_seconds=0, stage_seconds={}))
        checks = root / "SHA256SUMS"
        assert checksum(checks) == Result(root).verify()["checksums_digest"]
        files = {
            p.relative_to(root).as_posix(): checksum(p)
            for p in root.rglob("*")
            if p.is_file() and p.name not in {"SHA256SUMS", "manifest.json"}
        }
        listed = [line.split("  ", 1) for line in checks.read_text().splitlines()]
        assert len(listed) == len(files)
        assert {name: digest for digest, name in listed} == files
        assert not any(k.startswith("road/empty/c/") for k in files)
        paths.append(root)
    reference = zarr.open_group(str(paths[0] / "road"), mode="r")
    for other in paths[1:]:
        result = zarr.open_group(str(other / "road"), mode="r")
        for key in source.data_vars:
            a, b = reference[key], result[key]
            assert a.metadata.to_dict() == b.metadata.to_dict()
            assert a[:].tobytes() == b[:].tobytes()


def test_writer_rejects_shape_change(tmp_path):
    source = fields()
    writer = Writer(tmp_path, 6, Output(block_points=3), workers=2)
    writer.write("road", 0, source.isel(sample=slice(0, 3)))
    with pytest.raises(StorageError, match="field layout"):
        writer.write("road", 3, source.isel(sample=slice(3, 6), member=slice(0, 1)))


def test_parallel_write_failure_aborts_publication(tmp_path, monkeypatch):
    old = "a" * 32
    (tmp_path / "CURRENT").write_text(old)
    original = Path.open

    def fail_chunk(path, mode="r", *args, **kwargs):
        if mode == "xb" and "state" in path.parts:
            raise OSError("test write failure")
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_chunk)
    with (
        pytest.raises(OSError, match="test write failure"),
        publication(tmp_path, "b" * 32, 0) as stage,
    ):
        Writer(stage, 7, Output(block_points=7, block_times=2), workers=3).write(
            "road", 0, fields()
        )
    assert current(tmp_path) == tmp_path / old
    assert list(tmp_path.iterdir()) == [tmp_path / "CURRENT"]


def test_timestamped_coordinate_writes_are_reproducible(tmp_path):
    import asyncio
    import gzip

    from zarr.core.buffer import default_buffer_prototype

    from stradacast.storage import _ChunkStore

    store = _ChunkStore(tmp_path)
    key = "sample/c/0"
    raw = np.arange(13, dtype="<i8").tobytes()
    written = []
    for timestamp in (123, 981234567):
        original = gzip.compress(raw, compresslevel=1, mtime=timestamp)
        payload = default_buffer_prototype().buffer.from_bytes(original)
        asyncio.run(store.set(key, payload))
        data = (tmp_path / key).read_bytes()
        assert payload.to_bytes() == original
        assert store.pending[key] == checksum(tmp_path / key)
        assert data[:4] == original[:4] and data[8:] == original[8:]
        assert data[4:8] == bytes(4) and gzip.decompress(data) == raw
        written.append(data)
    assert written[0] == written[1]


@pytest.mark.parametrize("mode", ["gzip", "zstd"])
@pytest.mark.parametrize("workers", [None, 3])
def test_join_sections_at_chunk_boundaries(tmp_path, mode, workers):
    # Sample and time padding, non-contiguous fields and all-fill chunks.
    source = fields()
    opts = Output(block_points=4, block_times=2, compression=mode, checkpoint=False)
    results = []
    for split in (False, True):
        path = tmp_path / str(split)
        path.mkdir()
        writer = Writer(path, 7, opts, workers=workers)
        for start, end in [(0, 4), (4, 7)]:
            block = source.isel(sample=slice(start, end))
            if split:
                writer.write_sections(
                    "road",
                    start,
                    (block.isel(sample=slice(0, 1)), block.isel(sample=slice(1, None))),
                )
            else:
                writer.write("road", start, block)
        writer.finish(dict(processing_seconds=0, stage_seconds={}))
        results.append(
            {
                p.relative_to(path): checksum(p)
                for p in path.rglob("*")
                if p.is_file() and p.name != "manifest.json"
            }
        )
    assert results[0] == results[1]
