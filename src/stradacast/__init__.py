"""Ensemble road weather forecasts for Switzerland and Liechtenstein."""

from importlib.metadata import version

from . import _core
from .execution import Forecast
from .storage import Result, StorageError

__all__ = ["Forecast", "Result", "StorageError", "__version__"]

__version__ = version("stradacast")
if getattr(_core, "PACKAGE_VERSION", None) != __version__:
    raise ImportError(
        "StradaCast Python and native versions differ. Rebuild and reinstall together."
    )
