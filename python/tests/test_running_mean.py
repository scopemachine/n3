"""arithmetic.md 16e and 16l, decision 97: a running mean that gathers no rounding. The rebased reader's mean and
deviation and the acting gate's mean are kept with r more bits than they read, so over many windows they settle on
the features' own mean and deviation, and reach a level they climb to, at any window."""
import numpy as np
import pytest

from n3.parts import ReaderParts, reader_to_bundle
from n3.policy import ResolverPolicy
from n3.reader import Learning
from n3.receiver import Receiver, SenderTable
from n3.runtime import Reader
from tests.test_acting import PER, SCALE, SENDERS, heard, two_inputs

FEATURES = len(SENDERS) * PER
DEVIATION = 64 * 256                     # one standard deviation, in 1/256 of a z unit


def rebased(shift):
    """16e's reader of corrections on two_inputs' tables: feature = SCALE x (code - 8)."""
    tables = tuple(SenderTable(s, g, np.full(PER, 16 * SCALE, np.uint16), np.full(PER, -128 * SCALE, np.int16))
                   for g, s in enumerate(SENDERS))
    receiver = Receiver(tables, np.zeros((FEATURES, 2), np.int8), np.zeros(2, np.int32))
    return Reader(reader_to_bundle(ReaderParts(receiver, ResolverPolicy(20, 1, 20, 20),
                                               Learning(rebase_shift=shift, step=128))))


def run(reader, codes_of, ticks, start=0):
    for t in range(start, start + ticks):
        reader.step(heard([codes_of(t)] * FEATURES, t))
    return reader


def swinging(t):
    """Codes 4 and 12 in turn: features of -64 and +64 z, mean 0 and deviation 64 exactly, with no sampling noise."""
    return 12 if t % 2 else 4


def rebase_means(reader):
    return np.array([reader._state.mean[j] for j in range(FEATURES)], np.int64)


def rebase_deviations(reader):
    return np.array([reader._state.deviation[j] for j in range(FEATURES)], np.int64)


def swung(reader, shift, read):
    """What `read` gives over the last swing of twelve windows: a running mean lags its input, so it sits half a step
    above its centre after a high tick and below after a low one, and the deviation from it is less than 64 z by
    16384 / 2^(r + 1), in exact arithmetic."""
    run(reader, swinging, (12 << shift) - 1)
    low = read(reader)
    return low, read(run(reader, swinging, 1, start=(12 << shift) - 1))


def lag(shift):
    return DEVIATION >> (shift + 1)


@pytest.mark.parametrize("shift", [6, 10])
def test_a_rebased_reader_settles_on_its_features_mean_and_deviation(shift):
    (low, deviation), (high, _) = swung(rebased(shift), shift, lambda r: (rebase_means(r), rebase_deviations(r)))
    assert np.abs(low + high).max() <= 2                                 # twice the centre, 1/256 z; less is better
    assert np.abs(DEVIATION - lag(shift) - deviation).max() <= 2         # 1/256 z from the exact; less is better


@pytest.mark.parametrize("shift", [6, 10])
def test_a_rebased_mean_reaches_a_level_it_climbs_to(shift):
    reader = run(run(rebased(shift), lambda t: 8, 1 << shift), lambda t: 9, 16 << shift, start=1 << shift)
    assert rebase_means(reader).tolist() == [SCALE * 256] * FEATURES     # code 9 reads 16 z, exactly


@pytest.mark.parametrize("shift", [6, 10])
def test_the_acting_gate_settles_on_its_features_mean(shift):
    (low, square), (high, _) = swung(two_inputs(shift=shift), shift, lambda r: (r.acting.mean, r.acting.square))
    assert np.abs(low.astype(np.int64) + high).max() <= 2                # twice the centre, 1/256 z; less is better
    assert np.abs(DEVIATION - lag(shift) - np.sqrt(square)).max() <= 2   # its square's root; less is better


@pytest.mark.parametrize("shift", [6, 10])
def test_the_acting_gate_mean_reaches_a_level_it_climbs_to(shift):
    reader = run(run(two_inputs(shift=shift), lambda t: 8, 1 << shift), lambda t: 9, 16 << shift, start=1 << shift)
    assert reader.acting.mean.tolist() == [SCALE * 256] * FEATURES
