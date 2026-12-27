"""arithmetic.md 16l, "The step's gains" (experimental): a share of the step per input (the bias, then each feature)
the firmware sets, and the last tick's readout and deviation it reads to choose them. Whole gains are the step as it
was; the rest is mirrored in integers."""
from dataclasses import replace

import numpy as np
import pytest

from n3.parts import reader_to_bundle
from n3.reader import Learning
from n3.runtime import N3Error, Reader
from tests.test_acting import (SENDERS, acting_parts, heard, linear, means_of, random_codes, rdiv_py, run, teach,
                               two_inputs, wired_loop)

W_MAX = 1 << 24
X_BIAS = 64
FEATURES = len(SENDERS) * 4
INPUTS = FEATURES + 1                    # the bias's gain, then each feature's
WHOLE = [256] * INPUTS


def taught(step=256, seed=3):
    rng = np.random.default_rng(seed)
    reader = two_inputs(step=step)
    teach(reader, random_codes, linear, 200, rng)
    reader.taught()
    return reader, rng


def after_the_rule(reader, gains, target, step):
    """16l's step on the reader's last tick, in integers: the weights and the bias it should have after the target."""
    delta = reader.acting.deviation.astype(np.int64)
    taken = [rdiv_py(step * int(g), 256) for g in gains]                 # the step each input takes, the bias first
    total = int((delta * delta).sum()) + X_BIAS * X_BIAS
    x, readout = reader.input.astype(np.int64), reader.readout
    weights, bias = readout.weights[:, 0].astype(np.int64), int(readout.bias[0])
    error = target * 256 - (bias + int(x @ weights))
    new = np.array([min(max(int(w) + rdiv_py(taken[j + 1] * int(d) * error, 256 * total), -W_MAX), W_MAX)
                    for j, (w, d) in enumerate(zip(weights, delta))], np.int64)
    return new, bias - int((new - weights) @ means_of(reader)) + rdiv_py(taken[0] * X_BIAS * X_BIAS * error, 256 * total)


def moment(reader, rng, t=300):
    reader.step(heard(random_codes(t, rng), t))


def test_a_reader_starts_with_whole_gains_and_takes_the_step_as_it_did():
    reader, rng = taught(step=128)
    moment(reader, rng)
    wanted = after_the_rule(reader, WHOLE, 400, 128)

    reader.target(400)

    np.testing.assert_array_equal(reader.readout.weights[:, 0], wanted[0])
    assert int(reader.readout.bias[0]) == wanted[1]


def test_gains_set_take_the_step_by_the_rule():
    reader, rng = taught(step=128)
    gains = rng.integers(0, 257, INPUTS)
    reader.gains(gains)
    moment(reader, rng)
    wanted = after_the_rule(reader, gains, -350, 128)

    reader.target(-350)

    np.testing.assert_array_equal(reader.readout.weights[:, 0], wanted[0])
    assert int(reader.readout.bias[0]) == wanted[1]


def test_a_feature_with_no_gain_keeps_its_weight_and_the_others_take_the_step():
    reader, rng = taught(step=256)
    before = reader.readout.weights[:, 0].copy()
    gains = np.full(INPUTS, 256)
    gains[[2 + 1, 5 + 1]] = 0
    reader.gains(gains)
    moment(reader, rng)

    reader.target(500)

    after = reader.readout.weights[:, 0]
    assert after[2] == before[2] and after[5] == before[5] and (after != before).sum() > 0


def moved_by(reader, rng, gains, target):
    """How far the readout at the moment just heard moves under a target, and the error it was measured against."""
    reader.gains(gains)
    moment(reader, rng)
    x = reader.input.astype(np.int64)
    before = int(reader.readout.bias[0]) + int(x @ reader.readout.weights[:, 0].astype(np.int64))
    reader.target(target)
    after = int(reader.readout.bias[0]) + int(x @ reader.readout.weights[:, 0].astype(np.int64))
    return after - before, target * 256 - before


def test_whatever_the_gains_the_moment_moves_toward_the_target_by_at_most_the_steps_share():
    rng = np.random.default_rng(21)
    for _ in range(12):
        reader, _ = taught(step=128, seed=int(rng.integers(100)))
        change, error = moved_by(reader, rng, rng.integers(0, 257, INPUTS), -300)
        assert change * error >= 0 and abs(change) <= abs(error) // 2 + 4 * FEATURES * 256


def test_the_same_gain_on_every_input_makes_the_step_that_share_of_itself():
    whole, half, none = [], [], []
    for gain, kept in ((256, whole), (128, half), (0, none)):
        reader, rng = taught(step=256, seed=5)
        kept.append(moved_by(reader, np.random.default_rng(8), np.full(INPUTS, gain), 400))
    (full, error), (partial, _), (nothing, _) = whole[0], half[0], none[0]
    assert abs(full - error) <= 4 * FEATURES * 256                  # a whole step reads the target
    assert abs(partial - full // 2) <= 4 * FEATURES * 256
    assert nothing == 0


def test_gains_stay_until_set_again_and_a_whole_set_returns_the_step():
    reader, rng = taught(step=128)
    reader.gains(np.zeros(INPUTS, int))
    moment(reader, rng)
    reader.target(200)
    reader.gains(WHOLE)
    moment(reader, rng, 301)
    wanted = after_the_rule(reader, WHOLE, -200, 128)

    reader.target(-200)

    np.testing.assert_array_equal(reader.readout.weights[:, 0], wanted[0])


@pytest.mark.parametrize("gains", [[257] * INPUTS, [-1] + [256] * (INPUTS - 1), [256] * FEATURES, [256] * (INPUTS + 1)])
def test_gains_outside_0_to_256_or_of_the_wrong_length_are_refused_and_change_nothing(gains):
    reader, rng = taught(step=128)
    kept = np.arange(INPUTS) * 7 % 257
    reader.gains(kept)
    with pytest.raises((N3Error, ValueError, OverflowError)):
        reader.gains(gains)
    moment(reader, rng)
    wanted = after_the_rule(reader, kept, 100, 128)

    reader.target(100)

    np.testing.assert_array_equal(reader.readout.weights[:, 0], wanted[0])


def test_the_last_input_is_the_readout_and_the_deviation_the_next_target_will_use():
    reader, rng = taught()
    moment(reader, rng)

    readout, deviation = reader.last_input()

    x, taught_readout = reader.input.astype(np.int64), reader.readout
    assert readout == int(taught_readout.bias[0]) + int(x @ taught_readout.weights[:, 0].astype(np.int64))
    np.testing.assert_array_equal(deviation, reader.acting.deviation)
    assert deviation.dtype == np.int16 and len(deviation) == FEATURES


def test_with_nothing_usable_heard_there_is_no_last_input():
    reader, rng = taught()
    moment(reader, rng)
    for _ in range(70):                          # kept messages expire after 2 x 20 ticks
        reader.step([])

    assert reader.last_input() is None


def test_a_reader_that_does_not_act_has_neither_gains_nor_a_last_input():
    parts = replace(acting_parts(classes=2), learning=Learning(4, 128), act=None)
    plain = Reader(reader_to_bundle(parts))

    with pytest.raises(N3Error):
        plain.gains(np.full(INPUTS, 256))
    with pytest.raises(N3Error):
        plain.last_input()


# --- through a device ---------------------------------------------------------------------------------------------


def teaching_loop(ticks=120):
    loop, clock, acted = wired_loop()
    loop.hand = loop.feedback("hand")
    run(loop, clock, ticks, lambda loop, t: loop.target(loop.hand, 5 * (t % 40) - 100) if t else None)
    loop.taught("wheel")
    run(loop, clock, 3)
    return loop, clock, acted


def test_a_device_gives_the_readout_and_deviation_of_an_output_that_acts():
    loop, clock, acted = teaching_loop()

    readout, deviation = loop.acting_input("wheel")

    asked = max(-500, min(500, rdiv_py(readout, 256)))
    assert abs(asked - acted[-1]) <= 60 and len(deviation) > 0
    if abs(asked - acted[-2]) <= 60:
        assert asked == acted[-1]


def test_a_device_takes_gains_for_an_output_that_acts_and_refuses_the_rest():
    loop, clock, acted = teaching_loop()
    _, deviation = loop.acting_input("wheel")
    loop.gains("wheel", np.full(len(deviation) + 1, 256))
    with pytest.raises(N3Error):
        loop.gains("wheel", np.full(len(deviation), 256))
    with pytest.raises(N3Error):
        loop.gains("wheel", np.full(len(deviation) + 1, 300))
    with pytest.raises(N3Error):
        loop.gains("night-light", np.full(len(deviation) + 1, 256))
    with pytest.raises(N3Error):
        loop.gains("nowhere", np.full(len(deviation) + 1, 256))
    with pytest.raises(N3Error):
        loop.acting_input("night-light")


def test_gains_of_zero_through_a_device_change_what_the_next_ticks_act():
    whole, clock_a, acted_a = teaching_loop()
    zero, clock_b, acted_b = teaching_loop()
    _, deviation = zero.acting_input("wheel")
    zero.gains("wheel", np.zeros(len(deviation) + 1, int))
    for loop, clock in ((whole, clock_a), (zero, clock_b)):
        run(loop, clock, 30, lambda loop, t: loop.target(loop.hand, 400 if t % 2 else -400))

    assert acted_a[-30:] != acted_b[-30:]
