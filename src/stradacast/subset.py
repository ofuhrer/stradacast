"""Road-cell OGD projection for a prepared network. No changes to caller files."""

import errno
import hashlib
import json
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gp
import numpy as np

from .forcing import Inventory
from .geography import grid_map
from .grib import GRID, InputError, Key, Message, Request, checked, extract, scan
from .ogd import checksum


@dataclass(frozen=True)
class Projected(Message):
    """Preserve native grid indices, missing values and packing error metadata."""

    selected: np.ndarray
    buffer: np.ndarray | None = None

    def read(self, indices: np.ndarray | None = None) -> np.ndarray:
        if indices is None:
            raise InputError("A projected message requires native cell indices")
        pos = np.searchsorted(self.selected, indices)
        if np.any(pos >= self.selected.size) or not np.array_equal(
            self.selected[pos], indices
        ):
            raise InputError("Unmapped native cell requested from projected input")
        if self.buffer is not None:
            return self.buffer[self.offset // 8 + pos]
        view = np.memmap(
            self.path,
            mode="r",
            offset=self.offset,
            dtype="<f8",
            shape=(len(self.selected),),
        )
        return np.asarray(view[pos])


@dataclass
class Projection:
    inventory: Inventory
    mapping: np.ndarray
    assets: list[dict]
    projected_bytes: int
    reused: bool = False


def _identity(request: Request, network: str) -> dict:
    # Bump this format if native grid selection or message interpretation changes.
    return dict(
        version=1,
        mapping="land-v1",
        network=network,
        model=request.model,
        cycle=request.cycle.isoformat(),
        hours=request.hours,
        control=request.control,
        advanced=request.advanced,
    )


def _commit(root: Path, identity: dict, subset: Projection) -> None:
    # All files originate in the temporary projection on this same filesystem.
    first = next(iter(subset.inventory.values()))
    stage = first.path.parent / "ready"
    stage.mkdir()
    first.path.rename(stage / "cells.bin")
    np.asarray(subset.mapping, dtype="<i8").tofile(stage / "mapping.bin")
    doc = dict(
        identity=identity,
        assets=subset.assets,
        grid=first.grid,
        cells=first.cells,
        records=[
            [key, m.start, m.error, m.missing] for key, m in subset.inventory.items()
        ],
        hashes={name: checksum(stage / name) for name in ("mapping.bin", "cells.bin")},
    )
    manifest = stage / "inventory.json"
    manifest.write_text(json.dumps(doc, allow_nan=False, separators=(",", ":")))
    (stage / "inventory.sha256").write_text(checksum(manifest))
    try:
        stage.rename(root)
    except OSError as exc:
        # Another caller may have finished first. Verify the winner on read.
        if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
            raise


def _restore(root: Path, identity: dict, request: Request, samples: int) -> Projection:
    manifest = root / "inventory.json"
    error = f"Damaged or incompatible road-cell cache {root.name}. Remove it and retry."
    try:
        if checksum(manifest) != (root / "inventory.sha256").read_text():
            raise InputError(error)
        doc = json.loads(manifest.read_bytes())
        if doc["identity"] != identity or any(
            checksum(root / name) != doc["hashes"][name]
            for name in ("mapping.bin", "cells.bin")
        ):
            raise InputError(error)
        if (root / "mapping.bin").stat().st_size != 8 * samples:
            raise InputError(error)
        mapping = np.fromfile(root / "mapping.bin", dtype="<i8")
        selected = np.unique(mapping)
        target = root / "cells.bin"
        size = target.stat().st_size
        width = len(selected) * 8
        if (
            not len(selected)
            or selected[0] < 0
            or selected[-1] >= doc["cells"]
            or not size
            or size != width * len(doc["records"])
        ):
            raise InputError(error)
        # Reuse one read-only mapping across all leads and members.
        buffer = np.memmap(target, mode="r", dtype="<f8")

        def pairs() -> Iterator[tuple[Key, Message]]:
            for i, (key, start, packing, missing) in enumerate(doc["records"]):
                name, lead, member = key
                yield (
                    (name, lead, member),
                    Projected(
                        target,
                        i * width,
                        doc["grid"],
                        doc["cells"],
                        start,
                        packing,
                        missing,
                        selected,
                        buffer,
                    ),
                )

        return Projection(
            checked(request, pairs()), mapping, doc["assets"], size, reused=True
        )
    except InputError:
        raise
    except (OSError, TypeError, KeyError, ValueError) as exc:
        raise InputError(error) from exc


@contextmanager
def project(
    request: Request,
    points: gp.GeoDataFrame,
    cache: Path,
    root: Path,
    *,
    retain_for: str | None = None,
) -> Generator[Projection, None, None]:
    """Consume GRID first, then discard each temporary asset after extracting road cells."""
    root.mkdir(exist_ok=True, parents=True)
    if retain_for is not None:
        identity = _identity(request, retain_for)
        digest = hashlib.sha256(
            json.dumps(identity, sort_keys=True).encode()
        ).hexdigest()
        bundle = root / f"cells-{digest}"
        if bundle.exists():
            yield _restore(bundle, identity, request, len(points))
            return
    with TemporaryDirectory(dir=root, prefix=".stradacast-") as directory:
        tmp = Path(directory)
        paths = request.download(tmp)
        grid = next(paths)
        constants = list(scan(request, grid))
        expected = {(name, 0, 0) for name in GRID}
        if len(constants) != len(expected) or {key for key, _ in constants} != expected:
            raise InputError("Incomplete or duplicate horizontal constants in GRID")
        if len({(m.grid, m.cells) for _, m in constants}) != 1:
            raise InputError("Incompatible grids in horizontal constants")
        mapping = grid_map(points, dict(constants), cache)
        cells = np.unique(mapping)
        assets: list[dict] = []
        target = tmp / "cells.bin"

        def pairs() -> Iterator[tuple[Key, Message]]:
            def batches():
                yield grid, ((key, m, m.read(cells)) for key, m in constants)
                for path in paths:
                    yield path, extract(request, path, cells)

            with target.open("wb") as out:
                for path, messages in batches():
                    if path.parent != tmp:
                        raise InputError("Expected temporary OGD asset")
                    assets.append(
                        dict(
                            file=path.name,
                            sha256=checksum(path),
                            bytes=path.stat().st_size,
                        )
                    )
                    for key, m, values in messages:
                        offset = out.tell()
                        values = np.asarray(values, dtype="<f8")
                        if values.shape != cells.shape:
                            raise InputError(f"Invalid native cell count for {key}")
                        out.write(values.tobytes())
                        yield (
                            key,
                            Projected(
                                target,
                                offset,
                                m.grid,
                                m.cells,
                                m.start,
                                m.error,
                                m.missing,
                                cells,
                            ),
                        )
                    path.unlink()
                    path.with_suffix(".sha256").unlink(missing_ok=True)

        inventory = checked(request, pairs())
        result = Projection(inventory, mapping, assets, target.stat().st_size)
        if retain_for is not None:
            _commit(bundle, identity, result)
            result = _restore(bundle, identity, request, len(points))
            result.reused = False
        yield result
