"""Maintenance on the device (spec/arithmetic.md, section 14): canaries tell a node its core has drifted; the
remedy is rollback to the shadow core (n3.runtime). Protected adaptation itself is host side and not ported yet."""
from dataclasses import dataclass

import numpy as np

from n3.core import run_core
from n3.head import head_logits, read_head

DRIFT_THRESHOLD = 26        # 0.103 × 255 (E1c; fitted on the float pipeline)


@dataclass(frozen=True)
class Canaries:
    inputs: np.ndarray      # uint8 (n, h, w)
    recorded: np.ndarray    # uint8 (n, classes): the head's probabilities when recorded
    threshold: int = DRIFT_THRESHOLD


def head_probabilities(core, head, inputs):
    return read_head(head, head_logits(head, run_core(core, inputs)[0]))[2]


def record_canaries(core, head, inputs, threshold=DRIFT_THRESHOLD):
    return Canaries(np.asarray(inputs, np.uint8), head_probabilities(core, head, inputs).astype(np.uint8), threshold)


def drift_byte(now, recorded):
    """Mean total-variation distance between probability rows, in 1/255."""
    n = len(recorded)
    return min(255, (int(np.abs(np.asarray(now, np.int64) - recorded).sum()) + n) // (2 * n))


def canary_drift(core, head, canaries):
    return drift_byte(head_probabilities(core, head, canaries.inputs), canaries.recorded)
