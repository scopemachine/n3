"""The alarm rule (spec/arithmetic.md, section 13): the running level of a score stays above its usual level plus
k standard deviations for `hold` values in a row. Defaults from E3: window 20, 3 sd, hold 50, calibrate on 500."""
from dataclasses import dataclass

from n3e.quant import isqrt

_X_MAX = 65535


@dataclass(frozen=True)
class AlarmParams:
    shift: int = 0
    window: int = 20
    hold: int = 50
    k_sd: int = 3
    calibrate: int = 500
    levels: tuple = ()        # preset (usual, threshold) pairs; () = calibrate on the device


def score_shift(typical_score, target_bits=11):
    """The shift that brings a typical score to about `target_bits` bits."""
    return max(0, int(typical_score).bit_length() - target_bits)


class Alarm:
    def __init__(self, params):
        if not 1 <= params.window <= 32:
            raise ValueError("the alarm window holds 1 to 32 values")
        self.params = params
        self.rebase(params.levels[0] if params.levels else None)

    def rebase(self, level=None):
        """Start afresh with a known (usual, threshold), or calibrate again."""
        self.values, self.run, self.streak, self.armed = [], 0, 0, True
        self.calibrated = level is not None
        self.usual, self.threshold = level if level is not None else (0, 0)
        self._count = self._s1 = self._s2 = 0

    def update(self, score):
        """Takes one score value; True if the alarm fires on it."""
        p = self.params
        x = min((int(score) + (1 << (p.shift - 1))) >> p.shift, _X_MAX) if p.shift else min(int(score), _X_MAX)
        self.values = (self.values + [x])[-p.window:]
        self.run = sum(self.values) * p.window // len(self.values)
        if not self.calibrated:
            self._count, self._s1, self._s2 = self._count + 1, self._s1 + self.run, self._s2 + self.run ** 2
            if self._count >= p.calibrate:
                self.usual = self._s1 // self._count
                self.threshold = self.usual + p.k_sd * isqrt(self._s2 // self._count - self.usual ** 2)
                self.calibrated = True
            return False
        above = self.run > self.threshold
        self.streak = min(self.streak + 1, _X_MAX) if above else 0
        if not above:
            self.armed = True
        if self.armed and self.streak >= p.hold:
            self.armed = False
            return True
        return False

    @property
    def active(self):
        return self.calibrated and not self.armed

    @property
    def health(self):
        """The node-card byte: 32 = the usual level; 0 while calibrating."""
        return min(255, (self.run * 32 + self.usual // 2) // self.usual) if self.calibrated and self.usual else 0


def fit_level(scores, params):
    """(usual, threshold) a device would reach by calibrating on `scores` (at least params.calibrate values)."""
    alarm = Alarm(AlarmParams(params.shift, params.window, params.hold, params.k_sd, params.calibrate))
    for score in scores[:params.calibrate]:
        alarm.update(score)
    if not alarm.calibrated:
        raise ValueError(f"{params.calibrate} scores are needed to calibrate, got {len(scores)}")
    return alarm.usual, alarm.threshold
