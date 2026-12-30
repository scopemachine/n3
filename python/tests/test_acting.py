"""arithmetic.md 16l, bundle.md 15, 17 and 18: an output that acts, as the builder writes and reads it."""
import hashlib
from dataclasses import replace

import numpy as np
import pytest

from n3e.bundle import DeviceBundle, DeviceFeedback, DevicePart, read_bundle, read_device_bundle, write_device_bundle
from n3e.parts import ReaderParts, reader_to_bundle
from n3e.policy import ResolverPolicy
from n3e.reader import ACTS, Act, Learning
from n3e.receiver import Receiver, SenderTable

UNITS = 8


def acting_parts(features=UNITS, classes=1, act=None, learning=None, sender=20):
    table = SenderTable(4, 0, np.full(features, 1 << 10, np.uint16), np.zeros(features, np.int16))
    receiver = Receiver((table,), np.zeros((features, classes), np.int8), np.zeros(classes, np.int32))
    return ReaderParts(receiver, ResolverPolicy(sender, 1, 20, 20),
                       Learning.acts(9, 128) if learning is None else learning,
                       Act(-1000, 1000, 0, 50, 100) if act is None else act)


def test_learning_acts_takes_a_gate_window_and_a_target_step():
    learning = Learning.acts(9, 128)
    assert (learning.kind, learning.rebase_shift, learning.step, learning.confirm) == (ACTS, 9, 128, 0)
    for shift, step in ((0, 128), (17, 128), (9, 0), (9, 257)):
        with pytest.raises(ValueError):
            Learning.acts(shift, step)
    with pytest.raises(ValueError):
        Learning(9, 128, ACTS, confirm=1)


@pytest.mark.parametrize("act", [(0, 0, 0, 0, 0), (5, 1, 3, 0, 0), (-40000, 10, 0, 0, 0), (0, 40000, 0, 0, 0),
                                 (0, 10, 11, 0, 0), (0, 10, 5, 11, 0), (0, 10, 5, 0, 11), (0, 10, 5, -1, 0)])
def test_an_act_section_refuses_what_bundle_md_18_refuses(act):
    with pytest.raises(ValueError):
        Act(*act)


def test_a_reader_that_acts_round_trips():
    parts = acting_parts()
    bundle = read_bundle(reader_to_bundle(parts))
    assert bundle.learning == parts.learning and bundle.act == parts.act


@pytest.mark.parametrize("parts", [
    lambda: replace(acting_parts(), act=None),                                     # acts without ACT
    lambda: replace(acting_parts(), learning=Learning.examples(4)),                 # ACT without acting
    lambda: acting_parts(classes=2),                                               # acts with two classes
    lambda: acting_parts(features=257),                                            # beyond 256 features
])
def test_a_reader_bundle_that_cannot_act_is_refused(parts):
    with pytest.raises(ValueError):
        read_bundle(reader_to_bundle(parts()))


def _device(feedback, act=True):
    reader = acting_parts() if act else replace(acting_parts(classes=2), learning=Learning.examples(4), act=None)
    return DeviceBundle(10, 100_000, 864_000, 0, (DevicePart("reader", 20, 0, reader_to_bundle(reader)),),
                        ("light",), ("wheel",), feedback)


def test_feedback_sources_carry_their_kind():
    feedback = (DeviceFeedback("hand", 0, None, "target"), DeviceFeedback("line", 0, None, "side"))
    device = read_device_bundle(write_device_bundle(_device(feedback)))
    assert device.feedback == feedback


@pytest.mark.parametrize("feedback,act", [
    ((DeviceFeedback("button", 0, None, "press"),), True),           # a press to an output that acts
    ((DeviceFeedback("hand", 0, None, "target"),), False),           # a target to one that decides
    ((DeviceFeedback("hand", 0, 0, "target"),), True),               # a target that names a class
    ((DeviceFeedback("line", 0, None, "side"), DeviceFeedback("bump", 0, None, "side")), True),   # two sides for one output
])
def test_a_feedback_source_of_the_wrong_kind_is_refused(feedback, act):
    with pytest.raises(ValueError):
        read_device_bundle(write_device_bundle(_device(feedback, act)))


def test_a_side_needs_a_side_step():
    reader = replace(acting_parts(), act=Act(-1000, 1000, 0, 50, 0))
    device = DeviceBundle(10, 100_000, 864_000, 0, (DevicePart("reader", 20, 0, reader_to_bundle(reader)),),
                          ("light",), ("wheel",), (DeviceFeedback("line", 0, None, "side"),))
    with pytest.raises(ValueError):
        read_device_bundle(write_device_bundle(device))


# --- the reader that acts on the runtime (arithmetic.md, 16l) ------------------------------------------------------

from n3e.message import KIND_PORTS, SENDER_VIEW, Header, build_message   # noqa: E402
from n3e.runtime import N3Error, Reader   # noqa: E402

SENDERS, PER = (4, 5), 4                    # two senders, a group each (two inputs), four units each
SCALE = 16                                  # feature = SCALE x (code - 8): codes 0-15 give -128 to 112


def two_inputs(act=None, step=256, shift=4):
    tables = tuple(SenderTable(s, g, np.full(PER, 16 * SCALE, np.uint16), np.full(PER, -128 * SCALE, np.int16))
                   for g, s in enumerate(SENDERS))
    receiver = Receiver(tables, np.zeros((len(SENDERS) * PER, 1), np.int8), np.zeros(1, np.int32))
    return Reader(reader_to_bundle(ReaderParts(receiver, ResolverPolicy(20, 1, 20, 20), Learning.acts(shift, step),
                                               act or Act(-1000, 1000, 7, 0, 100))))


def heard(codes, t, senders=SENDERS):
    codes = np.asarray(codes).reshape(len(SENDERS), PER)
    return [build_message(Header(s, SENDER_VIEW, t % 65536, KIND_PORTS, 0), [(1, codes[g])])
            for g, s in enumerate(SENDERS) if s in senders]


def features(codes):
    return SCALE * (np.asarray(codes) - 8)


def centred_reader(step=256, shift=4, act=None):
    """Two inputs of four units: feature 0 sits at 300 z (code 8, one z a code), the rest at 16 z a code (code 8 is 0)."""
    tables = (SenderTable(4, 0, np.array([16, 256, 256, 256], np.uint16), np.array([4664, -2048, -2048, -2048], np.int16)),
              SenderTable(5, 1, np.full(PER, 256, np.uint16), np.full(PER, -2048, np.int16)))
    receiver = Receiver(tables, np.zeros((2 * PER, 1), np.int8), np.zeros(1, np.int32))
    return Reader(reader_to_bundle(ReaderParts(receiver, ResolverPolicy(20, 1, 20, 20), Learning.acts(shift, step),
                                               act or Act(-1000, 1000, 7, 0, 100))))


def centred_features(codes):
    codes = np.asarray(codes)
    out = SCALE * (codes - 8)
    out[0] = 300 + codes[0] - 8
    return out


def teach_centred(reader, codes_of, target_of, ticks, rng):
    for t in range(ticks):
        codes = codes_of(t, rng)
        reader.step(heard(codes, t))
        reader.target(target_of(centred_features(codes)))


def rdiv_py(n, d):
    return (n + d // 2) // d if n >= 0 else -((-n + d // 2) // d)


def means_of(reader):
    return np.array([rdiv_py(int(m), 256) for m in reader.acting.reference_mean], np.int64)


def teach(reader, codes_of, target_of, ticks, rng):
    """A demonstration: every tick heard, then the target for it."""
    for t in range(ticks):
        codes = codes_of(t, rng)
        reader.step(heard(codes, t))
        reader.target(target_of(features(codes)))


def linear(f):
    return int(np.clip(round(2.0 * f[0] - f[5] + 30), -1000, 1000))


def random_codes(t, rng):
    return rng.integers(0, 16, 2 * PER)


def test_it_starts_teaching_at_its_safe_value_and_acts_the_target_given():
    reader = two_inputs()
    assert reader.step(heard([8] * 8, 0)).acting.value == 7
    assert reader.target(123) == 1
    tick = reader.step(heard([8] * 8, 1)).acting
    assert (tick.value, tick.phase) == (123, 0)
    assert reader.acting.rows == 1


def test_a_target_outside_the_range_is_refused_and_one_after_nothing_heard_keeps_no_row():
    reader = two_inputs()
    with pytest.raises(N3Error):
        reader.target(1001)
    reader.step([])
    assert reader.target(50) == 0 and reader.acting.rows == 0
    assert reader.step([]).acting.value == 50          # teaching acts the target whatever it hears


def test_taught_refits_the_demonstration_and_starts_acting():
    rng = np.random.default_rng(1)
    reader = two_inputs()
    teach(reader, random_codes, linear, 400, rng)
    assert reader.taught() == 0 and reader.acting.phase == 1
    errors = []
    for t in range(400, 450):
        codes = random_codes(t, rng)
        errors.append(reader.step(heard(codes, t)).acting.value - linear(features(codes)))
    assert np.abs(errors).max() <= 2         # the ridge (16l) only keeps the refit solvable: nothing is shrunk


def test_taught_is_refused_without_rows_and_once_acting():
    reader = two_inputs()
    with pytest.raises(N3Error):
        reader.taught()
    teach(reader, random_codes, linear, 50, np.random.default_rng(2))
    reader.taught()
    with pytest.raises(N3Error):
        reader.taught()


def test_a_full_step_makes_the_corrected_moment_read_its_target():
    rng = np.random.default_rng(3)
    reader = two_inputs()
    teach(reader, random_codes, linear, 200, rng)
    reader.taught()
    codes = random_codes(0, rng)
    reader.step(heard(codes, 300))
    assert reader.target(-400) == 1
    reader._acting.phase = 1                    # the same moment read again, without its running statistics moving
    x, readout = reader.input.astype(np.int64), reader.readout
    y = int(readout.bias[0] + x @ readout.weights[:, 0].astype(np.int64))
    assert abs(y - (-400 * 256)) <= 64 + x.size * 256


def test_a_side_moves_the_value_the_other_way_and_waits_for_acting():
    rng = np.random.default_rng(4)
    reader = two_inputs()
    reader.step(heard([8] * 8, 0))
    assert reader.side(1) == 0
    teach(reader, random_codes, linear, 200, rng)
    reader.taught()
    codes = [9] * 8
    before = [reader.step(heard(codes, t)).acting.value for t in range(300, 310)][-1]
    reader.side(1)
    after = reader.step(heard(codes, 310)).acting.value
    assert after < before
    with pytest.raises(N3Error):
        reader.side(2)


def test_without_a_side_step_a_side_is_refused():
    reader = two_inputs(Act(-1000, 1000, 0, 0, 0))
    with pytest.raises(N3Error):
        reader.side(-1)


def test_nothing_heard_moves_it_to_the_safe_value_within_the_slew():
    rng = np.random.default_rng(5)
    reader = two_inputs(Act(-1000, 1000, -200, 50, 100))
    teach(reader, random_codes, lambda f: 500, 100, rng)
    reader.taught()
    values = [reader.step(heard([8] * 8, 100 + t)).acting.value for t in range(30)]
    assert values[-1] == 500 and all(abs(b - a) <= 50 for a, b in zip(values, values[1:]))
    silent = [reader.step([]).acting for _ in range(70)]             # kept messages expire after 2 x 20 ticks
    gone = next(k for k, s in enumerate(silent) if not s.usable)
    assert all(s.value == 500 for s in silent[:gone])
    assert [s.value for s in silent[gone:gone + 3]] == [450, 400, 350] and silent[-1].value == -200


def test_the_gate_opens_when_every_input_moves_and_not_when_one_does():
    rng = np.random.default_rng(6)

    def around(level):
        return lambda t, rng: np.clip(level + rng.integers(-2, 3, 2 * PER), 0, 15)

    for moved, opens in ((lambda c: c + 4, True), (lambda c: np.r_[c[:PER] + 4, c[PER:]], False)):
        reader = two_inputs(shift=4)
        teach(reader, around(6), lambda f: 0, 300, rng)
        reader.taught()
        opened = []
        for t in range(300, 400):
            codes = np.clip(moved(around(6)(t, rng)), 0, 15)
            opened.append(reader.step(heard(codes, t)).acting.gate_open)
        assert any(opened[40:]) == opens


def test_a_mute_is_taken_up_by_a_refit_on_what_is_heard_keeping_what_was_learnt_at_once():
    rng = np.random.default_rng(7)
    reader = two_inputs()
    teach(reader, random_codes, linear, 300, rng)
    reader.taught()
    reader.step(heard(random_codes(0, rng), 300))
    reader.target(900)
    learnt = reader.readout.weights[:PER, 0] - reader.acting.weights_fit[:PER]
    reader.mute(SENDERS[1])
    weights = reader.readout.weights[:, 0]
    assert not weights[PER:].any() and reader.acting.weights_fit[PER:].tolist() == [0] * PER
    assert np.array_equal(weights[:PER] - reader.acting.weights_fit[:PER], learnt)


def test_a_correction_while_acting_is_taken_at_once_and_is_not_a_row():
    rng = np.random.default_rng(5)
    reader = two_inputs()
    teach(reader, random_codes, linear, 300, rng)
    reader.taught()
    taught = reader.readout.weights.copy()
    reader.step(heard(random_codes(0, rng), 300))
    assert reader.target(900) == 1
    assert reader.acting.rows == 300 and not np.array_equal(reader.readout.weights, taught)


def test_a_mute_that_comes_and_goes_counts_a_correction_once():
    """The first unit never moves in the teaching, as a distance sensor on a clear road: a row with it moved would
    give it a weight at the refit, on top of what the correction gave it at once."""
    def codes(first, rng):
        return np.concatenate([[first], rng.integers(0, 16, 2 * PER - 1)])

    rng = np.random.default_rng(3)
    reader = two_inputs()
    teach(reader, lambda t, rng: codes(8, rng), linear, 300, rng)
    reader.taught()
    moment = codes(14, rng)
    reader.step(heard(moment, 300))
    reader.target(358)
    weights, bias = reader.readout.weights[:, 0].copy(), int(reader.readout.bias[0])
    reader.mute(SENDERS[1])
    reader.unmute(SENDERS[1])
    assert np.array_equal(reader.readout.weights[:PER, 0], weights[:PER]) and reader.readout.bias[0] == bias
    assert np.array_equal(reader.readout.weights[PER:, 0], reader.acting.weights_fit[PER:])    # what it had learnt is gone


def look_codes(t):
    """Sender 4 alternates, so its features vary; sender 5 holds still, so its features do not."""
    return [10 if t % 2 else 14] * PER + [9] * PER


def looked(shift=6):
    """A taught reader given a reference and run through its look, 2^(shift - 2) ticks."""
    rng = np.random.default_rng(8)
    reader = two_inputs(shift=shift)
    teach(reader, random_codes, lambda f: int(f[0]), 100, rng)
    reader.taught()
    before = reader.acting
    reader.reference()
    for t in range(2 ** (shift - 2)):
        assert reader.acting.looking and not reader.step(heard(look_codes(t), 200 + t)).acting.gate_open
    assert not reader.acting.looking
    return reader, before


def test_a_look_takes_the_units_own_reference_and_keeps_the_teachings():
    reader, before = looked()
    after = reader.acting
    seen = np.array([features(look_codes(t)) for t in range(16)])
    assert after.own_set
    assert after.own_mean.tolist() == (seen.mean(axis=0) * 256).astype(int).tolist()
    assert after.own_deviation.tolist() == (seen.std(axis=0) * 256).astype(int).tolist()
    assert np.array_equal(after.reference_mean, before.reference_mean)
    assert np.array_equal(after.reference_deviation, before.reference_deviation)


def test_after_a_look_a_unit_reads_on_the_teachings_scale_and_only_shifts_what_did_not_move():
    reader, _ = looked()
    a = reader.acting
    probe = features([3, 4, 5, 6, 7, 8, 9, 10]) * 256
    reader.step(heard([3, 4, 5, 6, 7, 8, 9, 10], 300))
    expected = []
    for j, big in enumerate(probe.tolist()):
        away, spread, own = big - int(a.own_mean[j]), int(a.reference_deviation[j]), int(a.own_deviation[j])
        if spread >= 4 * 256 and own >= 4 * 256:
            away = abs(away) * spread // own * (1 if away >= 0 else -1)
        x = min(max(rdiv_py(int(a.reference_mean[j]) + away, 256), -511), 511)
        expected.append(x - rdiv_py(int(a.reference_mean[j]), 256))
    assert not reader.acting.gate_open
    assert reader.acting.deviation.tolist() == expected


def test_a_look_lasts_a_quarter_of_the_gates_window():
    reader = two_inputs(shift=5)
    teach(reader, random_codes, lambda f: 0, 100, np.random.default_rng(8))
    reader.taught()
    reader.reference()
    for t in range(7):
        reader.step(heard([8] * 8, 200 + t))
    assert reader.acting.looking and not reader.acting.own_set
    reader.step(heard([8] * 8, 207))
    assert not reader.acting.looking and reader.acting.own_set


def test_a_reader_that_acts_refuses_a_press_a_reset_and_a_forget():
    reader = two_inputs()
    reader.step(heard([8] * 8, 0))
    for call in (lambda: reader.correct(0), lambda: reader.wrong(), lambda: reader.reset(3)):
        with pytest.raises(N3Error):
            call()
    with pytest.raises(N3Error):
        from n3e.runtime import lib
        from n3e._native import _check
        _check(lib.n3_reader_forget(reader._reader, reader._state), "n3_reader_forget")


# --- a reader that acts steps on the deviation from its teaching means (arithmetic.md, 16l, decision 73) ------------


def balanced_codes(t, rng):
    """Feature 0 constant at 300, feature 1 alternating -64 and 64 (mean 0), the rest 0."""
    codes = np.full(2 * PER, 8)
    codes[1] = 12 if t % 2 else 4
    return codes


def test_a_near_constant_feature_takes_nothing_of_a_target_step():
    rng = np.random.default_rng(11)
    reader = centred_reader()

    def codes(t, rng):
        out = np.full(2 * PER, 8)
        out[1] = rng.integers(0, 16)
        return out

    teach_centred(reader, codes, lambda f: int(2 * f[1]), 300, rng)
    reader.taught()
    reader.step(heard([8, 15, 8, 8, 8, 8, 8, 8], 300))
    before = reader.readout.weights[:, 0].astype(np.int64).copy()
    y = int(reader.readout.bias[0] + reader.input.astype(np.int64) @ before)
    reader.target(1000 if y < 0 else -1000)
    delta = reader.readout.weights[:, 0].astype(np.int64) - before
    assert abs(delta[0]) <= 1                          # at its teaching mean: no share of the step
    assert abs(delta[1]) > 100                         # the feature that deviated takes the step


def test_a_full_step_makes_the_moment_read_its_target_at_once_centered():
    rng = np.random.default_rng(12)
    reader = centred_reader()
    teach_centred(reader, balanced_codes, lambda f: int(f[1]), 200, rng)
    reader.taught()
    reader.step(heard([8, 15, 8, 8, 8, 8, 8, 8], 300))
    x = reader.input.astype(np.int64)
    reader.target(400)
    readout = reader.readout
    y = int(readout.bias[0] + x @ readout.weights[:, 0].astype(np.int64))
    assert abs(y - 400 * 256) <= 16 + int(np.abs(x).sum())


def test_a_moment_at_the_teaching_means_moves_only_by_the_bias_share():
    rng = np.random.default_rng(13)
    reader = centred_reader()

    def codes(t, rng):
        out = rng.integers(0, 16, 2 * PER)
        out[0] = 8
        return out

    teach_centred(reader, codes, lambda f: int(f[1]), 300, rng)
    reader.taught()
    mu = means_of(reader)
    reader.step(heard([8, 15, 15, 15, 15, 15, 15, 15], 300))
    x = reader.input.astype(np.int64)
    before_w = reader.readout.weights[:, 0].astype(np.int64)
    before_b = int(reader.readout.bias[0])
    y = before_b + int(x @ before_w)
    target = 1000 if y < 0 else -1000
    error = target * 256 - y
    total = int(((x - mu) ** 2).sum()) + 64 * 64
    share = rdiv_py(256 * 64 * 64 * error, 256 * total)
    reader.target(target)
    after_w = reader.readout.weights[:, 0].astype(np.int64)
    change_at_means = int(reader.readout.bias[0]) - before_b + int((after_w - before_w) @ mu)
    assert abs(change_at_means - share) <= int(np.abs(mu).sum()) + 8
    assert abs(change_at_means) * 4 < abs(error)       # not the whole error, as a step on x gave


def test_a_side_at_the_means_moves_only_the_bias_and_away_moves_the_deviated_feature():
    for codes, moves in (([8] * 8, False), ([8, 15, 8, 8, 8, 8, 8, 8], True)):
        reader = centred_reader()
        teach_centred(reader, balanced_codes, lambda f: int(f[1]), 200, np.random.default_rng(14))
        reader.taught()
        for t in range(10):
            reader.step(heard(codes, 300 + t))
        before_w = reader.readout.weights[:, 0].astype(np.int64).copy()
        before_b = int(reader.readout.bias[0])
        assert reader.side(1) == 1
        delta = reader.readout.weights[:, 0].astype(np.int64) - before_w
        assert delta[0] == 0                           # feature 0 never deviated from 300
        if moves:
            assert delta[1] != 0
        else:
            assert not delta.any()                     # every feature at its mean: the trace is 0
            assert int(reader.readout.bias[0]) != before_b


def test_a_group_with_no_kept_message_takes_no_step():
    rng = np.random.default_rng(15)
    reader = centred_reader()

    def codes(t, rng):
        out = np.full(2 * PER, 8)
        out[1] = rng.integers(0, 16)
        out[PER:] = 15                                 # the second group sits at 112 z throughout teaching
        return out

    teach_centred(reader, codes, lambda f: int(2 * f[1]), 200, rng)
    reader.taught()
    for t in range(50):                                # only the first group is heard; the second expires (2 x 20 ticks)
        reader.step(heard([8, 15, 8, 8, 8, 8, 8, 8], 200 + t, senders=(SENDERS[0],)))
    before = reader.readout.weights[:, 0].astype(np.int64).copy()
    y = int(reader.readout.bias[0] + reader.input.astype(np.int64) @ before)
    reader.target(1000 if y < 0 else -1000)
    delta = reader.readout.weights[:, 0].astype(np.int64) - before
    assert not delta[PER:].any()                       # silent group: deviation 0, though it reads 0 far from its mean 112
    assert delta[1] != 0


def test_a_barely_varying_feature_takes_the_weight_the_teaching_asks():
    rng = np.random.default_rng(16)
    reader = centred_reader()
    def codes(t, rng):
        out = np.full(2 * PER, 8)
        out[0] = 8 + (1 if rng.integers(0, 2) else -1)         # 300 +/- 1 z
        out[1] = 12 if rng.integers(0, 2) else 4               # +/- 64 z, as often as feature 0 moves
        return out

    teach_centred(reader, codes, lambda f: int(100 * np.sign(f[0] - 300) + 100 * np.sign(f[1])), 400, rng)
    reader.taught()
    w = reader.readout.weights[:, 0]
    assert abs(w[0]) > abs(w[1])                       # equal correlation with the target, a hundredth of the spread


def test_a_looks_end_restarts_the_trace():
    reader = centred_reader()
    teach_centred(reader, balanced_codes, lambda f: int(f[1]), 200, np.random.default_rng(17))
    reader.taught()
    for t in range(10):
        reader.step(heard([8, 15, 8, 8, 8, 8, 8, 8], 300 + t))
    assert reader.acting.trace[1] != 0
    reader.reference()
    for t in range(4):
        reader.step(heard([8] * 8, 310 + t))
    assert not reader.acting.looking
    assert not reader.acting.trace.any()


# --- an output that acts on the device loop (arithmetic.md, 16h and 16l) -------------------------------------------

from pathlib import Path   # noqa: E402

import n3e.graph   # noqa: E402,F401  (the fronts device_v1's views run)
from n3e.bundle import read_bundle as _read   # noqa: E402
from n3e.runtime import DeviceLoop   # noqa: E402

DEVICE_V1 = Path(__file__).resolve().parents[2] / "spec" / "vectors" / "device_v1" / "device.n3b"
WHEEL = Act(-500, 500, 0, 60, 30)


def acting_device(feedback=(DeviceFeedback("button-1", 0, None, "press"), DeviceFeedback("hand", 1, None, "target"),
                            DeviceFeedback("line", 1, None, "side"))):
    """device_v1 with its second output (reading-light) driven by a reader that acts on the same four views."""
    device = read_device_bundle(DEVICE_V1.read_bytes())
    old = _read(next(p for p in device.parts if p.kind == "reader" and p.index == 1).bundle)
    features = old.receiver.weights.shape[0]
    reader = ReaderParts(Receiver(old.receiver.senders, np.zeros((features, 1), np.int8), np.zeros(1, np.int32)),
                         old.resolver, Learning.acts(4, 128), WHEEL)
    parts = tuple(replace(p, bundle=reader_to_bundle(reader)) if p.kind == "reader" and p.index == 1 else p
                  for p in device.parts)
    return write_device_bundle(replace(device, parts=parts, outputs=("night-light", "wheel"), feedback=feedback))


def wired_loop(bundle=None, light=lambda t: 100 + 60 * np.sin(t / 7)):
    loop, clock, acted = DeviceLoop(bundle or acting_device()), [0], []
    for name in loop.bundle.inputs:
        loop.input(name, lambda: int(light(clock[0])))
    loop.output("wheel", acted.append)
    loop.output("night-light", lambda decision: None)
    return loop, clock, acted


def run(loop, clock, ticks, each=lambda loop, t: None):
    out = []
    for _ in range(ticks):
        each(loop, clock[0])
        out.append(loop.tick())
        clock[0] += 1
    return out


def test_a_device_bundle_with_an_output_that_acts_opens_and_acts_every_tick():
    loop, clock, acted = wired_loop()
    ticks = run(loop, clock, 5)
    assert acted == [0] * 5 and all(t.acting["wheel"].phase == 0 for t in ticks)


def test_targets_teach_and_taught_starts_acting_through_the_loop():
    loop, clock, acted = wired_loop()
    hand = loop.feedback("hand")
    wish = lambda t: int(np.clip(4 * (60 * np.sin(t / 7)), -500, 500))   # noqa: E731
    teaching = run(loop, clock, 120, lambda loop, t: loop.target(hand, wish(t - 1)) if t else None)
    assert sum("hand" in t.targets for t in teaching) > 100
    loop.taught("wheel")
    after = run(loop, clock, 60)
    assert after[0].taught == ("wheel",) and after[-1].acting["wheel"].phase == 1
    error = np.mean([abs(t.acting["wheel"].value - wish(clock[0] - 60 + k)) for k, t in enumerate(after)])
    assert error < 100 and len(acted) == 180


def test_a_side_moves_the_value_and_a_reference_begins():
    loop, clock, _ = wired_loop()
    hand, line = loop.feedback("hand"), loop.feedback("line")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, 50))
    loop.taught("wheel")
    before = run(loop, clock, 20)[-1].acting["wheel"].value
    loop.side(line, 1)
    after = run(loop, clock, 1)[0]
    assert "line" in after.sides
    loop.reference("wheel")
    assert run(loop, clock, 1)[0].referenced == ("wheel",)
    assert before != after.acting["wheel"].value or before == WHEEL.low


def test_sources_refuse_the_calls_of_another_kind_and_outputs_that_decide_refuse_taught():
    loop, _, _ = wired_loop()
    hand, button = loop.feedback("hand"), loop.feedback("button-1")
    for call in (lambda: loop.press(hand), lambda: loop.reset(hand, 3), lambda: loop.forget(hand),
                 lambda: loop.target(button, 1), lambda: loop.side(hand, 1), lambda: loop.target(hand, 501),
                 lambda: loop.side(loop.feedback("line"), 0), lambda: loop.taught("night-light")):
        with pytest.raises(N3Error):
            call()
    for call in (lambda: loop.target(hand, 1.5), lambda: loop.side(loop.feedback("line"), 0.9)):
        with pytest.raises(ValueError, match="whole number"):
            call()
    with pytest.raises(KeyError):
        loop.taught("tail")


LEFT, RIGHT = Act(-500, 500, -10, 60, 30), Act(-500, 500, 20, 60, 30)
SAW = lambda t: (t % 40) * 10   # noqa: E731


def two_acting_device(feedback=(DeviceFeedback("hand-left", 0, None, "target"), DeviceFeedback("line-left", 0, None, "side"),
                                DeviceFeedback("hand-right", 1, None, "target"), DeviceFeedback("line-right", 1, None, "side"))):
    device = read_device_bundle(DEVICE_V1.read_bytes())
    parts = []
    for part in device.parts:
        if part.kind != "reader":
            parts.append(part)
            continue
        old = _read(part.bundle)
        reader = ReaderParts(Receiver(old.receiver.senders,
                                      np.zeros((old.receiver.weights.shape[0], 1), np.int8), np.zeros(1, np.int32)),
                             old.resolver, Learning.acts(4, 128), (LEFT, RIGHT)[part.index])
        parts.append(replace(part, bundle=reader_to_bundle(reader)))
    return write_device_bundle(replace(device, parts=tuple(parts), outputs=("left", "right"), feedback=feedback))


def wired_two(bundle=None, light=lambda t: 100 + 60 * np.sin(t / 7)):
    loop, clock, acted = DeviceLoop(bundle or two_acting_device()), [0], {"left": [], "right": []}
    for name in loop.bundle.inputs:
        loop.input(name, lambda light=light, clock=clock: int(light(clock[0])))
    loop.output("left", acted["left"].append)
    loop.output("right", acted["right"].append)
    return loop, clock, acted


def teach_both(loop, clock, left, right, ticks=100):
    """Each hand gives its own target every tick after the first, then both outputs are taught."""
    hands = loop.feedback("hand-left"), loop.feedback("hand-right")

    def each(loop, t):
        if t:
            loop.target(hands[0], left(t - 1))
            loop.target(hands[1], right(t - 1))

    run(loop, clock, ticks, each)
    loop.taught("left")
    loop.taught("right")


def test_two_outputs_that_act_both_act_every_tick_from_their_safe_values():
    loop, clock, acted = wired_two()
    ticks = run(loop, clock, 5)
    assert acted == {"left": [-10] * 5, "right": [20] * 5}
    assert all(t.acting["left"].phase == 0 and t.acting["right"].phase == 0 for t in ticks)


def test_a_target_and_taught_reach_only_their_own_output():
    loop, clock, acted = wired_two()
    hand_left = loop.feedback("hand-left")
    ticks = run(loop, clock, 20, lambda loop, t: loop.target(hand_left, 123) if t else None)
    assert all(t.targets == ("hand-left",) for t in ticks[1:])
    assert ticks[-1].acting["left"].value == 123 and ticks[-1].acting["right"].value == RIGHT.safe
    loop.taught("left")
    tick = run(loop, clock, 1)[0]
    assert tick.taught == ("left",)
    assert tick.acting["left"].phase == 1 and tick.acting["right"].phase == 0


def test_two_taught_outputs_each_follow_their_own_wish():
    loop, clock, acted = wired_two()
    wish_left = lambda t: int(np.clip(4 * (60 * np.sin(t / 7)), -500, 500))        # noqa: E731
    wish_right = lambda t: int(np.clip(-3 * (60 * np.sin(t / 7)) - 50, -500, 500))  # noqa: E731
    teach_both(loop, clock, wish_left, wish_right, 120)
    after = run(loop, clock, 60)
    assert after[0].taught == ("left", "right")
    assert all(t.acting["left"].phase == 1 and t.acting["right"].phase == 1 for t in after)
    for name, wish in (("left", wish_left), ("right", wish_right)):
        error = np.mean([abs(t.acting[name].value - wish(clock[0] - 60 + k)) for k, t in enumerate(after)])
        assert error < 100
    assert len(acted["left"]) == len(acted["right"]) == 180


def test_a_side_moves_only_its_own_output_and_starts_a_reference_only_for_it():
    loop, clock, _ = wired_two(light=lambda t: 120)
    line_left = loop.feedback("line-left")
    teach_both(loop, clock, lambda t: 100, lambda t: -100)
    run(loop, clock, 20)
    before = run(loop, clock, 1)[-1].acting
    loop.side(line_left, 1)
    after = run(loop, clock, 1)[0]
    assert "line-left" in after.sides
    assert after.acting["left"].value < before["left"].value
    assert after.acting["right"].value == before["right"].value
    loop.reference("left")
    assert run(loop, clock, 1)[0].referenced == ("left",)


def test_two_taught_outputs_come_back_after_a_restart_with_their_rows():
    loop, clock, _ = wired_two()
    teach_both(loop, clock, SAW, lambda t: 200 - SAW(t))
    run(loop, clock, 10)
    saved = loop.snapshot()
    again, clock2, _ = wired_two()
    again.load(saved)
    assert again.snapshot() == saved
    tick = run(again, clock2, 1)[0]
    assert tick.acting["left"].phase == 1 and tick.acting["right"].phase == 1


def test_a_copy_on_a_new_unit_starts_a_reference_per_acting_output_and_both_act():
    loop, clock, _ = wired_two()
    teach_both(loop, clock, SAW, lambda t: 200 - SAW(t))
    run(loop, clock, 10)
    fresh, clock2, _ = wired_two()
    fresh.load(loop.snapshot("copy"))
    fresh.reference("left")
    fresh.reference("right")
    tick = run(fresh, clock2, 1)[0]
    assert tick.referenced == ("left", "right")
    assert tick.acting["left"].phase == 1 and tick.acting["right"].phase == 1


def test_what_an_acting_output_learnt_comes_back_after_a_restart_with_its_rows():
    loop, clock, _ = wired_loop()
    hand = loop.feedback("hand")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, (t % 40) * 10))
    loop.taught("wheel")
    run(loop, clock, 10)
    saved = loop.snapshot()
    again, clock2, _ = wired_loop()
    again.load(saved)
    assert again.snapshot() == saved                   # the readout, the reference and the rows (16l) all came back
    tick = run(again, clock2, 1)[0]
    assert tick.acting["wheel"].phase == 1             # taught, across the restart
    copy = loop.snapshot("copy")
    features = next(r._reader.receiver.n_features for r in map(Reader, (p.bundle for p in loop.bundle.parts
                                                                       if p.kind == "reader")) if r.acts)
    d = features + 1
    end = len(copy) - 32 - (8 + 16 * d + 4 * (d * (d + 1) // 2))           # the rows follow the readout (16i)
    damaged = bytearray(copy[:-32])
    damaged[end - 4:end] = (2 ** 31 - 1).to_bytes(4, "little")             # a reference deviation beyond what 16l gives
    damaged = bytes(damaged) + hashlib.sha256(bytes(damaged)).digest()
    before = again.snapshot()
    with pytest.raises(N3Error):
        again.load(damaged)
    assert again.snapshot() == before                  # refused, nothing changed


def taught_loop(light=lambda t: 100 + 60 * np.sin(t / 7)):
    loop, clock, acted = wired_loop(light=light)
    hand = loop.feedback("hand")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, int(light(t - 1))))
    loop.taught("wheel")
    run(loop, clock, 10)
    return loop, clock, acted


def test_a_units_look_comes_back_after_a_restart_and_does_not_travel_in_a_copy():
    brighter = lambda t: 160   # noqa: E731
    loop, _, _ = taught_loop()
    travelled = loop.snapshot("copy")
    unit, at, _ = wired_loop(light=brighter)
    unit.load(travelled)
    unit.reference("wheel")
    run(unit, at, 40)                                              # the look is 2^(4 - 2) ticks
    restarted, blind = wired_loop(light=brighter), wired_loop(light=brighter)
    restarted[0].load(unit.snapshot())
    blind[0].load(travelled)                                       # the same copy, never referenced
    assert restarted[0].snapshot() == unit.snapshot()
    # the gate stays shut for a window after a restart, so only the look tells these apart
    values = [[t.acting["wheel"].value for t in run(device, clock, 15)][5:]
              for device, clock in ((unit, at), (restarted[0], restarted[1]), (blind[0], blind[1]))]
    assert values[0] == values[1] != values[2]
    assert unit.snapshot("copy") == travelled                      # nothing of the unit's own goes on


def test_a_local_snapshot_with_an_impossible_look_is_refused():
    loop, clock, _ = taught_loop()
    loop.reference("wheel")
    run(loop, clock, 10)
    damaged = loop.snapshot()[:-32]
    damaged = damaged[:-4] + (2 ** 31 - 1).to_bytes(4, "little")      # the last deviation of the last unit's look
    with pytest.raises(N3Error):
        loop.load(damaged + hashlib.sha256(damaged).digest())


def test_a_look_with_no_reference_to_scale_to_takes_the_reference_itself():
    loop, clock, _ = wired_loop()
    hand = loop.feedback("hand")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, 50))
    again, at, _ = wired_loop()
    again.load(loop.snapshot())                                    # rows kept, the teaching's sums dropped (16l)
    again.taught("wheel")
    before = run(again, at, 20)[-1].acting["wheel"]
    again.reference("wheel")
    run(again, at, 20)
    at[0] -= 20
    assert before.phase == 1 and run(again, at, 20)[-1].acting["wheel"].value == before.value


# --- an output that acts in the deployment file (deployment.md) -----------------------------------------------------

from n3e.deployment import NotStated, parse   # noqa: E402

ROBOT = """
project = "robot"
format = 0

[[inputs]]
name = "camera"
kind = "light"
range = [0, 255]

[[outputs]]
name = "steer"
acts = true
range = [-1000, 1000]
safe = 0
slew_per_s = 2000
rebase_s = 50
step = 0.5

[[feedback]]
output = "steer"
from = "hand"
kind = "target"

[[feedback]]
output = "steer"
from = "line"
kind = "side"
side_step = 100

[[devices]]
name = "body"
inputs = ["camera"]
outputs = ["steer"]
tick_ms = 100
kept_bytes = 131072
"""


def test_an_output_that_acts_and_its_sources_load():
    d = parse(ROBOT)
    steer = d.output("steer")
    assert (steer.acts, steer.range, steer.safe, steer.slew_per_s, steer.classes) == (True, (-1000, 1000), 0, 2000,
                                                                                       None)
    hand, line = d.feedback
    assert (hand.kind, line.kind, line.side_step) == ("target", "side", 100)


@pytest.mark.parametrize("change, message", [
    (("safe = 0\n", ""), "safe"),
    (("range = [-1000, 1000]\n", ""), "range"),
    (("range = [-1000, 1000]", "range = [-40000, 1000]"), "range"),
    (("safe = 0", "safe = 2000"), "safe"),
    (("rebase_s = 50", "rebase_s = 0"), "rebase_s"),
    (("acts = true", 'acts = true\nclasses = ["left", "right"]'), "classes"),
    (("acts = true", "acts = true\nconfirm_step = 0.1"), "confirm_step"),
    (("acts = true", 'acts = "yes"'), "acts"),
    (('kind = "target"', 'kind = "press"'), "press"),
    (('kind = "target"', 'kind = "pull"'), "kind"),
    (("side_step = 100\n", ""), "side_step"),
    (('kind = "target"', 'kind = "target"\nclass = "left"'), "class"),
    (('kind = "target"', 'kind = "side"\nside_step = 50'), "side"),
    (("kept_bytes = 131072", "kept_bytes = 0"), "kept"),
])
def test_what_an_output_that_acts_states_wrongly_is_refused(change, message):
    with pytest.raises(ValueError, match=message):
        parse(ROBOT.replace(*change))


def test_a_target_or_a_side_for_an_output_that_decides_is_refused():
    deciding = ROBOT.replace("acts = true\nrange = [-1000, 1000]\nsafe = 0\nslew_per_s = 2000\n",
                             'classes = ["left", "right"]\n').replace("step = 0.5\n", "")
    with pytest.raises(ValueError, match="target"):
        parse(deciding)


def test_the_build_makes_a_reader_that_acts_from_what_the_project_states():
    from n3e import build
    from tests.test_reader import light_view
    d, view = parse(ROBOT), light_view()
    parts = build.reader_parts(d, "steer", [view], 7)
    assert parts.learning == Learning.acts(9, 128)                    # 50 s of 0.1 s ticks: 2^9; a step of 0.5
    assert parts.act == Act(-1000, 1000, 0, 200, 100)                  # 2000 a second, 200 a 0.1 s tick
    assert parts.receiver.weights.shape == (view.calibration.mean.size, 1) and not parts.receiver.weights.any()
    unstated = parse(ROBOT.replace("step = 0.5\n", ""))
    with pytest.raises(NotStated, match="step"):
        build.reader_parts(unstated, "steer", [view], 7)
