"""The fixtures (fixtures/README.md): trained cores and data for the tools. Images are unsigned bytes."""
from pathlib import Path

import numpy as np

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _load(name):
    with np.load(FIXTURES / f"{name}.npz", allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


def _trunk(cores, prefix):
    return [{k: cores[f"{prefix}_conv{i}_{k}"] for k in ("w", "b")} for i in (1, 2)]


def imagery_core():
    """(float trunk, digits head (w, b))."""
    cores = _load("cores")
    return _trunk(cores, "imagery"), (cores["imagery_digits_head_w"], cores["imagery_digits_head_b"])


def sound_core():
    return _trunk(_load("cores"), "sound")


def images():
    return _load("images")


def sound():
    return _load("sound")
