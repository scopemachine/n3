"""arithmetic.md 16l, "The rows' unit": what the pairs a reader that acts keeps stand for, however long its teaching."""
import numpy as np
import pytest

from n3e._native import ffi, lib
from tests.test_acting import features, heard, linear, teach, two_inputs

RIDGE = 1049 / 256                          # P_A in x's units squared: what the refit adds to a feature's own pair
X_BIAS = 64


def taught_rows(codes):
    reader = two_inputs()
    teach(reader, lambda t, _: codes[t], linear, len(codes), None)
    return reader


@pytest.mark.parametrize("rows, unit, off", [(8000, 1, 0), (20000, 4, RIDGE / 100)])
def test_the_pairs_are_the_sums_of_the_products_and_past_8000_rows_as_good_as_them(rows, unit, off):
    codes = np.random.default_rng(3).integers(0, 16, (rows, 8))
    reader = taught_rows(codes)              # named: the pairs are read from its memory, which goes when it does
    kept = np.frombuffer(ffi.buffer(reader._rows.gram, 4 * 45), np.int32).astype(np.int64)
    u = np.hstack([np.full((rows, 1), X_BIAS), features(codes)]).astype(np.int64)
    assert np.abs(kept * unit - (u.T @ u)[np.triu_indices(9)]).max() / rows <= off


def test_a_lesson_told_twenty_times_over_teaches_what_it_teaches_once():
    lesson = np.random.default_rng(4).integers(0, 16, (1000, 8))
    said = []
    for times in (1, 20):
        reader = taught_rows(np.tile(lesson, (times, 1)))
        reader.taught()
        said.append([reader.step(heard(codes, t)).acting.value for t, codes in enumerate(lesson[:200])])
    assert np.abs(np.subtract(*said)).max() <= 1
    assert np.abs(np.array(said[1]) - [linear(features(codes)) for codes in lesson[:200]]).max() <= 2


def test_a_pair_takes_four_bytes_to_keep_and_four_to_refit():
    d, pairs = 513, 513 * 514 // 2
    assert lib.n3_refit_work_bytes(d, 1) <= 4 * pairs + 64 * d
    assert lib.n3_rows_bytes(two_inputs()._reader) == 8 * 2 * 9 + 4 * 45 + 4          # nine entries, whole 8-byte words
