import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from stradacast.config import Config
from stradacast.resources import Resources
from tools.wheel_metadata import normalize


def test_memory_and_workers(monkeypatch):
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 6)

    def plan(limit, threads=None):
        cfg = Config.model_validate(
            dict(
                execution=dict(memory_mib=limit, threads=threads),
                output=dict(block_points=1024),
            )
        )
        return Resources.plan(
            cfg, [cfg.plan("ch2", datetime(2026, 1, 1, tzinfo=UTC))], 10000, 5000000
        )

    assert plan(4096).threads == 6
    assert plan(4096, 2).threads == 2
    assert plan(4096, 12).threads == 6
    assert 0 < plan(512).block_points < plan(4096).block_points
    with pytest.raises(ValueError, match="Infeasible"):
        plan(128)
    cfg = Config.load(Path("examples/national.toml"))
    r = Resources.plan(
        cfg, [cfg.plan("ch2", datetime(2026, 1, 1, tzinfo=UTC))], 1877618, 2 * 1024**3
    )
    assert r.block_points == 1024


def test_local_cargo_references(tmp_path):
    wheel = tmp_path / "test.whl"
    metadata = "x.dist-info/sboms/project.cyclonedx.json"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            metadata,
            '["path+file:///tmp/stradacast#0.1.0-dev.0","path+file:///tmp/project#stradacast@0.1.0-dev.0"]',
        )
        archive.writestr("x.dist-info/RECORD", "")
    normalize(wheel)
    with zipfile.ZipFile(wheel) as archive:
        data = archive.read(metadata)
        assert b"file://" not in data
        assert data.count(b"pkg:cargo/stradacast@0.1.0-dev.0") == 2
        assert metadata.encode() in archive.read("x.dist-info/RECORD")


def test_overlap_reserves_worker_and_memory_budgets(monkeypatch):
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 256)
    cfg = Config.model_validate(
        dict(
            execution=dict(
                threads=256,
                memory_mib=98304,
                forcing_memory_mib=16384,
                overlap_writes=True,
            ),
            output=dict(profile="full", block_points=8192, block_times=24),
        )
    )
    req = cfg.plan("ch2", datetime(2026, 1, 1, tzinfo=UTC))

    def plan(**options):
        return Resources.plan(cfg, [req], 1877618, 2 * 1024**3, **options)

    active = plan()
    assert active.compute_threads == 223 and active.compression_workers == 32
    single = cfg.model_copy(
        update={"execution": cfg.execution.model_copy(update={"ensemble": "single"})}
    )
    assert (
        0
        < active.block_points
        < Resources.plan(single, [req], 1877618, 2 * 1024**3).block_points
        == 8192
    )
    for direct in (plan(native=False), plan(compute_only=True)):
        assert direct.compression_workers == 0
        assert direct.compute_threads == direct.threads == 256
        assert active.bytes_per_point > direct.bytes_per_point
    monkeypatch.setattr("stradacast.resources.available_workers", lambda: 3)
    assert plan().compute_threads == 3 and not plan().compression_workers
