"""The receiver (spec/arithmetic.md, section 7): standardise each sender's codes, average the senders present
in each group, concatenate the groups, read out. The readout is fitted on the host, locally, from the receiver's
own labels."""
from dataclasses import dataclass

import numpy as np

from n3.message import CODE_MAX
from n3.quant import round_half_away

Z_SHIFT, Z_LIMIT, Z_ONE = 4, 511, 64          # tables in 1/1024; z in 1/64 of a standard deviation, at most ±8
_TABLE_ONE = Z_ONE << Z_SHIFT
_FIT_ITERATIONS = 500


@dataclass(frozen=True)
class SenderTable:
    sender_id: int
    group: int
    gain: np.ndarray       # uint16 (d,)
    offset: np.ndarray     # int16 (d,)


@dataclass(frozen=True)
class Receiver:
    senders: tuple
    weights: np.ndarray    # int8 (features, classes)
    bias: np.ndarray       # int32 (classes,)

    def __post_init__(self):
        ids = [s.sender_id for s in self.senders]
        if len(set(ids)) != len(ids):
            raise ValueError("sender ids must be unique")
        sizes = {}
        for s in self.senders:
            if sizes.setdefault(s.group, len(s.gain)) != len(s.gain) or len(s.gain) != len(s.offset):
                raise ValueError(f"senders of group {s.group} must have the same number of units")
        if self.weights.shape != (sum(sizes.values()), len(self.bias)):
            raise ValueError(f"the readout {self.weights.shape} does not match {sum(sizes.values())} features")

    @property
    def group_sizes(self):
        """Units per group, by group number; a group without senders has none."""
        sizes = {s.group: len(s.gain) for s in self.senders}
        return [sizes.get(g, 0) for g in range(max(sizes, default=-1) + 1)]


def sender_table(sender_id, group, calibrations):
    """The table for a sender's ports in message order, from the calibrations it published."""
    gain = np.concatenate([np.full(len(c.mean), c.scale / CODE_MAX) / c.spread for c in calibrations])
    offset = np.concatenate([-c.mean / c.spread for c in calibrations])
    return SenderTable(sender_id, group,
                       np.clip(round_half_away(_TABLE_ONE * gain), 0, 2 ** 16 - 1).astype(np.uint16),
                       np.clip(round_half_away(_TABLE_ONE * offset), -2 ** 15, 2 ** 15 - 1).astype(np.int16))


def standardise(table, codes):
    """Codes (n, d) -> z (n, d) in 1/64 of the unit's usual spread."""
    z = (np.asarray(codes, np.int64) * table.gain + table.offset + (1 << (Z_SHIFT - 1))) >> Z_SHIFT
    return np.clip(z, -Z_LIMIT, Z_LIMIT)


def pool(receiver, codes, present=None, muted=()):
    """codes: sender id -> (n, d) codes of the senders heard; present: sender id -> (n,) bool (default: always);
    muted: ids of quarantined senders, left out. Returns the features (n, F): per group the mean over the senders
    present, 0 where nobody is."""
    n = len(next(iter(codes.values()))) if codes else 1
    sizes = receiver.group_sizes
    total = [np.zeros((n, d), np.int64) for d in sizes]
    count = [np.zeros((n, 1), np.int64) for _ in sizes]
    for s in receiver.senders:
        if s.sender_id not in codes or s.sender_id in muted:
            continue
        here = np.ones(n, bool) if present is None else np.asarray(present[s.sender_id], bool)
        total[s.group] += np.where(here[:, None], standardise(s, codes[s.sender_id]), 0)
        count[s.group] += here[:, None]
    means = [np.where(c > 0, (2 * t + c) // np.maximum(2 * c, 1), 0) for t, c in zip(total, count)]
    return np.concatenate(means, 1)


def decide(receiver, features):
    """(decision (n,), logits (n, classes)); among equal logits the lowest class wins."""
    logits = np.asarray(features, np.int64) @ receiver.weights.astype(np.int64) + receiver.bias
    return logits.argmax(1), logits


# --- fitting (host side) ---------------------------------------------------------------------------------------------

def fit_readout(features, y, n_classes, l2=1.0):
    """Softmax regression on features / 64, fitted like scikit-learn's default logistic regression
    (summed cross-entropy + l2 / 2 × ||W||², on standardised features). Returns float (W (F, classes), b) with
    logits = features / 64 @ W + b."""
    from scipy.optimize import minimize

    y = np.asarray(y)
    if set(np.unique(y)) != set(range(n_classes)):
        raise ValueError("the labels must cover every class 0..n_classes-1")
    x = np.asarray(features, np.float64) / Z_ONE
    mu, sd = x.mean(0), x.std(0)
    sd = np.where(sd > 0, sd, 1.0)
    xs, onehot = (x - mu) / sd, np.eye(n_classes)[y]
    f = xs.shape[1]

    def loss(theta):
        w, b = theta[:f * n_classes].reshape(f, n_classes), theta[f * n_classes:]
        logits = xs @ w + b
        logits -= logits.max(1, keepdims=True)
        log_z = np.log(np.exp(logits).sum(1, keepdims=True))
        grad = np.exp(logits - log_z) - onehot
        value = -((logits - log_z) * onehot).sum() + 0.5 * l2 * (w ** 2).sum()
        return value, np.concatenate([(xs.T @ grad + l2 * w).ravel(), grad.sum(0)])
    theta = minimize(loss, np.zeros((f + 1) * n_classes), jac=True, method="L-BFGS-B",
                     options={"maxiter": _FIT_ITERATIONS}).x
    w = theta[:f * n_classes].reshape(f, n_classes) / sd[:, None]
    return w, theta[f * n_classes:] - mu @ w


def quantise_readout(w, b):
    """Float readout -> (int8 weights, int32 bias) on one common scale, for features in 1/64."""
    scale = np.abs(w).max() / 127.0
    return round_half_away(w / scale).astype(np.int8), round_half_away(Z_ONE * b / scale).astype(np.int32)
