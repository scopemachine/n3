"""The reward critic n³ ships (spec/critics/reward.md, decision 90): from a late, unlabelled reward, a verdict on
the acts and a side for the output that acts. A device runs it for a reward of its deployment file; here it runs by itself,
through n3e._native as every call of n³'s, and its settings are derived from what a project states. @experimental, as the
critic.

    derive(delay_s, tick_s)   the horizon S for a reward felt up to delay_s seconds late (reward.md, 3)
    Settings, Critic, Report  a critic in memory this module holds, one step a tick; Settings.stated, from a project's words
    OWN_EFFECTS               how a project states the acts' own effect on the readings: declared or learned
    kept(blob), usual(blob)   how long what such a critic holds lasts: its echoes, and what is usual to it

A refused call raises n3e.runtime's N3Error, with nothing changed. Its vector sets are the kind `reward` of
n3e.conformance (spec/vectors/reward_v1).
"""
import math
import struct
from dataclasses import dataclass
from fractions import Fraction
from typing import NamedTuple

from n3e._native import C, N3Error, _check, ffi, lib

NAME, VERSION = "reward", C.N3_REWARD_VERSION         # as a bundle names it (bundle.md, 19)
OWN_EFFECTS = {"declared": C.N3_REWARD_DECLARED, "learned": C.N3_REWARD_LEARNED}
MARK_KEEP = 230                                     # reward.md, 3: a mark keeps 230/256 of itself a tick
MARK_LIFE = math.ceil(256 / (256 - MARK_KEEP))      # a mark's life in ticks: the horizon's floor


def derive(delay_s, tick_s):
    """S for a reward felt up to delay_s seconds after the act, at a tick of tick_s seconds: the smallest power of two
    at least twice the longest delay in ticks, or a mark's life (reward.md, 3). An unstated delay is refused."""
    if delay_s is None or tick_s is None or delay_s < 0 or tick_s <= 0:
        raise ValueError("reward critic: the reward's longest delay and the tick are stated, the tick above 0")
    ticks = math.ceil(Fraction(str(delay_s)) / Fraction(str(tick_s)))
    horizon = max(1, math.ceil(math.log2(2 * max(ticks, MARK_LIFE))))
    if horizon > C.N3_REWARD_MAX_HORIZON:
        raise ValueError(f"reward critic: a delay of {ticks} ticks needs a horizon of 2^{horizon}, "
                         f"beyond 2^{C.N3_REWARD_MAX_HORIZON}")
    return horizon


def kept(blob):
    """{an echo of a critic of these settings, as a bundle holds them: the share of it a skipped tick leaves, in 1/2^32}
    (reward.md, 6, "After a gap")."""
    horizon = blob[0]
    return {"the marks of": MARK_KEEP << 24, "the trace of": round((1 - 2 ** -horizon) ** 2 * 2 ** 16) << 16}


def usual(blob):
    """{what is usual to it: over how many ticks} (reward.md, 3)."""
    return {"what is usual to": 2 ** (blob[0] + 3), "the usual surprise of": 2 ** (blob[0] + 5)}


@dataclass(frozen=True)
class Settings:
    """reward.md, 3: R readings, K acts, the horizon S and the own effect, which the project states. `declared`: per
    act, the readings it changes (declared only)."""
    readings: int
    acts: int
    horizon: int
    own_effect: str
    declared: tuple = ()

    @classmethod
    def stated(cls, reads, acts, delay_s, tick_s, changes=None):
        """From a reward as a deployment file states it: `reads` and `acts` by name, and `changes`, per act the readings it
        changes itself (None: learned)."""
        if len(reads) + len(acts) > C.N3_REWARD_MAX_INPUTS:
            raise ValueError(f"n³'s critic takes {C.N3_REWARD_MAX_INPUTS} readings and acts together, not {len(reads)} and "
                             f"{len(acts)}")
        declared = () if changes is None else tuple(tuple(reads.index(name) for name in changes[act]) for act in acts)
        return cls(len(reads), len(acts), derive(delay_s, tick_s), "learned" if changes is None else "declared", declared)

    def blob(self):
        """As a bundle holds them (bundle.md, 19)."""
        s, n = self.c(), len(self.declared)
        return struct.pack(f"<BBxx{n}I", s.horizon, s.own_effect, *s.declared[0:n])

    def c(self):
        """As n3_reward_settings_t; what the struct cannot hold is refused here as the critic refuses it."""
        if self.own_effect not in OWN_EFFECTS:
            raise N3Error(C.N3_ERR_UNSUPPORTED, f"reward critic: own effect {self.own_effect!r} (declared or learned)")
        if len(self.declared) > C.N3_REWARD_MAX_INPUTS or any(not 0 <= i < 32 for act in self.declared for i in act):
            raise N3Error(C.N3_ERR_UNSUPPORTED, "reward critic: a declared list")
        s = ffi.new("n3_reward_settings_t *")
        for name in ("readings", "acts", "horizon"):
            if not 0 <= getattr(self, name) <= 255:
                raise N3Error(C.N3_ERR_UNSUPPORTED, f"reward critic: {name} {getattr(self, name)}")
            setattr(s, name, getattr(self, name))
        s.own_effect = OWN_EFFECTS[self.own_effect]
        for k, act in enumerate(self.declared):
            s.declared[k] = sum(1 << i for i in set(act))
        return s

    def bytes(self):
        out = ffi.new("size_t *")
        _check(lib.n3_reward_bytes(self.c(), out), "n3_reward_bytes")
        return int(out[0])


class Report(NamedTuple):
    side: int
    judged: int
    lessons: int
    verdict: int     # Q20 of the reward's unit
    surprise: int
    value: int


class Critic:
    """One critic in memory it holds; step() is one tick (reward.md, 6)."""

    def __init__(self, settings):
        self.settings = settings
        size = settings.bytes()
        self._memory = ffi.new("uint64_t[]", size // 8)
        self._critic = ffi.new("n3_reward_t **")
        _check(lib.n3_reward_start(self._memory, size, settings.c(), self._critic), "n3_reward_start")
        self._x = ffi.new("int32_t[]", max(settings.readings, 1))
        self._c, self._s = ffi.new("uint8_t[]", settings.acts), ffi.new("int8_t[]", settings.acts)
        self._report = ffi.new("n3_reward_report_t *")

    def step(self, readings, reward, counts, directions, skipped=0):
        """This tick's raw readings, the reward felt since the last call, each act's count and direction, and the ticks
        skipped just before it."""
        s = self.settings
        if len(readings) != s.readings or len(counts) != s.acts or len(directions) != s.acts:
            raise N3Error(C.N3_ERR_ARGUMENT,
                          "n3_reward_step: one reading a reading, one count and one direction an act")
        for i, value in enumerate(readings):
            self._x[i] = _within(value, 2 ** 31, "a reading")
        for k, (count, direction) in enumerate(zip(counts, directions)):
            self._c[k] = _within(count, 256, "a count", low=0)
            self._s[k] = _within(direction, 128, "a direction")
        x = self._x if s.readings else ffi.NULL
        _check(lib.n3_reward_step(self._critic[0], x, _within(reward, 2 ** 31, "the reward"), self._c, self._s,
                                  _within(skipped, 2 ** 32, "ticks skipped", low=0), self._report), "n3_reward_step")
        r = self._report
        return Report(r.side, r.judged, r.lessons, r.verdict, r.surprise, r.value)

    def state(self):
        """The critic's bytes, as its memory holds them (for checks)."""
        return bytes(ffi.buffer(self._memory))


def _within(value, limit, what, low=None):
    """What a C argument cannot hold is refused as the critic refuses what it can hold but not take."""
    value = int(value)
    if not (-limit if low is None else low) <= value < limit:
        raise N3Error(C.N3_ERR_ARGUMENT, f"n3_reward_step: {what} of {value}")
    return value
