"""The vectors' reader types: for the labels board, one that learns by steps, beside the reader of examples its
device keeps for its other output; for the acting board, one that hears the quicker views alone."""
import numpy as np

from n3e.v1 import Reader, Steps

DARK, BRIGHT = 800, 3000      # readings of a light sensor
SETTLED = 60                  # ticks for the slowest unit to settle
CONFIRM = 0.25                # a press on a right decision removes a quarter of its error (decision 64)


class Corrected(Reader):
    def learning(self, build):
        return Steps(rebase_s=0, confirm_step=CONFIRM)

    def readout(self, build):
        """Its idea before anyone presses, on when it is dark: each unit votes for the light it reads higher in, dark or
        bright, and the votes are even half way (arithmetic.md, 16e)."""
        dark, bright = (np.concatenate([build.features(view, [light] * SETTLED)[-1] for view in build.views])
                        for light in (DARK, BRIGHT))
        votes = np.sign(dark - bright).astype(np.int8)
        even = int(votes @ (dark + bright)) // 2
        return np.stack([-votes, votes], 1), np.array([even, -even], np.int32)


class Quick(Reader):
    """The quicker view of each light: a slower one still settles while a person drives, when the gate's reference is
    taken (arithmetic.md, 16l)."""

    def hears(self, build):
        return tuple(name for name in build.views if name.endswith("-quick"))
