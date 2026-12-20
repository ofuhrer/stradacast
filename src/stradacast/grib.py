"""MeteoSwiss ICON-CH2/1 native-grid GRIB2 inventory and bounded decoding."""

from collections.abc import Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import eccodes as ec
import numpy as np

from .ogd import fetch

# discipline, category, parameter, first fixed surface code, physical level
FIELDS = {
    (0, 0, 0, 103, 2): "T_2M",
    (0, 0, 6, 103, 2): "TD_2M",
    (0, 2, 2, 103, 10): "U_10M",
    (0, 2, 3, 103, 10): "V_10M",
    (0, 3, 0, 1, 0): "PS",
    (0, 0, 0, 1, 0): "T_G",
    (0, 6, 1, 1, 0): "CLCT",
    (0, 19, 0, 1, 0): "VIS",
    (0, 1, 204, 4, 0): "SNOWLMT",
    (0, 2, 22, 103, 10): "VMAX_10M",
    (0, 4, 7, 1, 0): "ASOD_S",
    (0, 4, 198, 1, 0): "ASWDIR_S",
    (0, 4, 199, 1, 0): "ASWDIFD_S",
    (0, 5, 3, 1, 0): "ATHD_S",
    (0, 1, 52, 1, 0): "TOT_PREC",
    (0, 1, 77, 1, 0): "RAIN_GSP",
    (0, 1, 56, 1, 0): "SNOW_GSP",
    (0, 1, 75, 1, 0): "GRAU_GSP",
    (0, 191, 1, 1, 0): "CLAT",
    (0, 191, 2, 1, 0): "CLON",
    (0, 3, 6, 1, 0): "HSURF",
    (2, 0, 0, 1, 0): "FR_LAND",
}
GRID = ("CLAT", "CLON", "HSURF", "FR_LAND")
MEANS = ("ASOD_S", "ASWDIR_S", "ASWDIFD_S", "ATHD_S")
SUMS = ("TOT_PREC", "RAIN_GSP", "SNOW_GSP", "GRAU_GSP")
GUST = "VMAX_10M"
INTERVAL = (*MEANS, *SUMS, GUST)
INSTANT = tuple(f for f in FIELDS.values() if f not in GRID + INTERVAL)
MODELS = {"ch1": (141, 11, 33), "ch2": (142, 21, 120)}
Key = tuple[str, int, int]
PROFILES = {(0, 0, 0): "T", (0, 1, 0): "QV", (0, 3, 0): "P", (0, 3, 6): "HHL"}
N_LEVELS = 80


class InputError(ValueError):
    """The requested meteorological inventory is incomplete or incompatible."""


@dataclass(frozen=True)
class Request:
    model: str
    cycle: datetime
    hours: int
    control: bool = False
    advanced: bool = False

    def __post_init__(self) -> None:
        if self.model not in MODELS or not 1 <= self.hours <= MODELS[self.model][2]:
            raise InputError("Unsupported product or lead range.")
        if (
            self.cycle.utcoffset() != timedelta(0)
            or self.cycle.minute
            or self.cycle.second
            or self.cycle.microsecond
        ):
            raise InputError("Initialization requires an exact UTC hour.")

    @property
    def members(self) -> range:
        return range(1 if self.control else MODELS[self.model][1])

    def fields(self) -> Iterator[tuple[str, int]]:
        for h in range(1, self.hours + 1):
            for f in INSTANT + INTERVAL:
                yield f, h

    def download(self, root: Path) -> Iterator[Path]:
        yield fetch(root, self.model, self.cycle, "GRID")
        if self.advanced:
            yield fetch(root, self.model, self.cycle, "HHL")
            for h in range(1, self.hours + 1):
                for profile in ("T", "QV", "P"):
                    for eps in [False] if self.control else [False, True]:
                        yield fetch(root, self.model, self.cycle, profile, h, eps)
        for field, h in self.fields():
            for eps in [False] if self.control else [False, True]:
                yield fetch(root, self.model, self.cycle, field, h, eps)


@contextmanager
def _handle(path: Path, offset: int) -> Generator[int, None, None]:
    with path.open("rb") as stream:
        stream.seek(offset)
        g = ec.codes_grib_new_from_file(stream)
        if g is None or ec.codes_get_message_offset(g) != offset:
            if g is not None:
                ec.codes_release(g)
            raise InputError(
                f"Changed GRIB file {path.name} at {offset}. Re-index the directory."
            )
        try:
            yield g
        finally:
            ec.codes_release(g)


@dataclass(frozen=True)
class Message:
    path: Path
    offset: int
    grid: str
    cells: int
    start: int
    error: float
    missing: int

    def read(self, indices: np.ndarray | None = None) -> np.ndarray:
        with _handle(self.path, self.offset) as g:
            return _values(g, self, indices)


def _values(g: int, message: Message, indices: np.ndarray | None) -> np.ndarray:
    if indices is not None and (
        np.any(indices < 0) or np.any(indices >= message.cells)
    ):
        raise InputError("Grid index out of bounds. Rebuild the geographic mapping.")
    if indices is None or len(indices) > message.cells // 10:
        values = ec.codes_get_values(g)
        if indices is not None:
            values = values[indices]
    else:
        values = ec.codes_get_double_elements(g, "values", indices.tolist())
    values = np.asarray(values)
    if message.missing:
        values[values == ec.codes_get(g, "missingValue")] = np.nan
    return values


def _message(g: int, path: Path, request: Request) -> tuple[Key, Message] | None:
    def num(k: str) -> int:
        return ec.codes_get_long(g, k)

    if (
        num("edition") != 2
        or num("centre") != 215
        or num("generatingProcessIdentifier") != MODELS[request.model][0]
    ):
        return None
    if num("scaleFactorOfFirstFixedSurface") != 0:
        return None
    code = tuple(
        num(k)
        for k in (
            "discipline",
            "parameterCategory",
            "parameterNumber",
            "typeOfFirstFixedSurface",
            "scaledValueOfFirstFixedSurface",
        )
    )
    field = FIELDS.get(code)
    if code[3] == 150 and request.advanced:
        profile = PROFILES.get(code[:3])
        if profile:
            level = code[4]
            if not 1 <= level <= N_LEVELS + int(profile == "HHL"):
                raise InputError("Unexpected vertical level")
            if profile != "HHL" and num("scaledValueOfSecondFixedSurface") != level + 1:
                raise InputError("Unexpected layer bounds")
            field = f"{profile}:{level}"
    if field is None:
        return None
    if field in GRID or field.startswith("HHL:"):
        # Static files are published independently of the requested cycle.
        # Both zero minutes and zero hours occur in valid GRIB streams.
        if (
            num("startStep") != 0
            or num("endStep") != 0
            or ec.codes_get(g, "stepType") != "instant"
            or (
                ec.codes_is_defined(g, "perturbationNumber")
                and num("perturbationNumber") != 0
            )
        ):
            raise InputError(f"Expected a static, unperturbed {field} at lead zero")
        start = lead = member = 0
    else:
        if (num("dataDate"), num("hour"), num("minute")) != (
            int(request.cycle.strftime("%Y%m%d")),
            request.cycle.hour,
            0,
        ):
            return None
        start, lead = num("startStep"), num("endStep")
        if not 1 <= lead <= request.hours:
            return None
        member = num("perturbationNumber")
        if request.control and member:
            return None
        expected = (
            "avg"
            if field in MEANS
            else "accum"
            if field in SUMS
            else "max"
            if field == GUST
            else "instant"
        )
        bounds = (
            (lead - 1,)
            if field == GUST
            else (0, lead - 1)
            if field in INTERVAL
            else (lead,)
        )
        if (
            num("second") != 0
            or ec.codes_get(g, "stepType") != expected
            or start not in bounds
            or num("stepUnits") != 1
            or member not in request.members
        ):
            raise InputError(
                f"{request.model} {request.cycle} {field} +{lead} member {member}: invalid time support or identity."
            )
    missing = num("numberOfMissing")
    if missing and field != "SNOWLMT":
        raise InputError(
            f"Missing cells in {field} +{lead} member {member}. Check source."
        )
    if ec.codes_get(g, "gridType") != "unstructured_grid":
        raise InputError("Require native ICON unstructured grid.")
    return (field, lead, member), Message(
        path,
        ec.codes_get_message_offset(g),
        ec.codes_get(g, "uuidOfHGrid"),
        num("numberOfDataPoints"),
        start,
        float(ec.codes_get(g, "packingError")),
        missing,
    )


def files(root: Path, pattern: str = "**/*") -> Iterator[Path]:
    """Find GRIB streams by content, even if names have changed."""
    for p in sorted(root.glob(pattern)):
        if p.is_file() and not any(
            part.startswith(".stradacast-") for part in p.relative_to(root).parts
        ):
            with p.open("rb") as stream:
                if stream.read(4) == b"GRIB":
                    yield p


def scan(request: Request, path: Path) -> Iterator[tuple[Key, Message]]:
    """Index the asset without unpacking any data."""
    for key, message, _ in _scan(request, path, None):
        yield key, message


def extract(
    request: Request, path: Path, indices: np.ndarray
) -> Iterator[tuple[Key, Message, np.ndarray]]:
    """Unpack a validated field while its GRIB handle is still open."""
    for key, message, values in _scan(request, path, indices):
        assert values is not None
        yield key, message, values


def _scan(
    request: Request, path: Path, indices: np.ndarray | None
) -> Iterator[tuple[Key, Message, np.ndarray | None]]:
    with path.open("rb") as stream:
        size = path.stat().st_size
        while stream.tell() < size:
            offset = stream.tell()
            g = ec.codes_grib_new_from_file(stream)
            if g is None:
                raise InputError(f"Truncated GRIB in {path.name} at {offset}")
            try:
                if ec.codes_get_message_offset(g) != offset:
                    raise InputError(f"Unexpected data in {path.name} at {offset}")
                pair = _message(g, path, request)
                if pair is None:
                    continue
                key, message = pair
                values = None if indices is None else _values(g, message, indices)
            finally:
                ec.codes_release(g)
            yield key, message, values


def index(request: Request, paths: Iterable[Path]) -> dict[Key, Message]:
    def unique_constants() -> Iterator[tuple[Key, Message]]:
        seen: dict[Key, Message] = {}
        for path in paths:
            for key, message in scan(request, path):
                if key[0] in GRID or key[0].startswith("HHL:"):
                    first = seen.setdefault(key, message)
                    if first.path != message.path:
                        # Full caches can contain one copy per history cycle.
                        # Only identical static GRIB bytes may be shared.
                        with (
                            _handle(first.path, first.offset) as a,
                            _handle(path, message.offset) as b,
                        ):
                            if ec.codes_get_message(a) == ec.codes_get_message(b):
                                continue
                yield key, message

    return checked(request, unique_constants())


def checked(
    request: Request, pairs: Iterable[tuple[Key, Message]]
) -> dict[Key, Message]:
    """Enforce one inventory contract for whole files and spatial projections."""
    result: dict[Key, Message] = {}
    grids = set()
    for key, message in pairs:
        if key in result:
            raise InputError(
                f"Duplicate {key} for {request.model} {request.cycle}. Narrow the file pattern."
            )
        grids.add((message.grid, message.cells))
        if len(grids) > 1:
            raise InputError(
                f"Incompatible grid at {key}. Supply matching horizontal constants."
            )
        result[key] = message
    required = [(f, 0, 0) for f in GRID] + [
        (f, h, m) for f, h in request.fields() for m in request.members
    ]
    if request.advanced:
        required.extend((f"HHL:{k}", 0, 0) for k in range(1, N_LEVELS + 2))
        required.extend(
            (f"{f}:{k}", h, m)
            for f in ("T", "P", "QV")
            for k in range(1, N_LEVELS + 1)
            for h in range(1, request.hours + 1)
            for m in request.members
        )
    for key in required:
        if key not in result:
            raise InputError(
                f"{request.model} {request.cycle} missing {key[0]} +{key[1]} member {key[2]}. Supply complete GRIB inputs."
            )
    return result


def interval(
    messages: dict[Key, Message],
    field: str,
    h: int,
    m: int,
    indices: np.ndarray | None = None,
    *,
    _previous: dict[Key, np.ndarray] | None = None,
) -> tuple[np.ndarray, float]:
    """Return the interval and its worst-case propagated packing error.

    The sequential decoder owns a rolling buffer for one inventory and cell
    selection. Retain raw cumulative values, never corrected interval amounts.
    """
    now = messages[field, h, m]
    x, err = now.read(indices), now.error
    cumulative = now.start == 0 and field in MEANS + SUMS
    last = None
    if _previous is not None:
        last = _previous.pop((field, h - 1, m), None)
        if cumulative:
            _previous[field, h, m] = x
    if h > 1 and cumulative:
        prior = messages[field, h - 1, m]
        if prior.start != 0:
            raise InputError(f"Inconsistent aggregation for {field} at +{h}")
        a, b = (h, h - 1) if field in MEANS else (1, 1)
        if last is None:
            last = prior.read(indices)
        x, err = a * x - b * last, a * err + b * prior.error
    return x, err
