"""The leaky bank as a graph of n³'s operations (plugins/n3_leaky_bank/leaky-bank.md, decision 51): leaky integrators of a scalar stream at
several time constants and the jitter around the fastest, with no training; the first front that keeps a state.

  LeakyBank        the leaky bank as a node type's front (n3.v1.FrontV1), a graph of n³'s operations
  LeakyBankParams  its parameters: the means' shifts, fastest first, and the jitters'
  shift_for        a time constant in seconds -> its shift, for a stream sampled every tick_s seconds
  derived_shifts   the derived memory (decision 54): shifts from the reaction window, front-agnostic cap
  derived_taus     the derived memory in seconds
  probe_bank       the probe's bank on the board's light (serial-experiments lift-your-skinny-fingers)
  port_segments    per port, its segments for codes (arithmetic.md, 8): one, whose unit is 1/256 of an input step
"""
import math
from dataclasses import dataclass

from n3.v1 import FrontV1, ops

PORT_LEVEL, PORT_CHANGE, PORT_JITTER = 1, 2, 3
FRAC = 8
LEVEL_TOP = 255 << FRAC                 # the largest value of any unit
PROBE_TAUS_S, PROBE_JITTER_S = (0.2, 1.6, 6.4, 25.6, 102, 410, 1640, 3280), (6.4, 102)   # spec, 5


@dataclass(frozen=True)
class LeakyBankParams:
    shifts: tuple                       # the means', fastest first
    jitter_shifts: tuple = ()


DERIVED_SHIFTS = (1, 4, 6, 8)


def derived_shifts(reaction_s, tick_s):
    """Shift indices whose memory is capped at the reaction window (decision 54). At least (1,) stays."""
    if reaction_s <= 0 or tick_s <= 0:
        raise ValueError("reaction_s and tick_s must be positive")
    shifts = tuple(s for s in DERIVED_SHIFTS if (2 ** s) * tick_s <= reaction_s)
    return shifts or (1,)


def derived_taus(reaction_s, tick_s):
    """Time constants for a leaky bank capped at the reaction window (decision 54)."""
    return tuple((2 ** s) * tick_s for s in derived_shifts(reaction_s, tick_s))


def shift_for(tau_s, tick_s):
    """The shift whose 2^s steps of tick_s seconds come nearest to tau_s (spec, 5); at least 0."""
    return max(0, math.floor(math.log2(max(tau_s / tick_s, 1)) + 0.5))


def probe_bank(tick_s):
    return LeakyBankParams(tuple(shift_for(t, tick_s) for t in PROBE_TAUS_S),
                           tuple(shift_for(t, tick_s) for t in PROBE_JITTER_S))


def port_segments(front):
    """Per declared port, its segments [(units, real value of one unit, largest unit value)] (spec, 2)."""
    return tuple(((p.units, 1 / (1 << FRAC), p.largest),) for p in front.declared.ports)


class LeakyBank(FrontV1):
    """Means at `time_constants_s` and jitters at `jitter_s`, for a stream sampled every `tick_s` seconds: the
    rule (plugins/n3_leaky_bank/leaky-bank.md, 1) as n³'s operations, giving its units bit for bit."""

    def __init__(self, time_constants_s, jitter_s=(), *, tick_s):
        self.params = LeakyBankParams(tuple(shift_for(t, tick_s) for t in time_constants_s),
                                      tuple(shift_for(t, tick_s) for t in jitter_s))

    @classmethod
    def of(cls, params):
        bank = cls.__new__(cls)
        bank.params = params
        return bank

    def build(self, x):
        x = ops.scale(x, FRAC)
        means = [ops.leaky(x, s) for s in self.params.shifts]
        jitters = [ops.leaky(ops.absdiff(x, means[0]), t, start="zero") for t in self.params.jitter_shifts]
        change = ([ops.positive(ops.sub(means[0], m)) for m in means[1:]]
                  + [ops.positive(ops.sub(m, means[0])) for m in means[1:]])
        ports = {"level": means[0], "change": _joined(change)}
        return ports | ({"jitter": _joined(jitters)} if jitters else {})


def _joined(values):
    return values[0] if len(values) == 1 else ops.concat(values)
