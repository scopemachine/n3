"""arithmetic.md sections 2 and 8: requantisation and the multiplier export."""
import numpy as np
import pytest

from n3e.quant import mbqm, quantize_multiplier, round_half_away


def spec_mbqm(x, m, s):
    """Section 2, written out for one value with Python's unbounded integers."""
    left, right = max(s, 0), max(-s, 0)
    a = x * 2 ** left
    high = 2 ** 31 - 1 if a == m == -2 ** 31 else (a * m + 2 ** 30) >> 31
    mask = 2 ** right - 1
    return (high >> right) + (1 if (high & mask) > (mask >> 1) + (1 if high < 0 else 0) else 0)


def test_quantize_multiplier_normalises_into_the_upper_half_of_int32():
    assert quantize_multiplier(0.5) == (2 ** 30, 0)
    assert quantize_multiplier(1.0) == (2 ** 30, 1)
    assert quantize_multiplier(0.75) == (3 * 2 ** 29, 0)
    for real in (1e-4, 0.0123, 0.3, 0.999999999999, 7.5):
        m, s = quantize_multiplier(real)
        assert 2 ** 30 <= m < 2 ** 31 and m * 2.0 ** (s - 31) == pytest.approx(real, rel=1e-9)


def test_quantize_multiplier_rejects_what_it_cannot_represent():
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            quantize_multiplier(bad)


def test_mbqm_matches_the_spec_formula_value_by_value():
    rng = np.random.default_rng(0)
    x = np.concatenate([rng.integers(-2 ** 20, 2 ** 20, 2000), [0, 1, -1, 2 ** 20, -2 ** 20]])
    for real in (0.003, 0.25, 0.5, 0.9, 1.7, 5.0):
        m, s = quantize_multiplier(real)
        assert mbqm(x, m, s).tolist() == [spec_mbqm(int(v), m, s) for v in x]


def test_mbqm_rounds_twice_as_tflite_does():
    m, s = quantize_multiplier(0.5)             # shift 0: only the high multiply rounds, and it rounds halves up
    assert mbqm(np.array([1, 3, 5, -1, -3, -5]), m, s).tolist() == [1, 2, 3, 0, -1, -2]
    m, s = quantize_multiplier(0.25)            # exact halves reach the right shift, which rounds them away from zero
    assert mbqm(np.array([2, 6, -2, -6]), m, s).tolist() == [1, 2, -1, -2]


def test_mbqm_takes_one_multiplier_per_channel():
    x = np.array([[100, 100], [-40, -40]])
    pairs = [quantize_multiplier(0.5), quantize_multiplier(2.0)]
    out = mbqm(x, np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs]))
    assert out.tolist() == [[50, 200], [-20, -80]]


def test_mbqm_refuses_values_that_overflow_int32():
    m, s = quantize_multiplier(4.0)
    with pytest.raises(OverflowError):
        mbqm(np.array([2 ** 30]), m, s)


def test_round_half_away():
    assert round_half_away(np.array([0.5, 1.5, -0.5, -1.5, 2.4, -2.6])).tolist() == [1, 2, -1, -2, 2, -3]
