"""arithmetic.md section 10: the head, its probabilities and the confidence byte."""
import re
from pathlib import Path

import numpy as np

from n3.head import EXP_TABLE, Head, head_logits, quantise_head, read_head


def test_the_exp_table_is_the_rule():
    assert len(EXP_TABLE) == 256 and EXP_TABLE[0] == 65535 and EXP_TABLE[16] == 24109 and EXP_TABLE[255] == 0
    assert (np.diff(EXP_TABLE) <= 0).all()


def test_the_integer_head_decides_like_the_float_head():
    rng = np.random.default_rng(0)
    w, b, scale = rng.normal(size=(216, 10)), rng.normal(size=10), 0.013
    units = rng.integers(0, 256, (500, 216))
    head = quantise_head(w, b, scale)
    assert head.weights.dtype == np.int8 and np.abs(head.weights).max() == 127 and head.bias.dtype == np.int32
    assert (head_logits(head, units).argmax(1) == (units * scale @ w + b).argmax(1)).mean() > 0.98


def test_probabilities_and_confidence_follow_the_softmax():
    rng = np.random.default_rng(1)
    w, b, scale = 0.3 * rng.normal(size=(20, 5)), rng.normal(size=5), 0.05
    units = rng.integers(0, 256, (300, 20))
    head = quantise_head(w, b, scale)
    cls, confidence, probs = read_head(head, head_logits(head, units))
    real = head_logits(head, units) * head.prob_mult / 2 ** head.prob_shift / 16      # the integer logits, in nats
    assert np.abs(real - (units * scale @ w + b)).max() < 0.5                         # close to the float head's
    soft = np.exp(real - real.max(1, keepdims=True))
    soft /= soft.sum(1, keepdims=True)
    top = np.sort(soft, 1)
    assert np.abs(probs / 255 - soft).max() < 0.03 and np.abs(probs.sum(1) - 255).max() <= 3
    assert np.abs(confidence / 255 - (top[:, -1] - top[:, -2])).max() < 0.03 and (cls == head_logits(head, units).argmax(1)).all()


def test_the_probability_rule_is_the_integer_formula():
    head = Head(np.zeros((1, 3), np.int8), np.zeros(3, np.int32), prob_mult=40000, prob_shift=12)
    logits = np.array([[100, 90, -500]])
    steps = [min(255, (gap * 40000 + 2048) >> 12) for gap in (0, 10, 600)]
    e = [int(EXP_TABLE[t]) for t in steps]
    cls, confidence, probs = read_head(head, logits)
    assert probs.tolist() == [[(v * 255 + sum(e) // 2) // sum(e) for v in e]]
    assert confidence.tolist() == [((65535 - e[1]) * 255 + sum(e) // 2) // sum(e)] and cls.tolist() == [0]


def test_equal_leaders_have_no_confidence_and_the_lowest_wins():
    head = Head(np.zeros((1, 3), np.int8), np.zeros(3, np.int32), prob_mult=40000, prob_shift=12)
    cls, confidence, _ = read_head(head, np.array([[7, 50, 50]]))
    assert cls.tolist() == [1] and confidence.tolist() == [0]


def test_the_c_runtime_carries_the_same_table():
    header = Path(__file__).resolve().parents[2] / "runtime" / "n3" / "src" / "n3_exp_table.h"
    body = header.read_text().split("{", 1)[1].split("}", 1)[0]
    assert [int(v) for v in re.findall(r"\d+", body)] == EXP_TABLE.tolist()
