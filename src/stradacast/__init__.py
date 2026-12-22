"""Ensemble road weather forecasts for Switzerland and Liechtenstein."""

from importlib.metadata import version

from . import _core
from .ensemble import Balanced, RoadDriver
from .execution import Forecast
from .state import AnalysisState
from .storage import Result, StorageError

__all__ = [
    "AnalysisState",
    "Balanced",
    "RoadDriver",
    "Forecast",
    "Result",
    "StorageError",
    "__version__",
]

__version__ = version("stradacast")
if (
    getattr(_core, "PACKAGE_VERSION", None) != __version__
    or getattr(_core, "ADAPTIVE_SNOW", None) != 1
):
    raise ImportError(
        "StradaCast Python and native versions differ. Rebuild and reinstall together."
    )
