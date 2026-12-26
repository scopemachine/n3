"""arithmetic.md section 16e: a reader that learns from corrections (bundle.md, 15)."""
from dataclasses import replace

import numpy as np
import pytest

from n3.bundle import read_bundle
from n3.calibration import table_of
from n3.message import KIND_PORTS, SENDER_NODE, Header, build_message
from n3.policy import ResolverPolicy
from n3.reader import NATURAL, Learning
from n3.receiver import Receiver, SenderTable
from n3.parts import ReaderParts, reader_from_bundle as from_bundle, reader_to_bundle as to_bundle
from n3.runtime import NO_DECISION
from tests.helpers import bank_demo, light, on_runtime

READER, SENDER = 21, 4
W_MAX = T = 1 << 22                 # a weight's bound and the target logit (arithmetic.md, 16e)
X_BIAS = 64                         # the bias's input


def light_node():
    """bank_demo's leaky-bank node: its readers decide."""
    return bank_demo()[0]


def reader_parts(node_parts, learning=Learning(), classes=2):
    table = SenderTable(node_parts.policy.sender_id, 0, *table_of(node_parts.calibration))
    units = len(table.gain)
    return ReaderParts(Receiver((table,), np.zeros((units, classes), np.int8), np.zeros(classes, np.int32)),
                         ResolverPolicy(READER, 1, 20, 20), learning)


def run(node_parts, parts, stream, wish=None, press=lambda t: True):
    """The node and its reader on one device: the reader hears the node's message the same tick. With `wish`
    (stream -> class per tick), a press says "wrong" whenever the reader is wrong and `press(t)` lets it."""
    node, reader, decisions, presses = on_runtime(node_parts), on_runtime(parts), [], 0
    for t, x in enumerate(stream):
        out = node.sense(x)
        node.listen()
        node.finish()
        reader.step([out] if out else [])
        decisions.append(reader.decision)
        if wish is not None and reader.decision not in (NO_DECISION, wish[t]) and press(t):
            presses += reader.wrong()
    return reader, decisions, presses


# --- the bundle -----------------------------------------------------------------------------------------------------

def test_a_reader_reads_back_with_its_learning():
    parts = reader_parts(light_node(), Learning(rebase_shift=12, step=64, confirm=32))
    back = from_bundle(to_bundle(parts))
    assert back.learning == Learning(rebase_shift=12, step=64, confirm=32)
    assert from_bundle(to_bundle(replace(parts, learning=None))).learning is None


@pytest.mark.parametrize("bad", [dict(step=0), dict(step=257), dict(rebase_shift=17), dict(confirm=-1),
                                 dict(confirm=257), dict(step=0, kind=NATURAL, confirm=1)])
def test_a_learning_out_of_range_is_refused(bad):
    with pytest.raises(ValueError):
        Learning(**bad)


def wide_reader(units_per_sender):
    """A reader of corrections over one sender a group, every feature held at 511, the largest, and its messages."""
    ids = range(30, 30 + len(units_per_sender))
    tables = tuple(SenderTable(i, group, np.zeros(units, np.uint16), np.full(units, 16 * 511, np.int16))
                   for group, (i, units) in enumerate(zip(ids, units_per_sender)))
    features = sum(units_per_sender)
    parts = ReaderParts(Receiver(tables, np.zeros((features, 2), np.int8), np.zeros(2, np.int32)),
                        ResolverPolicy(READER, 1, 20, 20), Learning())
    heard = [build_message(Header(i, SENDER_NODE, 0, KIND_PORTS, 0), [(1, np.zeros(units, np.int64))])
             for i, units in zip(ids, units_per_sender)]
    return on_runtime(parts), heard


def test_a_reader_of_corrections_reads_at_most_4096_features():
    """16e: at 4,096 features, with every weight and bias at its bound and every input at 511, a correction's terms
    reach 2^63 - 2^54 and are exact; one feature more is refused."""
    reader, heard = wide_reader([128] * 32)
    reader.step(heard)
    for j in range(4096):
        reader._state.weights[2 * j], reader._state.weights[2 * j + 1] = -W_MAX, W_MAX
    reader._state.bias[0], reader._state.bias[1] = -W_MAX, W_MAX
    assert reader.step(heard).decision == 1
    assert reader.correct(0) == 1

    def saturated(v):
        return max(-W_MAX, min(W_MAX, v))

    def rdiv(n, d):
        return (abs(n) + d // 2) // d * (1 if n >= 0 else -1)

    squares = 4096 * 511 ** 2 + X_BIAS ** 2
    for c, side in ((0, -1), (1, 1)):
        error = (T if c == 0 else 0) - side * W_MAX * (1 + 4096 * 511)
        weight = saturated(side * W_MAX + rdiv(256 * 511 * error, 256 * squares))
        assert np.all(reader.readout.weights[:, c] == weight)
        assert reader.readout.bias[c] == saturated(side * W_MAX + rdiv(256 * X_BIAS ** 2 * error, 256 * squares))
    with pytest.raises(ValueError, match="N3_ERR_BUNDLE"):
        wide_reader([128] * 32 + [1])


def test_a_damaged_learning_section_is_refused():
    parts = reader_parts(light_node())
    data = bytearray(to_bundle(parts))
    data[-7] = 1                                                        # natural, with a step
    with pytest.raises(ValueError):
        read_bundle(bytes(data))
    data = bytearray(to_bundle(parts))
    data[-1] = 1                                                        # a reserved byte
    with pytest.raises(ValueError):
        read_bundle(bytes(data))


# --- the rule -------------------------------------------------------------------------------------------------------

def spec_input(features, shift):
    """Section 16e's input with plain integers, tick by tick: m and d kept with `shift` more bits, as a and e."""
    out, a, e = [], None, None
    for f in features:
        F = [int(v) * 256 for v in f]
        if a is None:
            a, e = [Fi << shift for Fi in F], [(64 * 256) << shift] * len(F)
        a = [ai + Fi - (ai >> shift) for ai, Fi in zip(a, F)]
        m = [ai >> shift for ai in a]
        e = [ei + abs(Fi - mi) - (ei >> shift) for ei, Fi, mi in zip(e, F, m)]
        d = [ei >> shift for ei in e]
        row = []
        for Fi, mi, di in zip(F, m, d):
            num, den = (Fi - mi) * 64, max(di, 4 * 256)
            q = abs(num) // den * (1 if num >= 0 else -1)
            row.append(max(-511, min(511, q)))
        out.append(row)
    return out


def fed_parts(gains, offsets, learning=Learning(), classes=2, weights=None, bias=None):
    """A reader of one sender whose feature j is (code_j x gains[j] + offsets[j] + 8) >> 4, a table's z (16b), so a test
    chooses its input."""
    units = len(gains)
    table = SenderTable(SENDER, 0, np.asarray(gains, np.uint16), np.asarray(offsets, np.int16))
    weights = np.zeros((units, classes), np.int8) if weights is None else np.asarray(weights, np.int8)
    bias = np.zeros(classes, np.int32) if bias is None else np.asarray(bias, np.int32)
    return ReaderParts(Receiver((table,), weights, bias), ResolverPolicy(READER, 1, 20, 20), learning)


def holding(x, **kwargs):
    """A reader whose features stay at x whatever the codes."""
    return on_runtime(fed_parts([0] * len(x), [16 * int(v) for v in x], **kwargs))


def ports(codes, sequence=0):
    return build_message(Header(SENDER, SENDER_NODE, sequence % 65536, KIND_PORTS, 0), [(1, np.asarray(codes))])


def logits(reader, x):
    readout = reader.readout
    return readout.bias.astype(np.int64) + np.asarray(x, np.int64) @ readout.weights.astype(np.int64)


def test_rebasing_follows_the_spec_tick_by_tick():
    scale = np.array([64, 16, 4, 1, 0])
    reader = on_runtime(fed_parts(16 * scale, -128 * scale, Learning(rebase_shift=4)))
    codes = np.random.default_rng(3).integers(0, 16, (300, len(scale)))
    inputs = []
    for t, c in enumerate(codes):
        reader.step([ports(c, t)])
        inputs.append(reader.input.tolist())
    assert inputs == spec_input(np.clip(scale * (codes - 8), -511, 511), 4)


def test_not_rebased_the_input_is_the_features():
    reader = holding([5, -7, 511], classes=2)
    reader.step([ports([0, 0, 0])])
    assert reader.input.tolist() == [5, -7, 511]


def test_it_starts_from_the_fitted_readout_scaled_and_saturated():
    readout = on_runtime(fed_parts([0], [0], weights=[[1, -2]], bias=[3, -(2 ** 30)])).readout
    assert readout.weights.tolist() == [[2 ** 14, -2 ** 15]] and readout.bias.tolist() == [3 * 2 ** 14, -W_MAX]


def rounding_of(x):
    """Each weight rounds by at most a half: the logit by half the input's magnitudes, the bias's included."""
    return (int(np.abs(x).sum()) + 64) // 2 + 1


def test_a_full_step_makes_the_corrected_moment_read_right_at_once():
    x = [64, -30, 200, 0]
    reader = holding(x, learning=Learning(step=256))
    assert reader.step([ports([0] * 4)]).decision == 0
    assert reader.correct(1) == 1
    after, rounding = logits(reader, x), rounding_of(x)
    assert abs(after[1] - T) <= rounding and abs(after[0]) <= rounding
    assert reader.step([ports([0] * 4, 1)]).decision == 1


def test_a_partial_step_removes_its_share_of_the_error():
    x = [64, -30, 200, 0]
    reader = holding(x, learning=Learning(step=64))
    reader.step([ports([0] * 4)])
    reader.correct(1)
    assert abs(logits(reader, x)[1] - T // 4) <= rounding_of(x)


def test_a_confirmation_moves_the_moment_toward_the_class_it_already_reads():
    """arithmetic.md, 16e (decision 64): the confirm step in place of the step, the decision kept."""
    x = [64, -30, 200, 0]
    reader = holding(x, learning=Learning(step=256, confirm=64))
    assert reader.step([ports([0] * 4)]).decision == 0
    assert reader.correct(0) == 1
    after = logits(reader, x)
    assert abs(after[0] - T // 4) <= rounding_of(x) and abs(after[1]) <= rounding_of(x)
    assert reader.step([ports([0] * 4, 1)]).decision == 0


def test_only_a_mistake_changes_the_readout():
    reader = holding([10, 20])
    assert reader.correct(1) == 0                                       # no decision yet
    reader.step([ports([0, 0])])
    assert reader.decision == 0 and reader.correct(0) == 0
    assert not reader.readout.weights.any() and not reader.readout.bias.any()


def test_weights_saturate():
    reader = holding([1])
    for t in range(50):
        reader.step([ports([0], t)])
        reader.wrong()
    assert np.abs(reader.readout.weights).max() <= W_MAX and np.abs(reader.readout.bias).max() <= W_MAX


def test_wrong_names_the_other_class_of_two_and_needs_a_decision():
    node_parts = light_node()
    reader = on_runtime(reader_parts(node_parts))
    assert not reader.wrong()                                           # no decision yet
    _, decisions, _ = run(node_parts, reader_parts(node_parts), light(5))
    assert decisions == [0] * 5                                         # the empty readout reads its first class
    with pytest.raises(ValueError, match="N3_ERR_ARGUMENT"):
        on_runtime(reader_parts(node_parts, classes=3)).wrong()


def test_a_reader_without_learning_decides_as_before():
    node_parts = light_node()
    parts = replace(reader_parts(node_parts, learning=None), receiver=replace(
        reader_parts(node_parts).receiver, bias=np.array([0, 5], np.int32)))
    _, decisions, _ = run(node_parts, parts, light(5))
    assert decisions == [1] * 5
    with pytest.raises(ValueError, match="N3_ERR_MISSING"):
        on_runtime(parts).wrong()


# --- a reset (decisions 45 and 52): the past weighs one day of presses -----------------------------------------

def test_a_reset_scales_the_readout_to_weigh_one_day_of_presses():
    reader = on_runtime(fed_parts([0], [0], weights=[[1, -2]], bias=[3, -1]))
    before = reader.readout
    reader.reset(2)
    after = reader.readout
    assert after.weights.tolist() == [[2 ** 13, -2 ** 14]] and after.bias.tolist() == [3 * 2 ** 13, -2 ** 13]
    assert (after.weights * 2).tolist() == before.weights.tolist() and (after.bias * 2).tolist() == before.bias.tolist()


def test_a_reset_with_a_day_of_one_keeps_the_readout():
    reader = holding([10, 20], learning=Learning(step=256))
    reader.step([ports([0, 0])])
    reader.wrong()
    before = reader.readout
    reader.reset(1)
    assert reader.readout.weights.tolist() == before.weights.tolist()
    assert reader.readout.bias.tolist() == before.bias.tolist()


def test_a_reset_needs_a_whole_day_of_at_least_one_press():
    with pytest.raises(ValueError, match="N3_ERR_ARGUMENT"):
        holding([10, 20]).reset(0)


def test_a_reset_refuses_a_reader_without_learning():
    node_parts = light_node()
    with pytest.raises(ValueError, match="N3_ERR_MISSING"):
        on_runtime(replace(reader_parts(node_parts, learning=None))).reset(3)


def test_a_reader_learns_on_when_dark_from_presses():
    """The light switches between dim and bright every 40 ticks; the wish: the LED on (1) when dim. Presses come
    when the reader is wrong, at most one in ten ticks (someone noticing): the reader must follow within a few."""
    node_parts, stream = light_node(), light(1600, seed=21)
    wish = (stream[:, 0, 0] < 120).astype(int)
    rng = np.random.default_rng(0)
    reader, decisions, presses = run(node_parts, reader_parts(node_parts), stream, wish, lambda t: rng.random() < 0.1)
    late = np.array(decisions[800:]) == wish[800:]
    assert presses <= 20 and late.mean() > 0.95, (presses, late.mean())


def test_a_reader_on_its_nodes_device_keeps_a_silent_node_fresh_through_the_devices_heartbeat():
    """arithmetic.md 16c: a device's components hear its heartbeat the tick after, as any listener does; a node that
    stays silent in steady light is still read."""
    from n3.runtime import Device
    node_parts = light_node()
    node, reader = on_runtime(node_parts), on_runtime(reader_parts(node_parts))
    device = Device(40, nodes=[node], readers=[reader])
    steady = np.full((300, 1, 1), 120, np.uint8)
    decisions = [device.step({node_parts.policy.sender_id: x}).readers[READER].decision for x in steady]
    assert NO_DECISION not in decisions


def test_a_reader_of_more_classes_than_the_old_cap_decides():
    """Decision 71: a reader's readout is sized by its bundle, so 40 classes decide and correct."""
    parts = fed_parts([1], [16 * 8], Learning(), classes=40,
                      weights=np.zeros((1, 40), np.int8))
    reader = on_runtime(parts)
    assert reader._reader.receiver.n_classes == 40
    assert reader.step([]).decision in (NO_DECISION, 0)
