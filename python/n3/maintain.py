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


def drift_from_distance(distance, n):
    """Section 14: D over n canaries as the drift byte (mean total-variation distance in 1/255)."""
    return min(255, (distance + n) // (2 * n))


def drift_byte(now, recorded):
    """Mean total-variation distance between probability rows, in 1/255."""
    return drift_from_distance(int(np.abs(np.asarray(now, np.int64) - recorded).sum()), len(recorded))


def canary_distance(core, head, canaries, first, count):
    """Section 14, the measurement: the part of D over canaries first .. first + count - 1, through `core`. Reads
    only its arguments, so it can run anywhere (section 16d)."""
    n = len(canaries.recorded)
    if count < 1 or first < 0 or first + count > n:
        raise ValueError(f"canaries {first} to {first + count - 1} are not among the {n}")
    now = head_probabilities(core, head, canaries.inputs[first:first + count])
    return int(np.abs(np.asarray(now, np.int64) - canaries.recorded[first:first + count]).sum())


def canary_drift(core, head, canaries):
    n = len(canaries.recorded)
    return drift_from_distance(canary_distance(core, head, canaries, 0, n), n)
