"""arithmetic.md section 16e: a resolver that learns from corrections, the reader of an output (bundle.md, 15)."""
from dataclasses import replace

import numpy as np
import pytest

from n3.bundle import read_bundle
from n3.calibration import table_of
from n3.policy import ResolverPolicy
from n3.reader import T, W_MAX, Learning, Readout
from n3.receiver import Receiver, SenderTable
from n3.resolver import NO_DECISION, Resolver, ResolverParts, from_bundle, to_bundle
from n3.runtime import NodeRuntime
from tests.helpers import bank_demo, light

READER = 21


def light_node():
    """bank_demo's leaky-bank node without a head: its readers decide."""
    return replace(bank_demo()[0], head=None, canaries=None, shadow=None)


def reader_parts(node_parts, learning=Learning(), classes=2):
    table = SenderTable(node_parts.policy.sender_id, 0, *table_of(node_parts.calibration))
    units = len(table.gain)
    return ResolverParts(Receiver((table,), np.zeros((units, classes), np.int8), np.zeros(classes, np.int32)),
                         ResolverPolicy(READER, 1, 20, 20), learning)


def run(node_parts, parts, stream, wish=None, press=lambda t: True):
    """The node and its reader on one device: the reader hears the node's message the same tick. With `wish`
    (stream -> class per tick), a press says "wrong" whenever the reader is wrong and `press(t)` lets it."""
    node, reader, decisions, presses = NodeRuntime(node_parts), Resolver(parts), [], 0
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
    parts = reader_parts(light_node(), Learning(rebase_shift=12, step=64))
    back = from_bundle(to_bundle(parts))
    assert back.learning == Learning(rebase_shift=12, step=64)
    assert from_bundle(to_bundle(replace(parts, learning=None))).learning is None


@pytest.mark.parametrize("bad", [dict(step=0), dict(step=257), dict(rebase_shift=17)])
def test_a_learning_out_of_range_is_refused(bad):
    with pytest.raises(ValueError):
        Learning(**bad)


def test_a_damaged_learning_section_is_refused():
    parts = reader_parts(light_node())
    data = bytearray(to_bundle(parts))
    data[-3] = 1                                                        # natural, with a step
    with pytest.raises(ValueError):
        read_bundle(bytes(data))


# --- the rule -------------------------------------------------------------------------------------------------------

def spec_input(features, shift):
    """Section 16e's input with plain integers, tick by tick."""
    out, m, d = [], None, None
    for f in features:
        F = [int(v) * 256 for v in f]
        if m is None:
            m, d = list(F), [64 * 256] * len(F)
        m = [mi + ((Fi - mi) >> shift) for mi, Fi in zip(m, F)]
        d = [di + ((abs(Fi - mi) - di) >> shift) for di, Fi, mi in zip(d, F, m)]
        row = []
        for Fi, mi, di in zip(F, m, d):
            num, den = (Fi - mi) * 64, max(di, 4 * 256)
            q = abs(num) // den * (1 if num >= 0 else -1)
            row.append(max(-511, min(511, q)))
        out.append(row)
    return out


def test_rebasing_follows_the_spec_tick_by_tick():
    rng = np.random.default_rng(3)
    features = rng.integers(-511, 512, (300, 5)) // np.array([1, 4, 16, 64, 511])
    readout = Readout(np.zeros((5, 2), np.int8), np.zeros(2, np.int32), Learning(rebase_shift=4))
    assert [readout.input(f).tolist() for f in features] == spec_input(features, 4)


def test_not_rebased_the_input_is_the_features():
    readout = Readout(np.zeros((3, 2), np.int8), np.zeros(2, np.int32), Learning())
    assert readout.input(np.array([5, -7, 511])).tolist() == [5, -7, 511]


def test_it_starts_from_the_fitted_readout_scaled_and_saturated():
    readout = Readout(np.array([[1, -2]], np.int8), np.array([3, -(2 ** 30)], np.int32), Learning())
    assert readout.weights.tolist() == [[2 ** 14, -2 ** 15]] and readout.bias.tolist() == [3 * 2 ** 14, -W_MAX]


def rounding_of(x):
    """Each weight rounds by at most a half: the logit by half the input's magnitudes, the bias's included."""
    return (int(np.abs(x).sum()) + 64) // 2 + 1


def test_a_full_step_makes_the_corrected_moment_read_right_at_once():
    readout = Readout(np.zeros((4, 2), np.int8), np.zeros(2, np.int32), Learning(step=256))
    x = np.array([64, -30, 200, 0])
    assert readout.decide(x) == 0
    assert readout.correct(x, 0, 1)
    logits, rounding = readout.logits(x), rounding_of(x)
    assert readout.decide(x) == 1 and abs(logits[1] - T) <= rounding and abs(logits[0]) <= rounding


def test_a_partial_step_removes_its_share_of_the_error():
    readout = Readout(np.zeros((4, 2), np.int8), np.zeros(2, np.int32), Learning(step=64))
    x = np.array([64, -30, 200, 0])
    readout.correct(x, 0, 1)
    assert abs(readout.logits(x)[1] - T // 4) <= rounding_of(x)


def test_only_a_mistake_changes_the_readout():
    readout = Readout(np.zeros((2, 2), np.int8), np.zeros(2, np.int32), Learning())
    x = np.array([10, 20])
    assert not readout.correct(x, 1, 1) and not readout.correct(x, NO_DECISION, 1)
    assert not readout.weights.any() and not readout.bias.any()


def test_weights_saturate():
    readout = Readout(np.zeros((1, 2), np.int8), np.zeros(2, np.int32), Learning())
    for _ in range(50):
        readout.correct(np.array([1]), readout.decide(np.array([1])), 1 - readout.decide(np.array([1])))
    assert np.abs(readout.weights).max() <= W_MAX and np.abs(readout.bias).max() <= W_MAX


# --- a resolver that learns -----------------------------------------------------------------------------------------

def test_wrong_names_the_other_class_of_two_and_needs_a_decision():
    node_parts = light_node()
    reader = Resolver(reader_parts(node_parts))
    assert not reader.wrong()                                           # no decision yet
    _, decisions, _ = run(node_parts, reader_parts(node_parts), light(5))
    assert decisions == [0] * 5                                         # the empty readout reads its first class
    with pytest.raises(ValueError, match="two classes"):
        Resolver(reader_parts(node_parts, classes=3)).wrong()


def test_a_reader_without_learning_decides_as_before():
    node_parts = light_node()
    parts = replace(reader_parts(node_parts, learning=None), receiver=replace(
        reader_parts(node_parts).receiver, bias=np.array([0, 5], np.int32)))
    _, decisions, _ = run(node_parts, parts, light(5))
    assert decisions == [1] * 5
    with pytest.raises(ValueError, match="learn"):
        Resolver(parts).wrong()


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
    from n3.device import Device
    node_parts = light_node()
    node, reader = NodeRuntime(node_parts), Resolver(reader_parts(node_parts))
    device = Device(40, nodes=[node], resolvers=[reader])
    steady = np.full((300, 1, 1), 120, np.uint8)
    decisions = [device.step({node_parts.policy.sender_id: x}).resolvers[READER].decision for x in steady]
    assert NO_DECISION not in decisions
