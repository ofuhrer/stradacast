"""Interpret native ICON snowfall-limit diagnostics before horizontal interpolation."""

from enum import IntEnum

import numpy as np


class SnowLimit(IntEnum):
    RESOLVED = 0
    LIKELY_BELOW_TERRAIN = 1
    UNRESOLVED = 2
    BELOW_LOWEST_LEVEL = 3


def classify_limit(
    limit: np.ndarray,
    latitude: np.ndarray,
    longitude: np.ndarray,
    max_wet_bulb: np.ndarray | None = None,
) -> np.ndarray:
    """Flag the native mask without imputing an elevation or forcing precipitation phase."""
    local = (
        (latitude >= 45.7)
        & (latitude <= 47.9)
        & (longitude >= 5.8)
        & (longitude <= 10.7)
    )
    masked = np.where(local, SnowLimit.LIKELY_BELOW_TERRAIN, SnowLimit.UNRESOLVED)
    if max_wet_bulb is not None:
        masked = np.where(
            max_wet_bulb < 1.3, SnowLimit.BELOW_LOWEST_LEVEL, SnowLimit.UNRESOLVED
        )
    return np.where(np.isfinite(limit), SnowLimit.RESOLVED, masked).astype(np.uint8)


def wet_bulb(t: np.ndarray, p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Egger/Joss approximation matching ICON's 1.3 °C diagnostic, inputs K, Pa, kg/kg."""
    e = np.maximum(q, 1e-10) * p * 0.01 / (0.622 + 0.378 * np.maximum(q, 1e-10))
    u = np.log10(e) - 0.78588481
    td = (33.45 * u - 2066.92605) / (u - 7.567) - 273.15
    d = t - 273.15 - td
    z = td + 0.5 * d * (0.6 - td / 70)
    return td + d / (1 + 64000 * np.exp(11.564 * z / (174.2 + z)) / p)
