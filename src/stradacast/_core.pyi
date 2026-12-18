import numpy as np

MODEL_VERSION: str
STATE_VERSION: int

def advance(
    state: np.ndarray,
    forcing: np.ndarray,
    sun: np.ndarray,
    materials: np.ndarray,
    actions: np.ndarray,
    output: np.ndarray,
    dt: int,
    stride: int,
    threads: int,
) -> bool: ...
