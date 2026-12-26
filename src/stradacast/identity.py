"""Path-free provenance for the installed scientific runtime."""

from functools import cache
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from . import _core
from .ogd import checksum


@cache
def build_id() -> str:
    """Identify the actual Python and native code even in untagged builds."""
    digest = sha256(version("stradacast").encode())
    for path in [*sorted(Path(__file__).parent.glob("*.py")), Path(_core.__file__)]:
        digest.update(path.name.encode() + bytes.fromhex(checksum(path)))
    return digest.hexdigest()
