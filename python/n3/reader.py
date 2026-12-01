"""The reader's readout (spec/arithmetic.md, sections 16e and 16f): a resolver's readout that learns from corrections
on its mistakes, its input optionally rebased by running statistics; by a step on each mistake (corrections, 16e) or by
a refit from the statistics it keeps, at each correction and each night (natural, 16f). n3.resolver runs it when the
bundle has LEARNING.

  Learning   the bundle's LEARNING section (bundle.md, 15): the rebase shift, the kind and the step
  Readout    the learning state: input (rebasing), logits, decide, correct, night
  Natural    natural's kept statistics: per class the count, sum and gram of [X_BIAS, x]; even or counted
  refit      natural's ridge from those statistics, in integers (16f)
"""
from dataclasses import dataclass

import numpy as np

W_MAX = T = 1 << 22                 # the weights' bound and the target logit
X_BIAS = 64                         # the bias's input: one standard deviation in z units
D_MIN = 4 * 256                     # the smallest deviation a rebased feature is divided by (1/16 of one)
X_LIMIT = 511
START_SHIFT = 14                    # the fitted readout's int8 weights and int32 bias, scaled up
STEP_FULL, SHIFT_MAX = 256, 16
CORRECTIONS, NATURAL = 0, 1         # the kinds of learning
NATURAL_FEATURES = 128              # the most features a natural reader reads
P = 104858                          # natural's ridge: 0.1 x 64^2 x 2^8, in A's units (16f)
Q = 20                              # L's fraction bits
N_MAX = (1 << 31) - 1               # a class's rows: it folds no more
B_MAX = (1 << 31) - 1               # a refitted bias
L_LIMIT = 1 << 25                   # |L| in Q20 at or above it: the refit is refused


@dataclass(frozen=True)
class Learning:
    rebase_shift: int = 0           # 0: not rebased
    step: int = STEP_FULL           # in 1/256 of the error a correction removes; 0 for natural
    kind: int = CORRECTIONS

    def __post_init__(self):
        if not 0 <= self.rebase_shift <= SHIFT_MAX:
            raise ValueError(f"a rebase shift of 0-{SHIFT_MAX}, not {self.rebase_shift}")
        if self.kind == CORRECTIONS and not 1 <= self.step <= STEP_FULL:
            raise ValueError(f"a reader of corrections takes a step of 1-{STEP_FULL}, not {self.step}")
        if self.kind == NATURAL and self.step != 0:
            raise ValueError(f"a natural reader takes no step (0), not {self.step}")
        if self.kind not in (CORRECTIONS, NATURAL):
            raise ValueError(f"a learning kind of 0 (corrections) or 1 (natural), not {self.kind}")

    @classmethod
    def natural(cls, rebase_shift=0):
        return cls(rebase_shift, 0, NATURAL)


def _sat(values):
    return np.clip(values, -W_MAX, W_MAX)


def _div(num, den):
    """Truncated toward zero, as C divides."""
    return np.sign(num) * (np.abs(num) // den)


def _rdiv(num, den):
    """Rounded half away from zero."""
    return np.sign(num) * ((np.abs(num) + den // 2) // den)


class Natural:
    """Natural's kept statistics (16f): per class its count, and the sum and gram of its rows u = [X_BIAS, x]."""

    def __init__(self, features, classes):
        d = features + 1
        self.count = np.zeros(classes, np.int64)
        self.sum = np.zeros((classes, d), np.int64)
        self.gram = np.zeros((classes, d, d), np.int64)
        self.counted = False                                    # even until a reset (decision 45)

    def fold(self, x, k):
        if self.count[k] >= N_MAX:
            return
        u = np.concatenate([[X_BIAS], np.asarray(x, np.int64)])
        self.count[k] += 1
        self.sum[k] += u
        self.gram[k] += np.outer(u, u)


def refit(stats, heard=None):
    """Natural's ridge from `stats` (16f): (weights (features, classes), bias (classes), (L, D)), or None when no class
    has rows or a bound does not hold (the readout is then kept). `heard`: a bool per feature, False for the features
    of groups whose every sender is muted (decision 38): their weights come out 0, the rest as if they were not there."""
    present = np.flatnonzero(stats.count > 0)
    if len(present) == 0:
        return None
    A, b = _system(stats, present)
    if heard is not None:
        out = np.flatnonzero(~np.asarray(heard, bool)) + 1                       # past the bias
        A[out, :], A[:, out], b[out, :] = 0, 0, 0
        A[out, out] = P
    factors = _factor(A)
    if factors is None:
        return None
    L, D = factors
    w = np.stack([_solve(L, D, b[:, c]) for c in range(b.shape[1])], 1)
    if np.abs(w[0] * X_BIAS).max() > B_MAX:
        return None
    return _sat(w[1:]), w[0] * X_BIAS, factors


def _system(stats, present):
    a = stats.count[present] if stats.counted else np.ones(len(present), np.int64)
    q = _rdiv(a << 16, int(a.sum()))
    d = stats.sum.shape[1]
    A, b = np.zeros((d, d), np.int64), np.zeros((d, stats.count.size), np.int64)
    for qc, c in zip(q, present):
        n = int(stats.count[c])
        A += qc * _rdiv(stats.gram[c] << 8, n)
        b[:, c] = _rdiv(qc * _rdiv(stats.sum[c] << 8, n), 1 << 16)
    A = _rdiv(A, 1 << 16)
    A[np.arange(1, d), np.arange(1, d)] += P
    return A, b


def _factor(A):
    """Natural's factors: the bias first (any positive pivot), the rest at least half the ridge."""
    return ldl(A, P // 2, L_LIMIT, first=1)


def ldl(A, floor, limit, first=None):
    """A = L D L^T, L in Q20 (16f; health's, 16g); None when a pivot falls below `floor` (the first below `first`,
    when given) or a factor reaches `limit`."""
    d = len(A)
    L, D = np.zeros((d, d), np.int64), np.zeros(d, np.int64)
    for j in range(d):
        v = _rdiv(L[j, :j] * D[:j], 1 << Q)
        D[j] = A[j, j] - _rdiv(L[j, :j] * v, 1 << Q).sum()
        if D[j] < (first if j == 0 and first is not None else floor):
            return None
        acc = A[j + 1:, j] - _rdiv(L[j + 1:, :j] * v[None, :], 1 << Q).sum(1)
        L[j + 1:, j] = _rdiv(acc << Q, D[j])
        if j + 1 < d and np.abs(L[j + 1:, j]).max() >= limit:
            return None
    return L, D


def _solve(L, D, b):
    d = len(D)
    z = np.zeros(d, np.int64)
    for i in range(d):
        z[i] = b[i] * (1 << 12) - _rdiv(L[i, :i] * z[:i], 1 << Q).sum()
    y = _rdiv(z << 10, D)
    w = np.zeros(d, np.int64)
    for i in reversed(range(d)):
        w[i] = y[i] - _rdiv(L[i + 1:, i] * w[i + 1:], 1 << Q).sum()
    return w


class Readout:
    def __init__(self, weights, bias, learning):
        self.learning = learning
        self.weights = _sat(np.asarray(weights, np.int64) << START_SHIFT)
        self.bias = _sat(np.asarray(bias, np.int64) << START_SHIFT)
        self._mean = self._deviation = None
        self.stats = None
        if learning.kind == NATURAL:
            features, classes = self.weights.shape
            if features > NATURAL_FEATURES:
                raise ValueError(f"a natural reader reads at most {NATURAL_FEATURES} features, not {features}")
            self.stats = Natural(features, classes)

    def input(self, features):
        """This tick's input from the pooled features (z units), rebased when the learning says so."""
        f = np.asarray(features, np.int64)
        r = self.learning.rebase_shift
        if r == 0:
            return f
        F = f * 256
        if self._mean is None:
            self._mean, self._deviation = F.copy(), np.full_like(F, 64 * 256)
        self._mean = self._mean + ((F - self._mean) >> r)
        self._deviation = self._deviation + ((np.abs(F - self._mean) - self._deviation) >> r)
        return np.clip(_div((F - self._mean) * 64, np.maximum(self._deviation, D_MIN)), -X_LIMIT, X_LIMIT)

    def logits(self, x):
        return self.bias + np.asarray(x, np.int64) @ self.weights

    def decide(self, x):
        """The lowest class with the largest logit."""
        return int(np.argmax(self.logits(x)))

    def correct(self, x, decision, right, heard=None):
        """A correction naming the right class for the decision taken on input x; True when it changed the readout
        (only a mistake does)."""
        if decision == right or decision == 255:
            return False
        x = np.asarray(x, np.int64)
        if self.stats is not None:
            self.stats.fold(x, right)
            self.night(heard)
            return True
        target = np.zeros(self.weights.shape[1], np.int64)
        target[right] = T
        error = target - self.logits(x)
        den = STEP_FULL * (int(x @ x) + X_BIAS * X_BIAS)
        self.weights = _sat(self.weights + _rdiv(self.learning.step * x[:, None] * error[None, :], den))
        self.bias = _sat(self.bias + _rdiv(self.learning.step * X_BIAS * X_BIAS * error, den))
        return True

    def night(self, heard=None):
        """Natural's refit from the kept statistics (16f): at each correction and each night, over the features
        `heard` (every one when None)."""
        if self.stats is None:
            raise ValueError("only a natural reader refits at night; this one steps on each mistake (16e)")
        fitted = refit(self.stats, heard)
        if fitted is not None:
            self.weights, self.bias, _ = fitted
