"""arithmetic.md 16l at the most features a reader that acts reads: its largest products still say what they mean."""
import numpy as np
import pytest

from n3e.message import KIND_PORTS, SENDER_VIEW, Header, build_message
from n3e.parts import ReaderParts, reader_to_bundle
from n3e.policy import ResolverPolicy
from n3e.reader import ACT_FEATURES, Act, Learning
from n3e.receiver import Receiver, SenderTable
from n3e.runtime import Reader

VIEWS, UNITS = 8, ACT_FEATURES // 8
W_MAX, B_MAX, V, X_LIMIT = 1 << 24, 1 << 40, 256, 511
REST, HIGHEST = 8, 15                                   # a code read as 0, and one read past the clamp, as 511
REACH = 32767


def test_it_reads_512_features():
    assert ACT_FEATURES == 512


def widest():
    tables = tuple(SenderTable(4 + g, g, np.full(UNITS, 80 * 16, np.uint16), np.full(UNITS, -8 * 80 * 16, np.int16))
                   for g in range(VIEWS))
    receiver = Receiver(tables, np.zeros((ACT_FEATURES, 1), np.int8), np.zeros(1, np.int32))
    return Reader(reader_to_bundle(ReaderParts(receiver, ResolverPolicy(20, 1, 20, 20), Learning.acts(16, 256),
                                               Act(-REACH, REACH, 0, 0, 100))))


def heard(codes, t):
    return [build_message(Header(4 + g, SENDER_VIEW, t % 65536, KIND_PORTS, 0), [(1, part)])
            for g, part in enumerate(np.asarray(codes).reshape(VIEWS, UNITS))]


def features(codes):
    return np.clip(80 * (np.asarray(codes) - 8), -X_LIMIT, X_LIMIT)


def taught(lesson, targets):
    reader = widest()
    for t, (codes, target) in enumerate(zip(lesson, targets)):
        reader.step(heard(codes, t))
        reader.target(int(target))
    reader.taught()
    return reader


@pytest.mark.parametrize("side", [1, -1])
def test_a_whole_step_reads_its_target_from_as_far_off_as_a_readout_can_be(side):
    reader = taught(np.full((4, ACT_FEATURES), REST), [0] * 4)
    for j in range(ACT_FEATURES):
        reader._state.weights[j] = side * W_MAX
    reader._acting.bias = side * B_MAX
    codes = np.full(ACT_FEATURES, HIGHEST)
    assert reader.step(heard(codes, 4)).acting.value == side * REACH
    assert abs(reader.last_input()[0]) == B_MAX + W_MAX * X_LIMIT * ACT_FEATURES
    reader.target(-side * REACH)
    reader.step(heard(codes, 5))
    rounding = (ACT_FEATURES * X_LIMIT + 1) // 2 + 1    # half a unit of every weight, at the most each can be read by
    assert abs(reader.last_input()[0] + side * REACH * V) <= rounding


def test_it_learns_a_teacher_that_uses_every_feature_and_says_some_twice():
    rng = np.random.default_rng(5)
    lesson = rng.integers(0, 16, (3 * ACT_FEATURES, ACT_FEATURES))
    lesson[:, 100:110] = lesson[:, :10]                 # ten features that say what ten others do
    weights = rng.normal(0, 1, ACT_FEATURES)

    def teacher(codes):
        return np.rint(features(codes) @ weights * 0.5 + 40)

    new = rng.integers(0, 16, (100, ACT_FEATURES))
    new[:, 100:110] = new[:, :10]
    reader = taught(lesson, teacher(lesson))
    said = [reader.step(heard(codes, t)).acting.value for t, codes in enumerate(new)]
    assert np.std(np.array(said) - teacher(new)) <= np.std(teacher(new)) / 200


def test_one_feature_more_does_not_open():
    receiver = Receiver((SenderTable(4, 0, np.full(ACT_FEATURES + 1, 16, np.uint16), np.zeros(ACT_FEATURES + 1, np.int16)),),
                        np.zeros((ACT_FEATURES + 1, 1), np.int8), np.zeros(1, np.int32))
    parts = ReaderParts(receiver, ResolverPolicy(20, 1, 20, 20), Learning.acts(9, 128), Act(-1000, 1000, 0, 0, 0))
    with pytest.raises(ValueError):
        Reader(reader_to_bundle(parts))
