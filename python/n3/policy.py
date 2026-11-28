"""The send policy: on change or surprise (spec/arithmetic.md, section 11). Default θ = 0.85 (E2b, float pipeline)."""
from dataclasses import dataclass

import numpy as np

from n3.quant import round_half_away
from n3.receiver import Z_ONE

DEFAULT_THETA, DEFAULT_HEARTBEAT_TICKS = 0.85, 20


@dataclass(frozen=True)
class Policy:
    sender_id: int
    node_type: int
    heartbeat_ticks: int
    period_tenths: int
    change_threshold: int
    front_version: int = 1
    shadow_version: int = 0
    stuck_ticks: int = 0                # identical input ticks that mean stuck; 0: heartbeat_ticks (arithmetic.md, 12b)
    rest_low: int = 255                 # the input bytes at which the sensor rests; none when rest_low > rest_high
    rest_high: int = 0

    @property
    def rests(self):
        """Whether the input has a rest range."""
        return self.rest_low <= self.rest_high

    @property
    def stuck_after(self):
        """Identical input ticks that mean stuck."""
        return self.stuck_ticks or self.heartbeat_ticks


@dataclass(frozen=True)
class ResolverPolicy:
    """A resolver's own settings (bundle.md, section 14)."""
    sender_id: int
    task: int
    heartbeat_ticks: int
    period_tenths: int


def change_threshold(theta, units):
    """θ (RMS change in standardised units) as the bound on the summed squared change of z."""
    return int(round_half_away(theta ** 2 * units * Z_ONE ** 2))


def squared_change(z, z_sent):
    return int(((np.asarray(z, np.int64) - z_sent) ** 2).sum())
