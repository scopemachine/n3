"""The node's own head on one of its front's ports: class, probabilities and confidence (spec/arithmetic.md, section 10)."""
import math
from dataclasses import dataclass

import numpy as np

from n3.quant import INT32_MAX, INT32_MIN, fixed_point_u16, round_half_away

EXP_TABLE = np.array([math.floor(65535 * math.exp(-t / 16) + 0.5) for t in range(256)], np.int64)
_T_MAX, _ONE, _NATS_PER_STEP = 255, 65535, 16.0


@dataclass(frozen=True)
class Head:
    weights: np.ndarray     # int8 (units, classes)
    bias: np.ndarray        # int32 (classes,)
    prob_mult: int
    prob_shift: int
    port: int = 0           # the port it reads (protocol.md id); 0 = the front's first port


def quantise_head(w, b, unit_scale):
    """A float head (w (units, classes), b) on real port values -> the integer head on port units."""
    effective = np.asarray(w, np.float64) * unit_scale
    scale = np.abs(effective).max() / 127.0
    if not scale > 0:
        raise ValueError("a head needs a weight that is not zero")
    return Head(round_half_away(effective / scale).astype(np.int8),
                round_half_away(np.asarray(b, np.float64) / scale).astype(np.int32), *fixed_point_u16(_NATS_PER_STEP * scale))


def head_logits(head, units):
    """The units of the head's port (n, units) -> logits (n, classes)."""
    logits = np.asarray(units, np.int64) @ head.weights.astype(np.int64) + head.bias
    if logits.size and (logits.min() < INT32_MIN or logits.max() > INT32_MAX):
        raise OverflowError("a head logit does not fit int32")
    return logits


def read_head(head, logits):
    """Logits (n, classes) -> (class (n,), confidence (n,) in 1/255, probabilities (n, classes) in 1/255)."""
    gap = logits.max(1, keepdims=True) - logits
    steps = np.minimum(_T_MAX, (gap * head.prob_mult + (1 << (head.prob_shift - 1))) >> head.prob_shift)
    e = EXP_TABLE[steps]
    total = e.sum(1, keepdims=True)
    second = np.sort(e, 1)[:, -2] if e.shape[1] > 1 else np.zeros(len(e), np.int64)
    confidence = ((_ONE - second) * 255 + total[:, 0] // 2) // total[:, 0]
    return logits.argmax(1), confidence, (e * 255 + total // 2) // total
