"""What a node watches about itself (spec/arithmetic.md, section 12): the novelty of its own messages, its
deviation from its peers, and its distance to its cross-modal partner in a projection learnt from co-occurrence.
Fitting is host side, on standardised messages from the integer pipeline (z / 64, as floats)."""
from dataclasses import dataclass

import numpy as np

from n3.quant import mbqm, quantize_multiplier, round_half_away
from n3.receiver import Z_ONE

NOVELTY_DIMS, CCA_DIMS, CCA_REG = 10, 10, 1e-3
_BASIS_ONE, _RESIDUAL_LIMIT, _PROJECTED_LIMIT, _PROJECTED_ONE = 127, 2047, 8191, 256


# --- novelty -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Novelty:
    mean: np.ndarray        # int16 (units,)
    basis: np.ndarray       # int8 (directions, units), in 1/127


def fit_novelty(z, k=NOVELTY_DIMS):
    """The k main directions of a node's usual messages z (n, units), in standard deviations."""
    mu = z.mean(0)
    _, _, vt = np.linalg.svd(z - mu, full_matrices=False)
    return Novelty(round_half_away(Z_ONE * mu).astype(np.int16), round_half_away(_BASIS_ONE * vt[:k]).astype(np.int8))


def novelty(fitted, z):
    """Energy of z (units,) outside the usual directions."""
    basis = fitted.basis.astype(np.int64)
    c = np.asarray(z, np.int64) - fitted.mean
    p = (basis @ c + 64) >> 7
    r = (p @ basis + 64) >> 7
    return int((np.clip(c - r, -_RESIDUAL_LIMIT, _RESIDUAL_LIMIT) ** 2).sum())


# --- cross-modal projection ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Projection:
    mean: np.ndarray        # int16 (units,)
    matrix: np.ndarray      # int8 (units, dimensions)
    mult: int
    shift: int


def _inv_sqrt(c):
    values, vectors = np.linalg.eigh(c)
    return vectors @ np.diag(1.0 / np.sqrt(np.maximum(values, 1e-12))) @ vectors.T


def cca(a, b, k=CCA_DIMS, reg=CCA_REG):
    """Canonical correlation analysis with ridge-regularised covariances (reg × mean variance), from co-occurring
    messages a (n, da) and b (n, db), no labels. Returns ((Pa, mean a), (Pb, mean b), the k correlations)."""
    ma, mb = a.mean(0), b.mean(0)
    ac, bc = a - ma, b - mb

    def whitener(x):
        c = x.T @ x / len(x)
        return _inv_sqrt(c + reg * np.trace(c) / len(c) * np.eye(len(c)))
    wa, wb = whitener(ac), whitener(bc)
    u, s, vt = np.linalg.svd(wa @ (ac.T @ bc / len(a)) @ wb)
    return (wa @ u[:, :k], ma), (wb @ vt[:k].T, mb), s[:k]


def quantise_projection(matrix, mean):
    """A float projection of z in standard deviations -> the integer projection of z in 1/64."""
    scale = np.abs(matrix).max() / 127.0
    return Projection(round_half_away(Z_ONE * mean).astype(np.int16), round_half_away(matrix / scale).astype(np.int8),
                      *quantize_multiplier(float(_PROJECTED_ONE * scale / Z_ONE)))


def fit_projections(z_own, z_partner, k=CCA_DIMS, reg=CCA_REG):
    """(own side, partner side) integer projections from co-occurring standardised messages."""
    own, partner, _ = cca(z_own, z_partner, k, reg)
    return quantise_projection(*own), quantise_projection(*partner)


def project(projection, z):
    acc = (np.asarray(z, np.int64) - projection.mean) @ projection.matrix.astype(np.int64)
    return np.clip(mbqm(acc, projection.mult, projection.shift), -_PROJECTED_LIMIT, _PROJECTED_LIMIT)


# --- input check (section 12b) -------------------------------------------------------------------------------------

_FNV_OFFSET, _FNV_PRIME = 2166136261, 16777619


def input_hash(x_u8):
    """FNV-1a (32 bits) over the input's bytes in their stored order: a frame that repeats exactly has the same h."""
    h = _FNV_OFFSET
    for b in np.ascontiguousarray(x_u8, np.uint8).tobytes():
        h = ((h ^ b) * _FNV_PRIME) & 0xFFFFFFFF
    return h


def squared_distance(a, b):
    return int(((np.asarray(a, np.int64) - b) ** 2).sum())
