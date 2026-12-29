"""arithmetic.md section 16e: a reader that learns from corrections, by steps (bundle.md, 15)."""
from dataclasses import replace

import numpy as np
import pytest

from n3e.bundle import read_bundle
from n3e.calibration import table_of
from n3e._native import lib
from n3e.message import KIND_PORTS, SENDER_VIEW, Header, build_message
from n3e.policy import ResolverPolicy
from n3e.reader import EXAMPLES, Learning
from n3e.receiver import Receiver, SenderTable
from n3e.parts import ReaderParts, reader_from_bundle as from_bundle, reader_to_bundle as to_bundle
from n3e.runtime import NO_DECISION
from tests.helpers import bank_demo, light, on_runtime

READER, SENDER = 21, 4
W_MAX = T = 1 << 22                 # a weight's bound and the target logit (arithmetic.md, 16e)
X_BIAS = 64                         # the bias's input


def light_view():
    """bank_demo's leaky-bank view: its readers decide."""
    return bank_demo()[0]


def reader_parts(view_parts, learning=Learning(), classes=2):
    table = SenderTable(view_parts.policy.sender_id, 0, *table_of(view_parts.calibration))
    units = len(table.gain)
    return ReaderParts(Receiver((table,), np.zeros((units, classes), np.int8), np.zeros(classes, np.int32)),
                         ResolverPolicy(READER, 1, 20, 20), learning)


def run(view_parts, parts, stream, wish=None, press=lambda t: True):
    """The view and its reader on one device: the reader hears the view's message the same tick. With `wish`
    (stream -> class per tick), a press says "wrong" whenever the reader is wrong and `press(t)` lets it."""
    view, reader, decisions, presses = on_runtime(view_parts), on_runtime(parts), [], 0
    for t, x in enumerate(stream):
        out = view.sense(x)
        view.listen()
        view.finish()
        reader.step([out] if out else [])
        decisions.append(reader.decision)
        if wish is not None and reader.decision not in (NO_DECISION, wish[t]) and press(t):
            presses += reader.wrong()
    return reader, decisions, presses


# --- the bundle -----------------------------------------------------------------------------------------------------

def test_a_reader_reads_back_with_its_learning():
    parts = reader_parts(light_view(), Learning(rebase_shift=12, confirm=32))
    back = from_bundle(to_bundle(parts))
    assert back.learning == Learning(rebase_shift=12, confirm=32)
    assert from_bundle(to_bundle(replace(parts, learning=None))).learning is None


@pytest.mark.parametrize("bad", [dict(step=1), dict(step=257), dict(rebase_shift=17), dict(confirm=-1),
                                 dict(confirm=257), dict(kind=EXAMPLES, confirm=1)])
def test_a_learning_out_of_range_is_refused(bad):
    with pytest.raises(ValueError):
        Learning(**bad)


def wide_reader(units_per_sender, uses=0):
    """A reader of steps over one sender a group, every feature held at 511, the largest, and its messages. `uses`: its starting
    readout reads one input in so many (0: it is empty)."""
    ids = range(30, 30 + len(units_per_sender))
    tables = tuple(SenderTable(i, group, np.zeros(units, np.uint16), np.full(units, 16 * 511, np.int16))
                   for group, (i, units) in enumerate(zip(ids, units_per_sender)))
    features = sum(units_per_sender)
    weights = np.zeros((features, 2), np.int8)
    if uses:
        weights[::uses] = [-1, 1]
    parts = ReaderParts(Receiver(tables, weights, np.zeros(2, np.int32)), ResolverPolicy(READER, 1, 20, 20), Learning())
    heard = [build_message(Header(i, SENDER_VIEW, 0, KIND_PORTS, 0), [(1, np.zeros(units, np.int64))])
             for i, units in zip(ids, units_per_sender)]
    return on_runtime(parts), heard


def test_a_reader_of_steps_reads_at_most_4096_features():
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


def test_at_its_widest_a_lesson_beside_an_idea_stays_exact():
    """16e's largest terms with an idea that uses half the inputs, where a lesson moves the two halves by different steps."""
    reader, heard = wide_reader([128] * 32, uses=2)
    reader.step(heard)
    for j in range(4096):
        reader._state.weights[2 * j], reader._state.weights[2 * j + 1] = -W_MAX, W_MAX
    reader._state.bias[0], reader._state.bias[1] = -W_MAX, W_MAX
    assert reader.step(heard).decision == 1 and reader.correct(0) == 1
    weights, bias = reader.readout.weights, reader.readout.bias
    assert (weights[:, 0] > -W_MAX).all() and (weights[:, 1] < W_MAX).all()     # every one the way the lesson points
    far = W_MAX * (4096 * 511 + 1)                                              # what each class read before, on either side
    after = (511 * weights.astype(object)).sum(0) + bias.astype(object)
    assert (abs(after) < far // 100).all()                                      # the whole step it takes to turn, all but the rounding


def test_a_damaged_learning_section_is_refused():
    parts = reader_parts(light_view())
    data = bytearray(to_bundle(parts))
    data[-6] = 1                                                        # steps, with its size stated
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
    return build_message(Header(SENDER, SENDER_VIEW, sequence % 65536, KIND_PORTS, 0), [(1, np.asarray(codes))])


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


def test_the_first_lesson_removes_the_whole_error():
    x = [64, -30, 200, 0]
    reader = holding(x)
    assert reader.step([ports([0] * 4)]).decision == 0
    assert reader.correct(1) == 1
    after, rounding = logits(reader, x), rounding_of(x)
    assert abs(after[1] - T) <= rounding and abs(after[0]) <= rounding
    assert reader.step([ports([0] * 4, 1)]).decision == 1


def told(reader, x, right, t):
    """One tick at input x (fed_parts of gains 16, x its codes), then its right class."""
    reader.step([ports(x, t)])
    return reader.correct(right)


def test_a_lesson_weighs_as_each_of_those_before_it():
    """16e: three lessons of one kind, then a fourth whose class is as near as can be to deciding: it moves the readout by a
    quarter of its error, not by the whole."""
    reader = on_runtime(fed_parts([16] * 4, [0] * 4, classes=3))
    for t, (x, right) in enumerate((([15, 0, 0, 0], 1), ([0, 15, 0, 0], 2), ([15, 0, 0, 0], 0))):
        assert told(reader, x, right, t) == 1
    assert reader.lessons == 3
    x = [0, 0, 0, 15]                                       # read by the bias alone, which the three lessons left near even
    before = logits(reader, x)
    right = int(np.argsort(before)[-2])
    assert told(reader, x, right, 3) == 1
    moved = (logits(reader, x)[right] - before[right]) / (T - before[right])
    gap = (before.max() - before[right]) / T
    assert moved == pytest.approx(max(1 / 4, gap / (1 + gap)), abs=0.01) and moved < 0.6


def test_a_rebased_readers_lessons_shrink_as_the_root_of_their_number():
    """16e: its inputs change their meaning as the running statistics move, so an older lesson weighs less than a new one: of
    its error the n-th removes 1/sqrt(n), the 4th half and the 16th a quarter, or more where the answer needs more to turn."""
    rng = np.random.default_rng(4)
    reader = on_runtime(fed_parts([256] * 4, [-2048] * 4, Learning(rebase_shift=6)))
    for t in range(40):
        reader.step([ports(rng.integers(0, 16, 4), t)])
        right, x = 1 - reader.decision, reader.input
        before = logits(reader, x)
        assert reader.correct(right) == 1
        after = logits(reader, x)
        removed = (after[right] - before[right]) / (T - before[right])
        turning = (before[1 - right] - before[right]) / (T + before[1 - right] - before[right])
        assert removed == pytest.approx(max((t + 1) ** -0.5, turning), abs=0.02)
        assert after[right] > after[1 - right]
    assert reader.lessons == 40


def test_every_correction_turns_the_answer_however_many_came_before():
    rng = np.random.default_rng(8)
    for classes in (2, 3, 7):
        reader = on_runtime(fed_parts([256] * 12, [-2048] * 12, classes=classes,
                                      weights=rng.integers(-5, 6, (12, classes))))
        for t in range(400):
            x = rng.integers(0, 16, 12)
            reader.step([ports(x, 2 * t)])
            right = int(rng.integers(classes))
            assert reader.correct(right) == (right != reader.decision)
            assert reader.step([ports(x, 2 * t + 1)]).decision == right


@pytest.mark.parametrize("rebase_shift, share", [(0, 1 / 2), (6, 2 ** -0.5)])
def test_a_starting_readout_counts_as_one_lesson(rebase_shift, share):
    """16e: where a person corrects what the idea speaks of, their first lesson weighs as it does: it shares with it and does not
    drop it."""
    reader = on_runtime(fed_parts([16] * 2, [0] * 2, Learning(rebase_shift=rebase_shift), weights=[[1, -1], [0, 0]]))
    assert reader.lessons == 1
    reader.step([ports([15, 0])])
    x = reader.input
    before, right = logits(reader, x), 1 - reader.decision
    assert reader.correct(right) == 1 and reader.lessons == 2
    assert (logits(reader, x)[right] - before[right]) / (T - before[right]) == pytest.approx(share, abs=0.02)


def born_with(weights, bias=(0, 0)):
    """A reader born with an idea, that hears 16 for each step of a sender's codes from the middle: -128 to 112."""
    return on_runtime(fed_parts([256] * len(weights), [-2048] * len(weights), weights=weights, bias=bias))


def test_a_lesson_about_what_the_starting_readout_does_not_use_is_a_first_lesson():
    """16e: the idea reads input 0 and says nothing of the others. A lesson at a moment only they tell of has nothing to share
    with there but the bias, and weighs nearly as a first one does."""
    reader = born_with([[2, -2], [0, 0], [0, 0]])
    x = [0, 112, 112]
    reader.step([ports([8, 15, 15])])
    before, right = logits(reader, x), 1 - reader.decision
    assert reader.correct(right) == 1
    assert (logits(reader, x)[right] - before[right]) / (T - before[right]) > 0.9


def test_what_is_told_once_against_a_starting_readout_holds_at_the_next_like_it_and_the_rest_of_the_idea_stays():
    """A creature born to back away whenever input 0 rises is told once to stay when input 1 rises with it. The next such touch,
    never quite the same, is answered as it was told; a touch on input 0 alone still as it was born to."""
    for touch in ([14, 15, 8], [15, 14, 9], [15, 13, 7], [15, 15, 8]):
        reader = born_with([[2, -2], [0, 0], [0, 0]], bias=(-64, 64))               # as sure at 14 as a lesson makes it
        reader.step([ports([14, 14, 8])])
        assert reader.decision == 0 and reader.correct(1) == 1
        assert reader.step([ports(touch, 1)]).decision == 1
        assert reader.step([ports([15, 8, 8], 2)]).decision == 0
        assert reader.step([ports([8, 8, 8], 3)]).decision == 1


def test_an_input_the_idea_leaves_out_is_no_reason_to_drop_it_where_the_sensor_is_silent():
    """16e: an idea whose border lies at the usual has a bias of 0, which is a value and not a blank: a lesson there shares with it."""
    reader = born_with([[1, -1], [1, -1]])
    reader.step([ports([9, 9])])
    before, right = logits(reader, [16, 16]), 1 - reader.decision
    assert reader.correct(right) == 1
    assert (logits(reader, [16, 16])[right] - before[right]) / (T - before[right]) == pytest.approx(1 / 2, abs=0.02)


def test_every_lesson_turns_the_answer_where_the_idea_uses_some_of_the_inputs():
    rng = np.random.default_rng(12)
    for classes in (2, 3, 7):
        weights = rng.integers(-5, 6, (12, classes)) * (np.arange(12) % 3 == 0)[:, None]
        reader = on_runtime(fed_parts([256] * 12, [-2048] * 12, classes=classes, weights=weights))
        for t in range(400):
            x = rng.integers(0, 16, 12)
            reader.step([ports(x, 2 * t)])
            right = int(rng.integers(classes))
            assert reader.correct(right) == (right != reader.decision)
            assert reader.step([ports(x, 2 * t + 1)]).decision == right


def test_after_a_reset_that_leaves_no_lesson_the_next_is_the_first_whatever_the_idea_used():
    reader = born_with([[2, -2], [0, 0]])
    reader.reset(200)
    assert reader.lessons == 0
    reader.step([ports([15, 15])])
    right = 1 - reader.decision
    assert reader.correct(right) == 1
    assert logits(reader, [112, 112])[right] == pytest.approx(T, rel=0.01)


@pytest.mark.parametrize("weights, bias, lessons", [
    ([[0, 0]], [0, 0], 0), ([[0, -1]], [0, 0], 1), ([[0, 0]], [0, 1], 1)])
def test_only_an_empty_readout_is_no_idea(weights, bias, lessons):
    assert on_runtime(fed_parts([1], [0], weights=weights, bias=bias)).lessons == lessons


def test_a_forget_goes_back_to_the_idea_and_its_weight():
    reader = on_runtime(fed_parts([16], [0], weights=[[1, -1]]))
    start = reader.readout
    for t in range(5):
        told(reader, [15], 1 - t % 2, t)
    assert reader.lessons > 1
    lib.n3_reader_forget(reader._reader, reader._state)
    assert reader.lessons == 1 and (reader.readout.weights == start.weights).all()


def test_one_press_moves_a_good_idea_and_keeps_the_rest_of_it():
    """An idea of a border at 5 of 15, for a person whose border is at 7.5: one press at 7 leaves both ends as they were, where a
    whole lesson would have made the press's answer the one everywhere."""
    reader = on_runtime(fed_parts([32], [-256], weights=[[-5, 5]], bias=[-25, 25]))
    assert [reader.step([ports([code], code)]).decision for code in range(16)] == [0] * 6 + [1] * 10
    assert told(reader, [7], 0, 16) == 1
    after = [reader.step([ports([code], 17 + code)]).decision for code in range(16)]
    assert after[0] == after[7] == 0 and after[15] == 1


def test_the_last_press_near_a_border_does_not_undo_what_was_taught():
    """A border at 7.5 of 15 on one feature, taught by whoever sees a wrong answer beside it, sixty times over: it stays there. A
    step that removed the whole error each time would leave it wherever the last press was."""
    rng = np.random.default_rng(5)
    reader = on_runtime(fed_parts([256], [-1920]))
    for t in range(400):
        code = int(rng.integers(5, 11))
        if reader.step([ports([code], t)]).decision != (code > 7):
            reader.wrong()
    decided = [reader.step([ports([code], 400 + code)]).decision for code in range(16)]
    assert decided == [0] * 8 + [1] * 8 and reader.lessons < 20


def test_the_count_of_lessons_stops_at_its_largest_and_does_not_start_again():
    """Past 2^32 - 1 a lesson is as small as the one before it: a count back at 0 would make the next the whole error."""
    reader = on_runtime(fed_parts([16] * 2, [0] * 2))
    reader._state.lessons = 2 ** 32 - 1
    x = [15, 3]
    told(reader, x, 1, 0)
    assert reader.lessons == 2 ** 32 - 1 and 0 < logits(reader, x)[1] < T // 50


def test_a_confirmation_moves_the_moment_toward_the_class_it_already_reads():
    """arithmetic.md, 16e (decision 64): the confirm step in place of the step, the decision kept."""
    x = [64, -30, 200, 0]
    reader = holding(x, learning=Learning(confirm=64))
    assert reader.step([ports([0] * 4)]).decision == 0
    assert reader.correct(0) == 1
    after = logits(reader, x)
    assert abs(after[0] - T // 4) <= rounding_of(x) and abs(after[1]) <= rounding_of(x)
    assert reader.lessons == 0                                          # no mistake: the next one is still the first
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
    view_parts = light_view()
    reader = on_runtime(reader_parts(view_parts))
    assert not reader.wrong()                                           # no decision yet
    _, decisions, _ = run(view_parts, reader_parts(view_parts), light(5))
    assert decisions == [0] * 5                                         # the empty readout reads its first class
    with pytest.raises(ValueError, match="N3_ERR_ARGUMENT"):
        on_runtime(reader_parts(view_parts, classes=3)).wrong()


def test_a_reader_without_learning_decides_as_before():
    view_parts = light_view()
    parts = replace(reader_parts(view_parts, learning=None), receiver=replace(
        reader_parts(view_parts).receiver, bias=np.array([0, 5], np.int32)))
    _, decisions, _ = run(view_parts, parts, light(5))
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


def test_a_reset_counts_the_lessons_at_a_days_weight_and_a_forget_drops_them():
    reader = on_runtime(fed_parts([256] * 4, [-2048] * 4))
    rng = np.random.default_rng(2)
    for t in range(40):
        reader.step([ports(rng.integers(0, 16, 4), t)])
        reader.wrong()
    assert reader.lessons == 40
    reader.reset(20)
    assert reader.lessons == 2                                          # rdiv(40, 20)
    lib.n3_reader_forget(reader._reader, reader._state)
    assert reader.lessons == 0


def test_a_reset_with_a_day_of_one_keeps_the_readout():
    reader = holding([10, 20])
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
    view_parts = light_view()
    with pytest.raises(ValueError, match="N3_ERR_MISSING"):
        on_runtime(replace(reader_parts(view_parts, learning=None))).reset(3)


def test_a_reader_learns_on_when_dark_from_presses():
    """The light switches between dim and bright every 40 ticks; the wish: the LED on (1) when dim. Presses come
    when the reader is wrong, at most one in ten ticks (someone noticing): the reader must follow within a few."""
    view_parts, stream = light_view(), light(1600, seed=21)
    wish = (stream[:, 0, 0] < 120).astype(int)
    rng = np.random.default_rng(0)
    reader, decisions, presses = run(view_parts, reader_parts(view_parts), stream, wish, lambda t: rng.random() < 0.1)
    late = np.array(decisions[800:]) == wish[800:]
    assert presses <= 20 and late.mean() > 0.95, (presses, late.mean())


def test_a_reader_on_its_views_device_keeps_a_silent_view_fresh_through_the_devices_heartbeat():
    """arithmetic.md 16c: a device's components hear its heartbeat the tick after, as any listener does; a view that
    stays silent in steady light is still read."""
    from n3e.runtime import Device
    view_parts = light_view()
    view, reader = on_runtime(view_parts), on_runtime(reader_parts(view_parts))
    device = Device(40, views=[view], readers=[reader])
    steady = np.full((300, 1, 1), 120, np.uint8)
    decisions = [device.step({view_parts.policy.sender_id: x}).readers[READER].decision for x in steady]
    assert NO_DECISION not in decisions


def test_a_reader_of_more_classes_than_the_old_cap_decides():
    """Decision 71: a reader's readout is sized by its bundle, so 40 classes decide and correct."""
    parts = fed_parts([1], [16 * 8], Learning(), classes=40,
                      weights=np.zeros((1, 40), np.int8))
    reader = on_runtime(parts)
    assert reader._reader.receiver.n_classes == 40
    assert reader.step([]).decision in (NO_DECISION, 0)
