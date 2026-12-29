"""Requantisation and rounding (spec/arithmetic.md, sections 2 and 8): the TFLite int8 conventions."""
import math

import numpy as np

INT32_MIN, INT32_MAX, UINT32_MAX = -2 ** 31, 2 ** 31 - 1, 2 ** 32 - 1


def round_half_away(x):
    """Round to nearest, halves away from zero (numpy's rint rounds halves to even)."""
    x = np.asarray(x, np.float64)
    return (np.sign(x) * np.floor(np.abs(x) + 0.5)).astype(np.int64)


def whole_numbers(values, kind, low, high, where):
    """`values`, one or an array of them a tick, as whole numbers of `kind`, each unchanged, or refused with the first tick
    (from 1) that holds one that is not whole or lies outside `low` to `high`."""
    values = np.asarray(values)
    if values.size and values.dtype.kind not in "biuf":
        raise ValueError(f"{where}: whole numbers of {low} to {high}, not {values.dtype}")
    if values.dtype.kind in "biu" and (not values.size or low <= values.min() and values.max() <= high):
        return values.astype(kind, copy=False)                                       # the usual: hours of a camera, looked at once
    fits = (values >= low) & (values <= high) & (values == np.rint(values))         # a NaN is none of the three
    if not fits.all():
        at = tuple(np.argwhere(~fits)[0])
        raise ValueError(f"{where}: whole numbers of {low} to {high}, and number {at[0] + 1} holds {values[at]}")
    return values.astype(kind)


def whole_number(value, where, low=INT32_MIN, high=INT32_MAX):
    """`value` as an int, unchanged and within `low` to `high`, or refused: a half is not cut, nor a nothing read as 0."""
    whole = int(value) if isinstance(value, (int, np.integer, np.bool_)) or getattr(value, "is_integer", lambda: False)() else None
    if whole is None or not low <= whole <= high:
        raise ValueError(f"{where} is {value!r:.40}; a device takes a whole number, {low} to {high}")
    return whole


def quantize_multiplier(real):
    """A positive real factor as (multiplier in [2^30, 2^31), shift): real ≈ multiplier × 2^(shift − 31)."""
    if not (math.isfinite(real) and real > 0):
        raise ValueError(f"a multiplier must be positive and finite, not {real!r}")
    fraction, shift = math.frexp(real)
    multiplier = math.floor(fraction * 2 ** 31 + 0.5)
    if multiplier == 2 ** 31:
        multiplier, shift = 2 ** 30, shift + 1
    return multiplier, shift


def mbqm(x, multiplier, shift):
    """x × multiplier × 2^(shift − 31) with TFLite's double rounding; multiplier and shift broadcast against x
    (one per channel on the last axis). Returns int64 values that fit int32."""
    x, multiplier, shift = (np.asarray(v, np.int64) for v in (x, multiplier, shift))
    left, right = np.maximum(shift, 0), np.maximum(-shift, 0)
    a = x << left
    if a.size and (a.min() < INT32_MIN or a.max() > INT32_MAX):
        raise OverflowError("the left-shifted value does not fit int32")
    high = np.where((a == INT32_MIN) & (multiplier == INT32_MIN), INT32_MAX, (a * multiplier + 2 ** 30) >> 31)
    mask = (np.int64(1) << right) - 1
    threshold = (mask >> 1) + (high < 0)
    return (high >> right) + ((high & mask) > threshold)


def fixed_point_u16(factor, largest=0):
    """A positive factor as (mult, shift): factor ≈ mult / 2^shift with the largest shift in 1-31 for which mult fits
    uint16 and `largest × mult + 2^(shift − 1)` fits uint32 (the bound of the code rule)."""
    for shift in range(31, 0, -1):
        mult = int(round_half_away(factor * 2 ** shift))
        if 0 < mult < 2 ** 16 and largest * mult + 2 ** (shift - 1) < 2 ** 32:
            return mult, shift
    raise ValueError(f"no 16-bit multiplier represents the factor {factor}")


def isqrt(value):
    """Integer square root (floor) of a non-negative integer."""
    return math.isqrt(int(value))
