"""How a reader's readout learns (spec/arithmetic.md, sections 16e and 16f): the bundle's LEARNING section
(bundle.md, 15), the rebase shift, the kind, the step and the confirm step. The readout itself runs in the C runtime."""
from dataclasses import dataclass

STEP_FULL, SHIFT_MAX = 256, 16
CORRECTIONS, NATURAL = 0, 1         # the kinds of learning


@dataclass(frozen=True)
class Learning:
    rebase_shift: int = 0           # 0: not rebased
    step: int = STEP_FULL           # in 1/256 of the error a correction removes; 0 for natural
    kind: int = CORRECTIONS
    confirm: int = 0                # in 1/256 of the error a confirmation removes (decision 64); 0 for natural

    def __post_init__(self):
        if not 0 <= self.rebase_shift <= SHIFT_MAX:
            raise ValueError(f"a rebase shift of 0-{SHIFT_MAX}, not {self.rebase_shift}")
        if self.kind == CORRECTIONS and not 1 <= self.step <= STEP_FULL:
            raise ValueError(f"a reader of corrections takes a step of 1-{STEP_FULL}, not {self.step}")
        if self.kind == NATURAL and (self.step, self.confirm) != (0, 0):
            raise ValueError(f"a natural reader takes no step or confirm step (0), not {self.step}, {self.confirm}")
        if not 0 <= self.confirm <= STEP_FULL:
            raise ValueError(f"a confirm step of 0-{STEP_FULL}, not {self.confirm}")
        if self.kind not in (CORRECTIONS, NATURAL):
            raise ValueError(f"a learning kind of 0 (corrections) or 1 (natural), not {self.kind}")

    @classmethod
    def natural(cls, rebase_shift=0):
        return cls(rebase_shift, 0, NATURAL)
