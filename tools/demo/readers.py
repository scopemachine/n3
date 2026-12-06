"""The labels board's reader type: one that learns from corrections alone, beside the natural reader its device keeps
for its other output."""
from n3.v1 import Corrections, ReaderV1

STEP = 0.5          # half of the error on the corrected moment
CONFIRM = 0.25      # a quarter of it on a confirmed one (decision 64)


class Corrected(ReaderV1):
    def learning(self, build):
        return Corrections(STEP, rebase_s=0, confirm_step=CONFIRM)
