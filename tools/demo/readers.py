"""The demo's reader types: for the labels board, one that learns from corrections alone, beside the natural reader its
device keeps for its other output; for the acting board, one that hears the quicker views alone."""
from n3.v1 import Corrections, ReaderV1

CONFIRM = 0.25      # a press on a right decision removes a quarter of its error (decision 64)


class Corrected(ReaderV1):
    def learning(self, build):
        return Corrections(rebase_s=0, confirm_step=CONFIRM)


class Quick(ReaderV1):
    """The quicker view of each light: a slower one still settles while a person drives, when the gate's reference is
    taken (arithmetic.md, 16l)."""

    def hears(self, build):
        return tuple(name for name in build.nodes if name.endswith("-quick"))
