"""A reward for an output that decides (spec/arithmetic.md, 16n), where a bundle names a reward's critic (bundle.md, 19): no
critic, but the rule by which the reader itself learns what each of its classes is worth. @experimental.

    window(delay_s, tick_s)   for how many ticks what follows a choice is felt as its own
    Settings                  that window, and how much a word of each feedback source of the output weighs
"""
import struct
from dataclasses import dataclass

from n3e import derive
from n3e._native import C

NAME, VERSION = "outcome", C.N3_OUTCOME_VERSION
WINDOW_MAX = C.N3_OUTCOME_WINDOW_MAX
FEATURES = C.N3_OUTCOME_FEATURES            # the most its reader reads
UNITS_MAX = C.N3_OUTCOME_MAX               # the most a word weighs, and a moment is judged by, in units of reward
ONE = 1 << 16                               # a unit of reward, on the scale of a logit


def window(delay_s, tick_s):
    ticks = derive.late_ticks(delay_s, tick_s)
    if ticks > WINDOW_MAX:
        raise ValueError(f"delay_s is {delay_s} s, {ticks} ticks of {tick_s} s; what follows a choice is waited for at most "
                         f"{WINDOW_MAX} ticks (arithmetic.md, 16n)")
    return ticks


@dataclass(frozen=True)
class Settings:
    window: int                             # in ticks
    word_weights: tuple = ()                # per feedback source of the output, in the device's order

    def blob(self):
        """As a bundle holds them (bundle.md, 19)."""
        return struct.pack(f"<{1 + len(self.word_weights)}I", self.window, *self.word_weights)

    @classmethod
    def read(cls, blob):
        if not blob or len(blob) % 4:
            raise ValueError(f"an outcome's settings are a window and a weight a feedback source, uint32 each, not {len(blob)} bytes")
        window, *weights = struct.unpack(f"<{len(blob) // 4}I", blob)
        return cls(window, tuple(weights))

    def check(self, sources):
        """Refused unless it is one for an output of so many feedback sources."""
        if not 1 <= self.window <= WINDOW_MAX or len(self.word_weights) != sources \
                or not all(1 <= w <= UNITS_MAX for w in self.word_weights):
            raise ValueError(f"an outcome of an output with {sources} feedback sources has a window of 1 to {WINDOW_MAX} ticks and "
                             f"a weight of 1 to {UNITS_MAX} for each, not {self.window} and {list(self.word_weights)}")
