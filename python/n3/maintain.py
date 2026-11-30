"""Maintenance on the device (spec/arithmetic.md, section 14): canaries tell a node its front has drifted; the
remedy is rollback to the shadow front (n3.runtime). Protected adaptation itself is host side and not ported yet."""
from dataclasses import dataclass

import numpy as np

from n3.front import port_units, run_front
from n3.head import head_logits, read_head

DRIFT_THRESHOLD = 26        # 0.103 × 255 (E1c; fitted on the float pipeline)


STEPS_MAX = 256             # a canary's inputs, as one byte gives them (bundle.md, 12)


@dataclass(frozen=True)
class Canaries:
    inputs: np.ndarray      # uint8 (n × steps, h, w), or (n × steps, h, w, c): each canary's inputs in order
    recorded: np.ndarray    # uint8 (n, classes): the head's probabilities after each canary's last input
    threshold: int = DRIFT_THRESHOLD
    steps: int = 1          # L, inputs per canary; 1 for a front that keeps no state

    def __post_init__(self):
        if not 1 <= self.steps <= STEPS_MAX or len(self.inputs) != len(self.recorded) * self.steps:
            raise ValueError(f"{len(self.inputs)} inputs are not {self.steps} steps for each of "
                             f"{len(self.recorded)} canaries (1 to {STEPS_MAX} steps)")


def head_probabilities(front, head, inputs, steps=1):
    """Per canary of `steps` inputs, the head's probabilities after its last, each canary run from a fresh state of
    its own (front.md, 6). A front with no state needs only each canary's last input."""
    inputs = np.asarray(inputs)
    if not front.declared.state_bytes:
        units = run_front(front, inputs[steps - 1::steps])
    else:
        runs = [run_front(front, inputs[k:k + steps]) for k in range(0, len(inputs), steps)]
        units = tuple(np.concatenate([run[i][-1:] for run in runs]) for i in range(len(front.declared.ports)))
    return read_head(head, head_logits(head, port_units(front, units, head.port)))[2]


def record_canaries(front, head, inputs, threshold=DRIFT_THRESHOLD, steps=1):
    if steps > 1 and not front.declared.state_bytes:
        raise ValueError("canaries of several steps need a front that keeps a state (bundle.md, 12)")
    inputs = np.asarray(inputs, np.uint8)
    return Canaries(inputs, head_probabilities(front, head, inputs, steps).astype(np.uint8), threshold, steps)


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
    steps = canaries.steps
    now = head_probabilities(front, head, canaries.inputs[first * steps:(first + count) * steps], steps)
    return int(np.abs(np.asarray(now, np.int64) - canaries.recorded[first:first + count]).sum())


def canary_drift(front, head, canaries):
    n = len(canaries.recorded)
    return drift_from_distance(canary_distance(front, head, canaries, 0, n), n)
