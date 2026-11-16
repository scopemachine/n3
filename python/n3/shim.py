"""Shims: small translators from one port code into another's, fitted on unlabelled anchors both sides have seen
(E2c). They work on standardised port values and are fitted by ridge regression pulled toward the identity; the
ridge strength is cross-validated on the anchors.

  affine        per-unit scale and offset on both ports (504 numbers): after a node adapts, with 5 anchors.
                On a device it is a sender table (shim_table); nothing else changes.
  shared+wide   one 24 × 24 channel map (+ bias) shared by the 9 columnar positions and a full 36 × 36 map on the
                wide-field port (1,932 numbers): for a newcomer, with 20 anchors. Host side only for now.
"""
from dataclasses import dataclass

import numpy as np

from n3.quant import round_half_away
from n3.receiver import SenderTable

RIDGE_GRID = (0.01, 0.1, 1.0, 10.0, 100.0)
KINDS = ("affine", "shared+wide")
_CHANNELS, _TABLE_ONE = 24, 1024


def _fit_affine(x, y, lam):
    """Per unit y ≈ a x + b, pulled toward a = 1, b = 0. Returns (a, b)."""
    n = len(x)
    sxx, sx, sxy, sy = (x * x).sum(0) + lam, x.sum(0), (x * y).sum(0) + lam, y.sum(0)
    det = sxx * (n + lam) - sx * sx
    return (sxy * (n + lam) - sx * sy) / det, (sxx * sy - sx * sxy) / det


def _fit_full(x, y, lam):
    """W (d + 1, d) minimising ||y − [x 1] W||² + lam ||W − [I; 0]||²."""
    d = x.shape[1]
    xa = np.hstack([x, np.ones((len(x), 1))])
    prior = np.vstack([np.eye(d), np.zeros((1, d))])
    return np.linalg.solve(xa.T @ xa + lam * np.eye(d + 1), xa.T @ y + lam * prior)


def _fit_shared(x, y, lam):
    return _fit_full(x.reshape(-1, _CHANNELS), y.reshape(-1, _CHANNELS), lam)


def _apply(kind, params, z):
    if kind == "affine":
        return z * params[0] + params[1]
    if kind == "shared":
        return (z.reshape(-1, _CHANNELS) @ params[:-1] + params[-1]).reshape(len(z), -1)
    return z @ params[:-1] + params[-1]


_FITS = {"affine": _fit_affine, "shared": _fit_shared, "full": _fit_full}


def _cross_validated(kind, x, y):
    """The fit with the ridge strength that reconstructs held-out anchors best (the strongest with one anchor)."""
    fit, n = _FITS[kind], len(x)
    if n < 2:
        return fit(x, y, max(RIDGE_GRID))
    folds = np.array_split(np.random.default_rng(0).permutation(n), min(5, n))

    def error(lam):
        return sum(float(((_apply(kind, fit(np.delete(x, held, 0), np.delete(y, held, 0), lam), x[held]) - y[held]) ** 2).sum())
                   for held in folds)
    return fit(x, y, min(RIDGE_GRID, key=error))


@dataclass(frozen=True)
class Shim:
    kind: str
    columnar: object
    wide: object

    def __call__(self, columnar, wide):
        col_kind, wide_kind = _PARTS[self.kind]
        return _apply(col_kind, self.columnar, columnar), _apply(wide_kind, self.wide, wide)


_PARTS = {"affine": ("affine", "affine"), "shared+wide": ("shared", "full")}


def fit_shim(kind, new, old):
    """new, old: (columnar, wide) standardised port values of the same anchors, as the new and the old code give
    them. Returns a Shim that turns new values into old ones."""
    if kind not in _PARTS:
        raise ValueError(f"unknown shim {kind!r}; use one of {KINDS}")
    col_kind, wide_kind = _PARTS[kind]
    return Shim(kind, _cross_validated(col_kind, new[0], old[0]), _cross_validated(wide_kind, new[1], old[1]))


def shim_table(table, shim):
    """A sender's table with an affine shim folded in: receivers standardise and translate in one step."""
    if shim.kind != "affine":
        raise ValueError("only an affine shim folds into a sender table")
    a = np.concatenate([shim.columnar[0], shim.wide[0]])
    b = np.concatenate([shim.columnar[1], shim.wide[1]])
    return SenderTable(table.sender_id, table.group,
                       np.clip(round_half_away(a * table.gain), 0, 2 ** 16 - 1).astype(np.uint16),
                       np.clip(round_half_away(a * table.offset + _TABLE_ONE * b), -2 ** 15, 2 ** 15 - 1).astype(np.int16))
