"""Ensemble road weather forecasts for Switzerland and Liechtenstein."""

from importlib.metadata import version

from . import _core
from .calibration import TemperatureCalibration
from .config import Config, ObservationOptions
from .ensemble import Balanced, BalancedV2, RoadDriver
from .example import example
from .execution import Forecast
from .labelled import example_weather, labelled_weather
from .observations import Installation, Reading, RoadObservations
from .state import AnalysisState
from .storage import Result, StorageError

__all__ = [
    "AnalysisState",
    "TemperatureCalibration",
    "Balanced",
    "BalancedV2",
    "RoadDriver",
    "Config",
    "Forecast",
    "ObservationOptions",
    "RoadObservations",
    "Installation",
    "Reading",
    "example",
    "example_weather",
    "labelled_weather",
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
