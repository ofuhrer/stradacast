"""Versioned CH2 forecast layout. Analysis always retains the full design."""

from .config import Execution
from .grib import Request

# The 16 Balanced labels are ordered by four signs and stirring. Index 15-i
# reverses all five choices. Keep the same pairs at every row and lead.
_ORDER = (0, 5, 3, 6, 1, 4, 2, 7)


def _rotation() -> tuple[tuple[int, ...], ...]:
    groups: list[list[int]] = [[] for _ in range(16)]
    for member in range(21):
        for offset in (0, 2):
            first = _ORDER[(member + offset) % 8]
            groups[first].append(member)
            groups[15 - first].append(member)
    return tuple(tuple(group) for group in groups)


# Draw-major, with ascending native member IDs within each draw. The flat
# order also aligns weather predicates with the simulated road trajectories.
ROTATION = _rotation()
WEATHER_IDS = tuple(m for group in ROTATION for m in group)


def rotating(execution: Execution, request: Request) -> bool:
    return request.model == "ch2" and execution.ch2_sampling == "rotating-4-v1"


def sampling_metadata() -> dict:
    return dict(
        sampling="rotating-4-v1",
        draws_per_member=4,
        weather_by_draw=[list(group) for group in ROTATION],
    )
