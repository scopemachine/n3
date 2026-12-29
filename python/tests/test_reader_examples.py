"""arithmetic.md section 16f: from examples, a reader's readout refitted from the statistics it keeps (bundle.md, 15)."""
from dataclasses import replace

import numpy as np
import pytest

from n3e.bundle import read_bundle
from n3e.calibration import table_of
from n3e.policy import ResolverPolicy
from n3e.runtime import C, ffi
from n3e.reader import EXAMPLES, Learning
from n3e.receiver import Receiver, SenderTable
from n3e.parts import ReaderParts, reader_from_bundle as from_bundle, reader_to_bundle as to_bundle
from n3e.runtime import NO_DECISION
from tests.helpers import light, on_runtime
from tests.test_reader import T, fed_parts, holding, light_view, ports, reader_parts, run

ALPHA = 0.1                         # the refit's ridge (16f)
X_BIAS = 64                         # a row's bias entry
N_MAX = (1 << 31) - 1               # a class's rows: it folds no more


def examples(shift=0):
    return Learning.examples(rebase_shift=shift)


def rows(n, features, classes, rng, mean=0.0):
    """Inputs as a reader sees them (z units, clamped), correlated like a colony's codes, and a class for each."""
    factors = rng.normal(size=(features, 3))
    z = rng.normal(size=(n, 3)) @ factors.T / np.sqrt(3) + 0.6 * rng.normal(size=(n, features)) + mean
    x = np.clip(np.round(z * 64), -511, 511).astype(np.int64)
    y = np.argmax(x[:, :classes] + 40 * rng.normal(size=(n, classes)), 1)
    return x, y


def kept_arrays(stats):
    """The sums (a row a class) and grams (a row a class) over the memory the statistics are laid in."""
    d = stats.d
    pairs = d * (d + 1) // 2
    return (np.frombuffer(ffi.buffer(stats.sum, 8 * stats.n_classes * d), np.int64).reshape(stats.n_classes, d),
            np.frombuffer(ffi.buffer(stats.gram, 8 * stats.n_classes * pairs), np.int64).reshape(stats.n_classes, pairs))


def kept(x, y, classes, counted=False, senders=None):
    """A reader of examples of x's features whose kept statistics (the device's kept bytes, 16f) hold the rows of x, class
    y each: per class the count, and the sum and gram (its upper triangle, row by row) of [X_BIAS, x]."""
    reader = on_runtime(fed_parts([0] * x.shape[1], [0] * x.shape[1], examples(), classes) if senders is None
                        else senders)
    stats, u = reader._examples, np.hstack([np.full((len(x), 1), X_BIAS), x]).astype(np.int64)
    sums, grams = kept_arrays(stats)
    upper = np.triu_indices(u.shape[1])
    for c in range(classes):
        uc = u[y == c]
        stats.count[c] = len(uc)
        sums[c, :u.shape[1]] = uc.sum(0)
        grams[c, :len(upper[0])] = (uc.T @ uc)[upper]
    stats.counted = counted
    return reader


def refit(x, y, classes, counted=False, senders=None):
    """The readout a night refits from those statistics, or None when it keeps the one it had."""
    reader = kept(x, y, classes, counted, senders)
    return reader.readout if reader.night() == 1 else None


def float_ridge(x, y, classes):
    """The ridge in floats, every class weighing the same (a reader built empty): the reference."""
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

def test_a_reader_of_examples_reads_back_with_its_kind():
    parts = reader_parts(light_view(), examples(12))
    back = from_bundle(to_bundle(parts)).learning
    assert back == examples(12) and back.kind == EXAMPLES and back.step == 0


@pytest.mark.parametrize("bad", [dict(kind=EXAMPLES, step=1), dict(kind=2, step=0), dict(kind=0, step=1)])
def test_a_kind_and_step_that_do_not_go_together_are_refused(bad):
    with pytest.raises(ValueError):
        Learning(**bad)


def test_a_reader_of_more_features_than_the_runtime_keeps_is_refused():
    most = int(C.N3_EXAMPLES_FEATURES)
    on_runtime(fed_parts([0] * most, [0] * most, examples()))
    with pytest.raises(ValueError, match="N3_ERR_BUNDLE"):
        on_runtime(fed_parts([0] * (most + 1), [0] * (most + 1), examples()))


def test_a_damaged_kind_is_refused():
    data = bytearray(to_bundle(reader_parts(light_view(), examples())))
    data[-3] = 2
    with pytest.raises(ValueError):
        read_bundle(bytes(data))


# --- the statistics -------------------------------------------------------------------------------------------------

def test_folding_keeps_each_class_count_sum_and_gram_of_its_rows_with_the_bias_first():
    scale = np.array([64, 16, 4, 1, 0, 8])
    reader = on_runtime(fed_parts(16 * scale, -128 * scale, examples(), classes=3))
    codes, rows_in, classes_in = np.random.default_rng(1).integers(0, 16, (50, len(scale))), [], []
    for t, c in enumerate(codes):
        decision = reader.step([ports(c, t)]).decision
        right = (decision + 1 + t % 2) % 3                                   # a mistake every time: it folds
        assert reader.correct(right) == 1
        rows_in.append(reader.input.copy())
        classes_in.append(right)
    u, y = np.hstack([np.full((50, 1), X_BIAS), np.array(rows_in)]), np.array(classes_in)
    stats = reader._examples
    _, grams = kept_arrays(stats)
    for c in range(3):
        uc = u[y == c]
        assert reader.statistics.count[c] == len(uc)
        assert reader.statistics.sum[c].tolist() == uc.sum(0).tolist()
        assert grams[c, :28].tolist() == (uc.T @ uc)[np.triu_indices(7)].tolist()


def test_a_class_at_its_limit_folds_no_more():
    reader = holding([3, 4], learning=examples())
    reader._examples.count[1] = N_MAX
    reader.step([ports([0, 0])])
    before = reader.statistics.sum[1].copy()
    reader.correct(1)
    assert reader.statistics.count[1] == N_MAX and reader.statistics.sum[1].tolist() == before.tolist()


# --- the refit ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("features, classes, mean", [(16, 2, 0.0), (16, 2, 1.5), (64, 4, 0.0), (64, 4, 1.5)])
def test_the_integer_refit_decides_as_the_float_ridge(features, classes, mean):
    rng = np.random.default_rng(features + classes)
    x, y = rows(1500, features, classes, rng, mean)
    readout = refit(x, y, classes)
    reference = float_ridge(x, y, classes)
    test, _ = rows(800, features, classes, rng, mean)
    integer = readout.bias[None, :].astype(np.int64) + test @ readout.weights.astype(np.int64)
    floating = np.hstack([np.full((800, 1), float(X_BIAS)), test]) @ reference
    assert np.mean(integer.argmax(1) == floating.argmax(1)) >= 0.99
    assert np.max(np.abs(integer / T - floating)) <= 0.01 * np.max(np.abs(floating))


def test_the_refit_holds_its_bounds_on_hard_statistics():
    """Features at their limits, some constant (no variance: their pivots are the ridge alone), some copies."""
    rng = np.random.default_rng(5)
    x = rng.choice([-511, 511], size=(400, 40)).astype(np.int64)
    x[:, :5] = 511
    x[:, 5:10] = x[:, 10:15]
    readout = refit(x, rng.integers(0, 2, 400), 2)
    assert readout is not None
    assert np.abs(readout.weights).max() < 1 << 18 and np.abs(readout.bias.astype(np.int64)).max() < 1 << 31


def test_with_nothing_folded_there_is_no_refit():
    assert refit(np.zeros((0, 4), np.int64), np.zeros(0, int), 2) is None


def test_a_class_with_no_rows_reads_a_logit_of_zero():
    x, _ = rows(30, 4, 2, np.random.default_rng(2))
    readout = refit(x, np.ones(30, int), 2)
    assert not readout.weights[:, 0].any() and readout.bias[0] == 0 and readout.weights[:, 1].any()


def test_counted_classes_weigh_their_rows_and_even_ones_the_same():
    x, y = rows(300, 8, 2, np.random.default_rng(4))
    y[:250] = 0
    assert not np.array_equal(refit(x, y, 2).weights, refit(x, y, 2, counted=True).weights)


def test_the_refit_is_deterministic():
    x, y = rows(200, 10, 3, np.random.default_rng(6))
    a, b = refit(x, y, 3), refit(x, y, 3)
    assert np.array_equal(a.weights, b.weights) and np.array_equal(a.bias, b.bias)


# --- a reader of examples -----------------------------------------------------------------------------------------------

def test_a_correction_folds_the_decision_input_and_refits_at_once():
    view_parts = light_view()
    reader, _, _ = run(view_parts, reader_parts(view_parts, examples()), light(3))
    x = reader.input.copy()
    assert reader.wrong()
    assert reader.statistics.count.tolist() == [0, 1]                        # the empty readout said off (0)
    assert reader.statistics.sum[1][1:].tolist() == x.tolist()
    assert reader.step().decision == 1                                          # the press shows at once


def test_a_reset_scales_the_statistics_to_weigh_one_day_and_counts_them():
    x, y = rows(200, 10, 2, np.random.default_rng(6))
    reader = kept(x, y, 2)
    assert not reader._examples.counted
    assert reader.statistics.count.sum() > 0
    counts, sums = reader.statistics.count.copy(), reader.statistics.sum.copy()
    reader.reset(2)
    assert reader._examples.counted
    halves = lambda v: np.where(v >= 0, (v + 1) // 2, -((-v + 1) // 2))
    assert reader.statistics.count.tolist() == halves(counts).tolist()
    assert np.array_equal(reader.statistics.sum, halves(sums))


def test_a_reset_after_folds_leaves_the_day_weighing_the_past():
    view_parts, stream = light_view(), light(200, seed=4)
    wish = (stream[:, 0, 0] < 120).astype(int)
    reader, _, presses = run(view_parts, reader_parts(view_parts, examples()), stream, wish)
    assert presses > 0
    before = reader.statistics.count.copy()
    reader.reset(3)
    after = reader.statistics.count
    assert reader._examples.counted and np.all(after * 3 <= before + 1) and np.all(after >= 0)


def test_only_a_mistake_is_folded():
    view_parts = light_view()
    reader, _, _ = run(view_parts, reader_parts(view_parts, examples()), light(3))
    assert not reader.correct(reader.decision)
    assert reader.statistics.count.sum() == 0


def test_the_night_refits_to_the_same_readout_when_nothing_else_changed():
    view_parts, stream = light_view(), light(400, seed=3)
    wish = (stream[:, 0, 0] < 120).astype(int)
    reader, _, presses = run(view_parts, reader_parts(view_parts, examples()), stream, wish)
    before = reader.readout.weights.copy(), reader.readout.bias.copy()
    reader.night()
    assert presses > 0 and np.array_equal(reader.readout.weights, before[0])
    assert np.array_equal(reader.readout.bias, before[1])


def test_a_reader_of_examples_learns_on_when_dark_from_a_few_presses():
    """As 16e's test: the LED on (1) when dim, a press when the reader is wrong, at most one in ten ticks."""
    view_parts, stream = light_view(), light(1600, seed=21)
    wish = (stream[:, 0, 0] < 120).astype(int)
    rng = np.random.default_rng(0)
    _, decisions, presses = run(view_parts, reader_parts(view_parts, examples()), stream, wish,
                                lambda t: rng.random() < 0.1)
    late = np.array(decisions[800:]) == wish[800:]
    assert presses <= 20 and late.mean() > 0.95, (presses, late.mean())


def test_a_reader_that_steps_has_no_night():
    view_parts = light_view()
    reader, _, _ = run(view_parts, reader_parts(view_parts), light(3))
    with pytest.raises(ValueError, match="N3_ERR_ARGUMENT"):
        reader.night()


# --- mutes taken up (decision 38) -----------------------------------------------------------------------------------

def two_groups():
    """A reader of examples of 9 features: sender 4's group of 6, then sender 5's of 3."""
    tables = (SenderTable(4, 0, np.zeros(6, np.uint16), np.zeros(6, np.int16)),
              SenderTable(5, 1, np.zeros(3, np.uint16), np.zeros(3, np.int16)))
    return ReaderParts(Receiver(tables, np.zeros((9, 2), np.int8), np.zeros(2, np.int32)),
                       ResolverPolicy(21, 1, 20, 20), examples())


def test_a_refit_without_a_muted_group_gives_its_features_zero_and_the_rest_exactly_as_if_it_were_not_there():
    x, y = rows(400, 9, 2, np.random.default_rng(8))
    reader = kept(x, y, 2, senders=two_groups())
    reader.mute(5)
    assert reader.night() == 1
    alone = refit(x[:, :6], y, 2)
    assert not reader.readout.weights[6:].any()
    assert np.array_equal(reader.readout.weights[:6], alone.weights) and np.array_equal(reader.readout.bias, alone.bias)



def test_a_mute_that_comes_and_goes_over_two_nights_gives_the_readout_back_bit_for_bit():
    """16f: the night after a mute refits without the muted group and the night after the unmute with it again, on the
    same statistics, so with nothing folded between them the readout comes back as it was."""
    x, y = rows(400, 9, 2, np.random.default_rng(8))
    reader = kept(x, y, 2, senders=two_groups())
    assert reader.night() == 1
    weights, bias = reader.readout.weights.copy(), reader.readout.bias.copy()
    reader.mute(5)
    assert reader.night() == 1 and not np.array_equal(reader.readout.weights, weights)
    reader.unmute(5)
    reader.night()
    assert np.array_equal(reader.readout.weights, weights) and np.array_equal(reader.readout.bias, bias)

def two_view_reader():
    """A reader of examples of two light views (senders 4 and 5), each a group of its own: the two-lights board's shape."""
    first = light_view()
    second = replace(first, policy=replace(first.policy, sender_id=5))
    tables = tuple(SenderTable(n.policy.sender_id, g, *table_of(n.calibration)) for g, n in enumerate((first, second)))
    units = sum(len(t.gain) for t in tables)
    parts = ReaderParts(Receiver(tables, np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                          ResolverPolicy(21, 1, 20, 20), examples())
    return first, second, parts


def run_two(first, second, parts, stream, wish, mute_at=None):
    """Both views and the reader on one device; a press every seventh tick the reader is wrong."""
    a, b, reader = on_runtime(first), on_runtime(second), on_runtime(parts)
    for t, x in enumerate(stream):
        if t == mute_at:
            reader.mute(5)
        heard = []
        for view in (a, b):
            out = view.sense(x)
            view.listen()
            view.finish()
            heard += [out] if out else []
        reader.step(heard)
        if reader.decision not in (NO_DECISION, wish[t]) and t % 7 == 0:
            reader.wrong()
    return reader


def test_the_night_after_a_mute_refits_without_the_muted_view_and_after_the_unmute_with_it_again():
    first, second, parts = two_view_reader()
    stream = light(300, seed=4)
    half = parts.receiver.weights.shape[0] // 2
    reader = run_two(first, second, parts, stream, (stream[:, 0, 0] < 120).astype(int))
    assert reader.readout.weights[half:].any()
    reader.mute(5)
    reader.night()
    assert not reader.readout.weights[half:].any() and reader.readout.weights[:half].any()
    reader.unmute(5)
    reader.night()
    assert reader.readout.weights[half:].any()                                  # heard again, read again


def test_a_correction_while_muted_refits_without_the_muted_view_and_folds_zeros_for_it():
    first, second, parts = two_view_reader()
    stream = light(400, seed=5)
    half = parts.receiver.weights.shape[0] // 2
    reader = run_two(first, second, parts, stream, (stream[:, 0, 0] < 120).astype(int), mute_at=100)
    assert reader.statistics.count.sum() > 0 and not reader.readout.weights[half:].any()
    assert reader.input[half:].tolist() == [0] * half                          # read as section 7 reads nobody
