"""The front plug-in `leaky-bank`, version 1 (spec/plugins/leaky-bank.md): leaky integrators of a scalar stream at
several time constants and the jitter around the fastest, with no training; the first front that keeps a state.

  LEAKY_BANK       the plug-in (n3.plugins registers it)
  shift_for        a time constant in seconds -> its shift, for a stream sampled every tick_s seconds
  probe_bank       the probe's bank on the board's light (serial-experiments lift-your-skinny-fingers)
  port_segments    per port, its segments for codes (arithmetic.md, 8): one, whose unit is 1/256 of an input step
"""
import math
import struct
from dataclasses import dataclass

import numpy as np

from n3.front import Declarations, FrontPort

PORT_LEVEL, PORT_CHANGE, PORT_JITTER = 1, 2, 3
FRAC = 8
LEVEL_TOP = 255 << FRAC                 # the largest value of any unit
MEANS, JITTERS, SHIFT_MAX = (2, 16), (0, 4), 16
PROBE_TAUS_S, PROBE_JITTER_S = (0.2, 1.6, 6.4, 25.6, 102, 410, 1640, 6550), (6.4, 102)


@dataclass(frozen=True)
class LeakyBankParams:
    shifts: tuple                       # the means', fastest first
    jitter_shifts: tuple = ()


@dataclass(frozen=True)
class LeakyBank:
    name, version = "leaky-bank", 1

    def read(self, blob):
        if len(blob) < 4:
            raise ValueError("a blob shorter than its header")
        k, j, *reserved = blob[:4]
        if not (MEANS[0] <= k <= MEANS[1] and JITTERS[0] <= j <= JITTERS[1]):
            raise ValueError(f"{k} means and {j} jitters, not 2-16 and 0-4")
        if any(reserved):
            raise ValueError("reserved bytes set")
        if len(blob) != 4 + _padded(k + j):
            raise ValueError(f"a blob of {len(blob)} bytes, not {4 + _padded(k + j)}")
        shifts, padding = blob[4:4 + k + j], blob[4 + k + j:]
        if max(shifts) > SHIFT_MAX or any(padding):
            raise ValueError("a shift above 16, or padding set")
        return LeakyBankParams(tuple(shifts[:k]), tuple(shifts[k:]))

    def write(self, params):
        body = bytes([len(params.shifts), len(params.jitter_shifts), 0, 0, *params.shifts, *params.jitter_shifts])
        return body + bytes(_padded(len(body)) - len(body))

    def declare(self, params):
        k, j = len(params.shifts), len(params.jitter_shifts)
        ports = (FrontPort(PORT_LEVEL, 1, LEVEL_TOP), FrontPort(PORT_CHANGE, 2 * (k - 1), LEVEL_TOP))
        if j:
            ports += (FrontPort(PORT_JITTER, j, LEVEL_TOP),)
        return Declarations((1, 1, 1), ports, scratch_bytes=0, cost=k + j + 1, state_bytes=4 * (1 + k + j))

    def start(self, params):
        return bytes(self.declare(params).state_bytes)          # started = 0, then means and jitters

    def step(self, params, x_u8, state):
        k, j = len(params.shifts), len(params.jitter_shifts)
        started, *values = struct.unpack(f"<{1 + k + j}i", state)
        means, jitters = values[:k], values[k:]
        rows = np.empty((len(x_u8), 2 * k - 1 + j), np.int64)
        for i, b in enumerate(np.asarray(x_u8).reshape(-1)):
            x = int(b) << FRAC
            if not started:
                means, jitters, started = [x] * k, [0] * j, 1
            means = [m + ((x - m) >> s) for m, s in zip(means, params.shifts)]
            d = abs(x - means[0])
            jitters = [v + ((d - v) >> t) for v, t in zip(jitters, params.jitter_shifts)]
            above, below = [max(0, means[0] - m) for m in means[1:]], [max(0, m - means[0]) for m in means[1:]]
            rows[i] = [means[0], *above, *below, *jitters]
        units = (rows[:, :1], rows[:, 1:2 * k - 1]) + ((rows[:, 2 * k - 1:],) if j else ())
        return tuple(u.astype(np.int32) for u in units), struct.pack(f"<{1 + k + j}i", started, *means, *jitters)


LEAKY_BANK = LeakyBank()


def _padded(n):
    return n + (-n) % 4


def shift_for(tau_s, tick_s):
    """The shift whose 2^s steps of tick_s seconds come nearest to tau_s (spec, 5); at least 0."""
    return max(0, math.floor(math.log2(max(tau_s / tick_s, 1)) + 0.5))


def probe_bank(tick_s):
    return LeakyBankParams(tuple(shift_for(t, tick_s) for t in PROBE_TAUS_S),
                           tuple(shift_for(t, tick_s) for t in PROBE_JITTER_S))


def port_segments(front):
    """Per declared port, its segments [(units, real value of one unit, largest unit value)] (spec, 2)."""
    return tuple(((p.units, 1 / (1 << FRAC), p.largest),) for p in front.declared.ports)

