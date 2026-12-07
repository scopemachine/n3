"""The demo's reader types: for the labels board, one that learns from corrections alone, beside the natural reader its
device keeps for its other output; for the acting board, one that hears the quicker views alone."""
from n3.v1 import Corrections, ReaderV1

STEP = 0.5          # half of the error on the corrected moment
CONFIRM = 0.25      # a quarter of it on a confirmed one (decision 64)


class Corrected(ReaderV1):
    def learning(self, build):
        return Corrections(STEP, rebase_s=0, confirm_step=CONFIRM)


class Quick(ReaderV1):
    """The quicker view of each light: a slower one still settles while a person drives, when the gate's reference is
    taken (arithmetic.md, 16l)."""

    def hears(self, build):
        return tuple(name for name in build.nodes if name.endswith("-quick"))
