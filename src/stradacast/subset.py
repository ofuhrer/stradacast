"""Transient OGD projection for a prepared network. No changes to caller files."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gp
import numpy as np

from .forcing import Inventory
from .geography import grid_map
from .grib import GRID, InputError, Key, Message, Request, checked, scan
from .ogd import checksum


@dataclass(frozen=True)
class Projected(Message):
    """Preserve native grid indices, missing values and packing error metadata."""

    selected: np.ndarray

    def read(self, indices: np.ndarray | None = None) -> np.ndarray:
        if indices is None:
            raise InputError("A projected message requires native cell indices")
        pos = np.searchsorted(self.selected, indices)
        if np.any(pos >= self.selected.size) or not np.array_equal(
            self.selected[pos], indices
        ):
            raise InputError("Unmapped native cell requested from projected input")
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


@contextmanager
def project(
    request: Request, points: gp.GeoDataFrame, cache: Path, root: Path
) -> Generator[Projection, None, None]:
    """Consume GRID first, then discard each temporary asset after extracting road cells."""
    root.mkdir(exist_ok=True, parents=True)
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
                yield grid, iter(constants)
                for path in paths:
                    yield path, scan(request, path)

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
                    for key, m in messages:
                        offset = out.tell()
                        values = np.asarray(m.read(cells), dtype="<f8")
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
        yield Projection(inventory, mapping, assets, target.stat().st_size)
