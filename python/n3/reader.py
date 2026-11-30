"""The reader's readout (spec/arithmetic.md, section 16e): a resolver's readout that learns from corrections on its
mistakes, its input optionally rebased by running statistics. n3.resolver runs it when the bundle has LEARNING.

  Learning   the bundle's LEARNING section (bundle.md, 15): the rebase shift and the step
  Readout    the learning state: input (rebasing), logits, decide, correct
"""
from dataclasses import dataclass

import numpy as np

W_MAX = T = 1 << 22                 # the weights' bound and the target logit
X_BIAS = 64                         # the bias's input: one standard deviation in z units
D_MIN = 4 * 256                     # the smallest deviation a rebased feature is divided by (1/16 of one)
X_LIMIT = 511
START_SHIFT = 14                    # the fitted readout's int8 weights and int32 bias, scaled up
STEP_FULL, SHIFT_MAX = 256, 16


@dataclass(frozen=True)
class Learning:
    rebase_shift: int = 0           # 0: not rebased
    step: int = STEP_FULL           # in 1/256 of the error a correction removes

    def __post_init__(self):
        if not 0 <= self.rebase_shift <= SHIFT_MAX or not 1 <= self.step <= STEP_FULL:
            raise ValueError(f"a rebase shift of 0-{SHIFT_MAX} and a step of 1-{STEP_FULL}, not "
                             f"{self.rebase_shift} and {self.step}")


def _sat(values):
    return np.clip(values, -W_MAX, W_MAX)


def _div(num, den):
    """Truncated toward zero, as C divides."""
    return np.sign(num) * (np.abs(num) // den)


def _rdiv(num, den):
    """Rounded half away from zero."""
    return np.sign(num) * ((np.abs(num) + den // 2) // den)


class Readout:
    def __init__(self, weights, bias, learning):
        self.learning = learning
        self.weights = _sat(np.asarray(weights, np.int64) << START_SHIFT)
        self.bias = _sat(np.asarray(bias, np.int64) << START_SHIFT)
        self._mean = self._deviation = None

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

    def correct(self, x, decision, right):
        """A correction naming the right class for the decision taken on input x; True when it changed the readout
        (only a mistake does)."""
        if decision == right or decision == 255:
            return False
        x = np.asarray(x, np.int64)
        target = np.zeros(self.weights.shape[1], np.int64)
        target[right] = T
        error = target - self.logits(x)
        den = STEP_FULL * (int(x @ x) + X_BIAS * X_BIAS)
        self.weights = _sat(self.weights + _rdiv(self.learning.step * x[:, None] * error[None, :], den))
        self.bias = _sat(self.bias + _rdiv(self.learning.step * X_BIAS * X_BIAS * error, den))
        return True
