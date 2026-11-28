"""Maintenance on the device (spec/arithmetic.md, section 14): canaries tell a node its front has drifted; the
remedy is rollback to the shadow front (n3.runtime). Protected adaptation itself is host side and not ported yet."""
from dataclasses import dataclass

import numpy as np

from n3.front import port_units, run_front
from n3.head import head_logits, read_head

DRIFT_THRESHOLD = 26        # 0.103 × 255 (E1c; fitted on the float pipeline)


@dataclass(frozen=True)
class Canaries:
    inputs: np.ndarray      # uint8 (n, h, w), or (n, h, w, c)
    recorded: np.ndarray    # uint8 (n, classes): the head's probabilities when recorded
    threshold: int = DRIFT_THRESHOLD


def head_probabilities(front, head, inputs):
    return read_head(head, head_logits(head, port_units(front, run_front(front, inputs), head.port)))[2]


def record_canaries(front, head, inputs, threshold=DRIFT_THRESHOLD):
    return Canaries(np.asarray(inputs, np.uint8), head_probabilities(front, head, inputs).astype(np.uint8), threshold)


def drift_from_distance(distance, n):
    """Section 14: D over n canaries as the drift byte (mean total-variation distance in 1/255)."""
    return min(255, (distance + n) // (2 * n))


def drift_byte(now, recorded):
    """Mean total-variation distance between probability rows, in 1/255."""
    return drift_from_distance(int(np.abs(np.asarray(now, np.int64) - recorded).sum()), len(recorded))


def canary_distance(front, head, canaries, first, count):
    """Section 14, the measurement: the part of D over canaries first .. first + count - 1, through `front`. Reads
    only its arguments, so it can run anywhere (section 16d)."""
    n = len(canaries.recorded)
    if count < 1 or first < 0 or first + count > n:
        raise ValueError(f"canaries {first} to {first + count - 1} are not among the {n}")
    now = head_probabilities(front, head, canaries.inputs[first:first + count])
    return int(np.abs(np.asarray(now, np.int64) - canaries.recorded[first:first + count]).sum())


def canary_drift(front, head, canaries):
    n = len(canaries.recorded)
    return drift_from_distance(canary_distance(front, head, canaries, 0, n), n)
