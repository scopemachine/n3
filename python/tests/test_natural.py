"""arithmetic.md section 16f: natural, a reader's readout refitted from the statistics it keeps (bundle.md, 15)."""
from dataclasses import replace

import numpy as np
import pytest

from n3.bundle import read_bundle
from n3.calibration import table_of
from n3.policy import ResolverPolicy
from n3.reader import NATURAL, P, T, X_BIAS, Learning, Natural, Readout, refit
from n3.receiver import Receiver, SenderTable
from n3.resolver import NO_DECISION, Resolver, ResolverParts, from_bundle, to_bundle
from n3.runtime import NodeRuntime
from tests.helpers import light
from tests.test_reader import light_node, reader_parts, run

ALPHA = 0.1


def natural(shift=0):
    return Learning.natural(rebase_shift=shift)


def rows(n, features, classes, rng, mean=0.0):
    """Inputs as a reader sees them (z units, clamped), correlated like a colony's codes, and a class for each."""
    factors = rng.normal(size=(features, 3))
    z = rng.normal(size=(n, 3)) @ factors.T / np.sqrt(3) + 0.6 * rng.normal(size=(n, features)) + mean
    x = np.clip(np.round(z * 64), -511, 511).astype(np.int64)
    y = np.argmax(x[:, :classes] + 40 * rng.normal(size=(n, classes)), 1)
    return x, y


def folded(x, y, classes, features):
    stats = Natural(features, classes)
    for xi, yi in zip(x, y):
        stats.fold(xi, int(yi))
    return stats


def float_ridge(x, y, classes):
    """Natural's ridge in floats, every class weighing the same (a reader built empty): the reference."""
    u = np.hstack([np.full((len(x), 1), float(X_BIAS)), x.astype(float)])
    present = [c for c in range(classes) if (y == c).any()]
    gram, cross = np.zeros((u.shape[1], u.shape[1])), np.zeros((u.shape[1], classes))
    for c in present:
        uc = u[y == c]
        gram += uc.T @ uc / len(uc) / len(present)
        cross[:, c] = uc.mean(0) / len(present)
    penalty = ALPHA * 64 * 64 * np.eye(len(gram))
    penalty[0, 0] = 0.0
    return np.linalg.solve(gram + penalty, cross)


# --- the bundle -----------------------------------------------------------------------------------------------------

def test_a_natural_reader_reads_back_with_its_kind():
    parts = reader_parts(light_node(), natural(12))
    back = from_bundle(to_bundle(parts)).learning
    assert back == natural(12) and back.kind == NATURAL and back.step == 0


@pytest.mark.parametrize("bad", [dict(kind=NATURAL, step=1), dict(kind=2, step=0), dict(kind=0, step=0)])
def test_a_kind_and_step_that_do_not_go_together_are_refused(bad):
    with pytest.raises(ValueError):
        Learning(**bad)


def test_a_natural_reader_of_more_than_128_features_is_refused():
    with pytest.raises(ValueError, match="128"):
        Readout(np.zeros((129, 2), np.int8), np.zeros(2, np.int32), natural())
    Readout(np.zeros((128, 2), np.int8), np.zeros(2, np.int32), natural())


def test_a_damaged_kind_is_refused():
    data = bytearray(to_bundle(reader_parts(light_node(), natural())))
    data[-3] = 2
    with pytest.raises(ValueError):
        read_bundle(bytes(data))


# --- the statistics -------------------------------------------------------------------------------------------------

def test_folding_keeps_each_class_count_sum_and_gram_of_its_rows_with_the_bias_first():
    rng = np.random.default_rng(1)
    x, y = rows(50, 6, 3, rng)
    stats = folded(x, y, 3, 6)
    u = np.hstack([np.full((50, 1), X_BIAS), x])
    for c in range(3):
        uc = u[y == c]
        assert stats.count[c] == len(uc)
        assert stats.sum[c].tolist() == uc.sum(0).tolist()
        assert stats.gram[c].tolist() == (uc.T @ uc).tolist()


def test_a_class_at_its_limit_folds_no_more():
    stats = Natural(2, 2)
    stats.count[0] = (1 << 31) - 1
    before = stats.sum[0].copy()
    stats.fold(np.array([3, 4]), 0)
    assert stats.count[0] == (1 << 31) - 1 and stats.sum[0].tolist() == before.tolist()


# --- the refit ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("features, classes, mean", [(16, 2, 0.0), (16, 2, 1.5), (64, 4, 0.0), (64, 4, 1.5),
                                                      (128, 6, 0.0), (128, 6, 1.5)])
def test_the_integer_refit_decides_as_the_float_ridge(features, classes, mean):
    rng = np.random.default_rng(features + classes)
    x, y = rows(1500, features, classes, rng, mean)
    weights, bias, _ = refit(folded(x, y, classes, features))
    reference = float_ridge(x, y, classes)
    test, _ = rows(800, features, classes, rng, mean)
    integer = bias[None, :] + test @ weights
    floating = np.hstack([np.full((800, 1), float(X_BIAS)), test]) @ reference
    assert np.mean(integer.argmax(1) == floating.argmax(1)) >= 0.99
    assert np.max(np.abs(integer / T - floating)) <= 0.01 * np.max(np.abs(floating))


def test_the_factors_stay_within_their_bounds_on_hard_statistics():
    """Features at their limits, some constant (no variance: their pivots are the ridge alone), some copies."""
    rng = np.random.default_rng(5)
    x = rng.choice([-511, 511], size=(400, 40)).astype(np.int64)
    x[:, :5] = 511
    x[:, 5:10] = x[:, 10:15]
    y = rng.integers(0, 2, 400)
    weights, bias, factors = refit(folded(x, y, 2, 40))
    L, D = factors
    assert D[0] > 0 and D[1:].min() >= P // 2 and np.abs(L).max() < 1 << 25
    assert np.abs(weights).max() < 1 << 18 and np.abs(bias).max() < 1 << 31


def test_with_nothing_folded_there_is_no_refit():
    assert refit(Natural(4, 2)) is None


def test_a_class_with_no_rows_reads_a_logit_of_zero():
    rng = np.random.default_rng(2)
    x, _ = rows(30, 4, 2, rng)
    weights, bias, _ = refit(folded(x, np.ones(30, int), 2, 4))
    assert not weights[:, 0].any() and bias[0] == 0 and weights[:, 1].any()


def test_counted_classes_weigh_their_rows_and_even_ones_the_same():
    rng = np.random.default_rng(4)
    x, y = rows(300, 8, 2, rng)
    y[:250] = 0
    even = folded(x, y, 2, 8)
    counted = folded(x, y, 2, 8)
    counted.counted = True
    assert not np.array_equal(refit(even)[0], refit(counted)[0])


def test_the_refit_is_deterministic():
    rng = np.random.default_rng(6)
    x, y = rows(200, 10, 3, rng)
    a, b = refit(folded(x, y, 3, 10)), refit(folded(x, y, 3, 10))
    assert np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1])


# --- a natural reader -----------------------------------------------------------------------------------------------

def test_a_correction_folds_the_decision_input_and_refits_at_once():
    node_parts = light_node()
    reader, _, _ = run(node_parts, reader_parts(node_parts, natural()), light(3))
    x = reader._input.copy()
    assert reader.wrong()
    assert reader.readout.stats.count.tolist() == [0, 1]                        # the empty readout said off (0)
    assert reader.readout.stats.sum[1][1:].tolist() == x.tolist()
    assert reader.readout.decide(x) == 1                                        # the press shows at once


def test_only_a_mistake_is_folded():
    node_parts = light_node()
    reader, _, _ = run(node_parts, reader_parts(node_parts, natural()), light(3))
    assert not reader.correct(reader.decision)
    assert reader.readout.stats.count.sum() == 0


def test_the_night_refits_to_the_same_readout_when_nothing_else_changed():
    node_parts, stream = light_node(), light(400, seed=3)
    wish = (stream[:, 0, 0] < 120).astype(int)
    reader, _, presses = run(node_parts, reader_parts(node_parts, natural()), stream, wish)
    before = reader.readout.weights.copy(), reader.readout.bias.copy()
    reader.night()
    assert presses > 0 and np.array_equal(reader.readout.weights, before[0])
    assert np.array_equal(reader.readout.bias, before[1])


def test_a_natural_reader_learns_on_when_dark_from_a_few_presses():
    """As 16e's test: the LED on (1) when dim, a press when the reader is wrong, at most one in ten ticks."""
    node_parts, stream = light_node(), light(1600, seed=21)
    wish = (stream[:, 0, 0] < 120).astype(int)
    rng = np.random.default_rng(0)
    _, decisions, presses = run(node_parts, reader_parts(node_parts, natural()), stream, wish,
                                lambda t: rng.random() < 0.1)
    late = np.array(decisions[800:]) == wish[800:]
    assert presses <= 20 and late.mean() > 0.95, (presses, late.mean())


def test_a_reader_that_steps_has_no_night():
    node_parts = light_node()
    reader, _, _ = run(node_parts, reader_parts(node_parts), light(3))
    with pytest.raises(ValueError, match="natural"):
        reader.night()


# --- mutes taken up (decision 38) -----------------------------------------------------------------------------------

def test_a_refit_without_some_features_gives_them_zero_and_the_rest_exactly_as_if_they_were_not_there():
    rng = np.random.default_rng(8)
    x, y = rows(400, 9, 2, rng)
    active = np.array([True] * 4 + [False] * 3 + [True] * 2)
    weights, bias, _ = refit(folded(x, y, 2, 9), active)
    alone, alone_bias, _ = refit(folded(x[:, active], y, 2, int(active.sum())))
    assert not weights[~active].any()
    assert np.array_equal(weights[active], alone) and np.array_equal(bias, alone_bias)


def two_node_reader():
    """A natural reader of two light nodes (senders 4 and 5), each a group of its own: the demo's shape."""
    first = light_node()
    second = replace(first, policy=replace(first.policy, sender_id=5))
    tables = tuple(SenderTable(n.policy.sender_id, g, *table_of(n.calibration)) for g, n in enumerate((first, second)))
    units = sum(len(t.gain) for t in tables)
    parts = ResolverParts(Receiver(tables, np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                          ResolverPolicy(21, 1, 20, 20), natural())
    return first, second, parts


def run_two(first, second, parts, stream, wish, mute_at=None):
    """Both nodes and the reader on one device; a press every seventh tick the reader is wrong."""
    a, b, reader = NodeRuntime(first), NodeRuntime(second), Resolver(parts)
    for t, x in enumerate(stream):
        if t == mute_at:
            reader.mute(5)
        heard = []
        for node in (a, b):
            out = node.sense(x)
            node.listen()
            node.finish()
            heard += [out] if out else []
        reader.step(heard)
        if reader.decision not in (NO_DECISION, wish[t]) and t % 7 == 0:
            reader.wrong()
    return reader


def test_the_night_after_a_mute_refits_without_the_muted_node_and_after_the_unmute_with_it_again():
    first, second, parts = two_node_reader()
    stream = light(300, seed=4)
    half = parts.receiver.weights.shape[0] // 2
    reader = run_two(first, second, parts, stream, (stream[:, 0, 0] < 120).astype(int))
    assert reader.readout.weights[half:].any()
    reader.mute(5)
    reader.night()
    assert not reader.readout.weights[half:].any() and reader.readout.weights[:half].any()
    reader.unmute(5)
    reader.night()
    assert np.array_equal(reader.readout.weights, refit(reader.readout.stats)[0])


def test_a_correction_while_muted_refits_without_the_muted_node_and_folds_zeros_for_it():
    first, second, parts = two_node_reader()
    stream = light(400, seed=5)
    half = parts.receiver.weights.shape[0] // 2
    reader = run_two(first, second, parts, stream, (stream[:, 0, 0] < 120).astype(int), mute_at=100)
    assert reader.readout.stats.count.sum() > 0 and not reader.readout.weights[half:].any()
    assert reader._input[half:].tolist() == [0] * half                          # read as section 7 reads nobody
