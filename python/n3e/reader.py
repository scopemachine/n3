"""How a reader's readout learns (spec/arithmetic.md, sections 16e, 16f and 16l): the bundle's LEARNING section
(bundle.md, 15), the rebase shift, the kind, a target's step, the confirm step and the moments; and for a reader that acts, its ACT
section (bundle.md, 18). The readout itself runs in the C runtime."""
from dataclasses import dataclass

STEP_FULL, SHIFT_MAX, MOMENTS_MAX = 256, 16, 255
CORRECTIONS, NATURAL, ACTS = 0, 1, 2  # the kinds of learning
VALUE_MAX = 32767                   # an acting output's values stay within ±VALUE_MAX (bundle.md, 18)
ACT_FEATURES = 256                  # the most a reader that acts reads (16l)
TRACE_KEPT = 230                    # what a tick leaves of its trace, in 1/256 (16l)


@dataclass(frozen=True)
class Learning:
    rebase_shift: int = 0           # 0: not rebased
    step: int = 0                   # acting, in 1/256 of the error a target removes; 0 for the others, whose readers size theirs
    kind: int = CORRECTIONS
    confirm: int = 0                # in 1/256 of the error a confirmation removes (decision 64); 0 for natural
    moments: int = 0                # its last ticks it keeps, for corrections that come late; 0 for acts

    def __post_init__(self):
        if not 0 <= self.rebase_shift <= SHIFT_MAX:
            raise ValueError(f"a rebase shift of 0-{SHIFT_MAX}, not {self.rebase_shift}")
        if self.kind == ACTS and not 1 <= self.step <= STEP_FULL:
            raise ValueError(f"a reader that acts takes a step of 1-{STEP_FULL}, not {self.step}")
        if self.kind != ACTS and self.step:
            raise ValueError(f"a reader that decides takes no step (0), not {self.step}: it sizes its own")
        if self.kind == ACTS and (self.rebase_shift == 0 or self.confirm):
            raise ValueError(f"a reader that acts has a gate's window (a shift of 1-{SHIFT_MAX}) and no confirm step")
        if self.kind == NATURAL and self.confirm:
            raise ValueError(f"a natural reader takes no confirm step (0), not {self.confirm}")
        if not 0 <= self.confirm <= STEP_FULL:
            raise ValueError(f"a confirm step of 0-{STEP_FULL}, not {self.confirm}")
        if not 0 <= self.moments <= (0 if self.kind == ACTS else MOMENTS_MAX):
            raise ValueError(f"a reader keeps 0-{MOMENTS_MAX} moments, one that acts none, not {self.moments}")
        if self.kind not in (CORRECTIONS, NATURAL, ACTS):
            raise ValueError(f"a learning kind of 0 (corrections), 1 (natural) or 2 (acts), not {self.kind}")

    def __str__(self):
        return {NATURAL: "learns natural", CORRECTIONS: "learns from corrections",
                ACTS: f"acts, a target's step {self.step}"}[self.kind]

    @classmethod
    def natural(cls, rebase_shift=0):
        return cls(rebase_shift, kind=NATURAL)

    @classmethod
    def acts(cls, rebase_shift, step):
        """A reader that acts (16l): the gate's window, 2^rebase_shift ticks, and the share of its error a target
        removes at once, in 1/256."""
        return cls(rebase_shift, step, ACTS)


@dataclass(frozen=True)
class Act:
    """What a reader that acts gives (bundle.md, 18): a value within [low, high], its safe value, the most it moves a
    tick (0: no limit) and how far a side moves it (0: no side source), in the output's unit."""
    low: int
    high: int
    safe: int
    slew: int = 0
    side_step: int = 0

    def __post_init__(self):
        if not -VALUE_MAX <= self.low < self.high <= VALUE_MAX:
            raise ValueError(f"an acting output's range lies within ±{VALUE_MAX}, low below high: "
                             f"{self.low}, {self.high}")
        if not self.low <= self.safe <= self.high:
            raise ValueError(f"the safe value {self.safe} lies outside {self.low} to {self.high}")
        if not 0 <= self.slew <= self.high - self.low or not 0 <= self.side_step <= self.high - self.low:
            raise ValueError(f"a slew and a side step of 0 to {self.high - self.low}, not {self.slew}, "
                             f"{self.side_step}")
