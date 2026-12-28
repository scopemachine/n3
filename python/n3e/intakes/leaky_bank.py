"""The leaky bank (spec/fronts/leaky-bank.md, decision 51): a reading's level, how far it stands above and below its slower
means, and how much it jitters, with no training. Named from n3.toml as it is, or inherited by an intake of a project's own.

  LeakyBank         the intake: any reading, on a linear scale of its range unless a subclass gives another `sample`
  leaky_bank        its rule as n³'s operations, from the shifts of its means and jitters
  leaky_bank_front  the front of that rule, and its ports' segments
  derived_shifts    the memory it has when its time constants are not stated (decision 54)
"""
from n3e.deployment import NotStated
from n3e.v1 import Intake, Reading, ops

PORT_LEVEL, PORT_CHANGE, PORT_JITTER = 1, 2, 3
FRAC = 8
LEVEL_TOP = 255 << FRAC                 # the largest value of any unit
DERIVED_SHIFTS = (1, 4, 6, 8)


class LeakyBank(Intake):
    """Means at `time_constants_s`, fastest first, and jitters at `jitter_s`. Not stated, the time constants are derived: they
    reach as far back as the project must react within (needs.reaction_s), and no further."""
    takes = Reading

    def __init__(self, time_constants_s=None, jitter_s=()):
        self.time_constants_s, self.jitter_s = time_constants_s, jitter_s

    def sample(self, reading):
        low, high = self.takes.range
        return (reading - low) * 255 // (high - low)

    def runs(self, x, build):
        return leaky_bank(x, self._shifts(build), [build.shift_for(t) for t in self.jitter_s])

    def _shifts(self, build):
        if self.time_constants_s is not None:
            return [build.shift_for(t) for t in self.time_constants_s]
        if build.reaction_s is None:
            raise NotStated("needs.reaction_s", "the memory of a leaky bank whose time_constants_s are not stated")
        return derived_shifts(build.reaction_s, build.tick_s)


def leaky_bank(x, shifts, jitter_shifts=()):
    """The rule (spec/fronts/leaky-bank.md, 1): a mean per shift, fastest first, and a jitter per shift."""
    x = ops.scale(x, FRAC)
    level, *slower = (ops.leaky(x, s) for s in shifts)
    jitters = [ops.leaky(ops.absdiff(x, level), t, start="zero") for t in jitter_shifts]
    change = ([ops.positive(ops.sub(level, m)) for m in slower] + [ops.positive(ops.sub(m, level)) for m in slower])
    return {"level": level} | {name: _joined(values) for name, values in (("change", change), ("jitter", jitters)) if values}


def leaky_bank_front(shifts, jitter_shifts=()):
    shifts, jitter_shifts = tuple(shifts), tuple(jitter_shifts)
    return ops.front(lambda x: leaky_bank(x, shifts, jitter_shifts))


def _joined(values):
    return values[0] if len(values) == 1 else ops.concat(values)


def derived_shifts(reaction_s, tick_s):
    """The shifts whose time constant lies within the reaction window; at least the fastest."""
    if reaction_s <= 0 or tick_s <= 0:
        raise ValueError("reaction_s and tick_s must be positive")
    return tuple(s for s in DERIVED_SHIFTS if 2 ** s * tick_s <= reaction_s) or DERIVED_SHIFTS[:1]
