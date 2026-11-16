"""arithmetic.md section 7: standardise, average the senders present, read out."""
import numpy as np
import pytest

from n3.message import Calibration, fit_calibration
from n3.receiver import Receiver, SenderTable, decide, fit_readout, pool, quantise_readout, sender_table, standardise


def table(sender_id, group, gain, offset):
    return SenderTable(sender_id, group, np.asarray(gain, np.uint16), np.asarray(offset, np.int16))


def test_standardise_is_the_integer_formula():
    t = table(1, 0, [300, 300, 65535, 0], [-500, -500, 0, -32768])
    z = standardise(t, np.array([[3, 0, 15, 0]], np.uint8))
    assert z.tolist() == [[25, -31, 511, -511]]


def test_the_mean_rounds_half_up_also_below_zero():
    r = Receiver(senders=(table(1, 0, [16, 16], [0, 0]), table(2, 0, [16, 16], [-96, -80])),
                 weights=np.zeros((2, 2), np.int8), bias=np.zeros(2, np.int32))
    codes = {1: np.array([[0, 0]], np.uint8), 2: np.array([[0, 0]], np.uint8)}       # z = (0, 0) and (-6, -5)
    assert pool(r, codes).tolist() == [[-3, -2]]


def test_an_absent_sender_is_left_out_and_an_absent_group_reads_zero():
    senders = (table(1, 0, [16], [160]), table(2, 0, [16], [320]), table(9, 1, [16], [480]))
    r = Receiver(senders, np.zeros((2, 2), np.int8), np.zeros(2, np.int32))
    codes = {i: np.zeros((3, 1), np.uint8) for i in (1, 2, 9)}
    present = {1: np.array([True, True, False]), 2: np.array([True, False, False]), 9: np.array([True, True, False])}
    assert pool(r, codes, present).tolist() == [[15, 30], [10, 30], [0, 0]]
    assert pool(r, {1: codes[1], 9: codes[9]}).tolist() == [[10, 30]] * 3          # a sender never heard counts as absent


def test_decide_takes_the_lowest_class_among_equals():
    r = Receiver((table(1, 0, [16, 16], [0, 0]),), np.array([[1, 1, 0], [0, 0, 2]], np.int8), np.array([5, 5, 0], np.int32))
    decision, logits = decide(r, np.array([[10, 0], [0, 10]]))
    assert logits.tolist() == [[15, 15, 0], [5, 5, 20]] and decision.tolist() == [0, 2]


def test_receiver_checks_its_shapes():
    with pytest.raises(ValueError):                                  # two senders of one group with different sizes
        Receiver((table(1, 0, [1], [0]), table(2, 0, [1, 1], [0, 0])), np.zeros((1, 2), np.int8), np.zeros(2, np.int32))
    with pytest.raises(ValueError):                                  # the readout does not match the features
        Receiver((table(1, 0, [1], [0]),), np.zeros((3, 2), np.int8), np.zeros(2, np.int32))
    with pytest.raises(ValueError):                                  # a repeated sender id
        Receiver((table(1, 0, [1], [0]), table(1, 0, [1], [0])), np.zeros((1, 2), np.int8), np.zeros(2, np.int32))


def test_sender_table_holds_the_published_calibration():
    rng = np.random.default_rng(0)
    values = np.abs(rng.normal(1.0, 0.5, size=(4000, 5)))
    cal = fit_calibration(values)
    t = sender_table(3, 0, [cal])
    codes = np.clip(np.rint(values / cal.scale * 15), 0, 15).astype(np.uint8)
    z = standardise(t, codes) / 64
    exact = (codes * cal.scale / 15 - cal.mean) / cal.spread
    assert np.abs(z - exact).max() < 0.03 and abs(z.mean()) < 0.05 and z.std() == pytest.approx(1.0, abs=0.05)


def test_sender_table_saturates_instead_of_wrapping():
    cal = Calibration(scale=1000.0, mean=np.array([0.0, 50.0]), std=np.array([0.0, 1.0]))
    t = sender_table(1, 0, [cal])
    assert t.gain.dtype == np.uint16 and t.offset.dtype == np.int16
    assert t.gain[0] == 65535 and t.offset.tolist() == [0, -32768]


def toy_problem(n=600, d=12, classes=3, seed=0):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, classes, n)
    centres = rng.normal(size=(classes, d)) * 64
    return np.rint(centres[y] + 20 * rng.normal(size=(n, d))).astype(np.int32), y


def test_fit_readout_learns_and_survives_quantisation():
    features, y = toy_problem()
    w, b = fit_readout(features[:400], y[:400], 3)
    float_pred = (features[400:] / 64 @ w + b).argmax(1)
    assert (float_pred == y[400:]).mean() > 0.95
    wq, bq = quantise_readout(w, b)
    r = Receiver((table(1, 0, [1] * 12, [0] * 12),), wq, bq)
    assert wq.dtype == np.int8 and bq.dtype == np.int32 and np.abs(wq).max() == 127
    assert (decide(r, features[400:])[0] == float_pred).mean() > 0.97


def test_fit_readout_needs_every_class():
    features, y = toy_problem()
    with pytest.raises(ValueError):
        fit_readout(features, np.zeros_like(y), 3)
