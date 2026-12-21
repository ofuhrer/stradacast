import numpy as np

PACKAGE_VERSION: str
MODEL_VERSION: str
STATE_VERSION: int

def advance_fields(
    state: np.ndarray,
    forcing: np.ndarray,
    sun: np.ndarray,
    materials: np.ndarray,
    actions: np.ndarray,
    output: np.ndarray,
    dt: int,
    stride: int,
    threads: int,
    reuse: np.ndarray | None = None,
    winter: bool = False,
) -> bool: ...
