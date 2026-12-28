"""arithmetic.md 16l, "A reference for one input" (decision 96): the look at one input alone, for a sensor replaced on a
unit; every other feature read as before. On the reader (an input named by a group that hears it) and on the device
(by its name), its refusals, and a restart during the look (16i)."""
from dataclasses import replace

import numpy as np
import pytest

from n3e.bundle import read_bundle, read_device_bundle, write_device_bundle
from n3e.parts import ReaderParts, reader_to_bundle
from n3e.receiver import Receiver
from n3e.runtime import C, N3Error
from n3e.snapshot import Acting, readers
from tests.test_acting import (PER, acting_device, features, heard, look_codes, looked, random_codes, run, teach,
                               two_inputs, wired_loop)
from tests.test_snapshot import resealed, sections

DIGEST = 32
MINE, OTHERS = slice(0, PER), slice(PER, 2 * PER)       # the features of group 0's input, and of group 1's


# --- on the reader ---------------------------------------------------------------------------------------------------

def taught(shift=6):
    reader = two_inputs(shift=shift)
    teach(reader, random_codes, lambda f: int(f[0]), 100, np.random.default_rng(8))
    reader.taught()
    return reader


def look(reader, codes_of, at, shift=6):
    for t in range(2 ** (shift - 2)):
        assert reader.acting.looking and not reader.step(heard(codes_of(t), at + t)).acting.gate_open
    assert not reader.acting.looking
    return reader


def other_codes(t):
    """Sender 5 alternates, sender 4 holds still: the other way round from look_codes."""
    return [9] * PER + [10 if t % 2 else 14] * PER


def test_a_look_at_one_input_takes_its_own_reference_and_reads_the_others_as_taught():
    reader = taught()
    before = reader.acting
    reader.reference(0)
    after, whole = look(reader, look_codes, 200).acting, looked()[0].acting
    assert after.own_set
    assert np.array_equal(after.own_mean[MINE], whole.own_mean[MINE])
    assert np.array_equal(after.own_deviation[MINE], whole.own_deviation[MINE])
    assert np.array_equal(after.own_mean[OTHERS], before.reference_mean[OTHERS])
    assert np.array_equal(after.own_deviation[OTHERS], before.reference_deviation[OTHERS])
    assert np.array_equal(after.reference_mean, before.reference_mean)


def test_a_look_at_one_input_keeps_the_others_own_reference():
    reader, _ = looked()
    first = reader.acting
    reader.reference(1)
    after = look(reader, other_codes, 300).acting
    seen = np.array([features(other_codes(t)) for t in range(16)])[:, OTHERS]
    assert after.own_set
    assert np.array_equal(after.own_mean[MINE], first.own_mean[MINE])
    assert np.array_equal(after.own_deviation[MINE], first.own_deviation[MINE])
    assert after.own_mean[OTHERS].tolist() == (seen.mean(axis=0) * 256).astype(int).tolist()
    assert after.own_deviation[OTHERS].tolist() == (seen.std(axis=0) * 256).astype(int).tolist()


def test_while_it_looks_every_feature_reads_as_taught():
    reader = taught()
    reader.reference(0)
    reader.step(heard(look_codes(0), 200))
    a = reader.acting
    assert a.looking and a.own_set and not a.gate_open
    assert np.array_equal(a.own_mean, a.reference_mean) and np.array_equal(a.own_deviation, a.reference_deviation)


def test_a_look_at_one_input_with_no_usable_tick_leaves_it_read_as_taught():
    reader = taught()
    while reader.step([]).acting.usable:                # kept messages expire after 2 x 20 silent ticks
        pass
    reader.reference(0)
    for t in range(16):
        assert not reader.step([]).acting.usable
    a = reader.acting
    assert not a.looking and a.own_set
    assert np.array_equal(a.own_mean, a.reference_mean) and np.array_equal(a.own_deviation, a.reference_deviation)


def test_a_look_at_one_input_is_refused_before_the_reference_and_for_a_group_it_lacks():
    reader = two_inputs()
    reader.step(heard([8] * 8, 0))
    with pytest.raises(N3Error) as refused:
        reader.reference(0)
    assert refused.value.code == C.N3_ERR_STATE
    reader = taught()
    with pytest.raises(N3Error) as refused:
        reader.reference(2)
    assert refused.value.code == C.N3_ERR_ARGUMENT
    assert not reader.acting.looking


# --- on the device ---------------------------------------------------------------------------------------------------

def taught_loop(bundle=None):
    loop, clock, _ = wired_loop(bundle)
    hand = loop.feedback("hand")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, (t % 40) * 10))
    loop.taught("wheel")
    run(loop, clock, 30)
    return loop, clock


def wheel(loop):
    return next(p for p in loop.bundle.parts if p.kind == "reader" and loop.bundle.outputs[p.index] == "wheel")


def features_of(loop, name):
    """The wheel reader's features read from the nodes of input `name`, and the first of its groups that hear it."""
    inputs = {p.sender_id: loop.bundle.inputs[p.index] for p in loop.bundle.parts if p.kind == "node"}
    at, out, first = 0, [], None
    for table in sorted(read_bundle(wheel(loop).bundle).receiver.senders, key=lambda s: s.group):
        if inputs.get(table.sender_id) == name:
            out += range(at, at + len(table.gain))
            first = table.group if first is None else first
        at += len(table.gain)
    return np.array(out), first


def own_reference(loop):
    """(set, M′, S′) of the device's one acting reader: the last of a local snapshot (16i)."""
    f = read_bundle(wheel(loop).bundle).receiver.weights.shape[0]
    own = loop.snapshot()[:-DIGEST][-(4 + 8 * f):]
    return own[0], np.frombuffer(own, "<i4", f, 4), np.frombuffer(own, "<i4", f, 4 + 4 * f)


def teaching(loop):
    """The wheel's teaching reference, M and S, from a local snapshot of a device of acting_device()."""
    (acting,) = [s for s in readers(acting_device(), loop.snapshot()) if isinstance(s, Acting)]
    return acting.mean, acting.spread


LOOK = 4                                    # WHEEL's reader: Learning.acts(4, ...), a look of 2^(4 - 2) ticks


def test_a_device_looks_at_one_input_alone():
    one, clock = taught_loop()
    whole, twin = taught_loop()
    one.reference("wheel", "light-lamp")
    whole.reference("wheel")
    ticks = run(one, clock, LOOK + 2)
    run(whole, twin, LOOK + 2)
    assert "wheel" in ticks[0].referenced
    lamp, _ = features_of(one, "light-lamp")
    window, _ = features_of(one, "light-window")
    (is_set, mean, spread), (_, whole_mean, whole_spread) = own_reference(one), own_reference(whole)
    m, s = teaching(one)
    assert is_set == 1
    assert np.array_equal(mean[lamp], whole_mean[lamp]) and np.array_equal(spread[lamp], whole_spread[lamp])
    assert np.array_equal(mean[window], m[window]) and np.array_equal(spread[window], s[window])


def test_a_restart_during_a_look_at_one_input_starts_that_look_again():
    loop, clock = taught_loop()
    loop.reference("wheel", "light-lamp")
    run(loop, clock, 1)
    data = loop.snapshot()
    (at, *_), = [s for s in sections(loop)[0] if s[3]]
    lamp, first = features_of(loop, "light-lamp")
    assert data[at + 2] == 1 and data[at + 3] == first + 1
    every = bytearray(data)
    every[at + 3] = 0                           # the same look, at every input
    (alone, c1), (whole, c2) = [wired_loop()[:2] for _ in range(2)]
    c1[0] = c2[0] = clock[0]
    alone.load(data)
    whole.load(resealed(every))
    run(alone, c1, LOOK + 1)
    run(whole, c2, LOOK + 1)
    window, _ = features_of(loop, "light-window")
    (is_set, mean, spread), (_, whole_mean, whole_spread) = own_reference(alone), own_reference(whole)
    m, s = teaching(alone)
    assert is_set == 1
    assert np.array_equal(mean[lamp], whole_mean[lamp]) and np.array_equal(spread[lamp], whole_spread[lamp])
    assert np.array_equal(mean[window], m[window]) and np.array_equal(spread[window], s[window])


@pytest.mark.parametrize("change", ["not the first", "no look"])
def test_a_snapshot_whose_look_names_no_inputs_first_group_is_refused(change):
    loop, clock = taught_loop()
    loop.reference("wheel", "light-lamp")
    run(loop, clock, 1)
    data = bytearray(loop.snapshot())
    (at, *_), = [s for s in sections(loop)[0] if s[3]]
    _, first = features_of(loop, "light-lamp")
    if change == "no look":
        data[at + 2] = 0
    else:
        data[at + 3] = first + 2                # the input's second group, not its first
    fresh, _, _ = wired_loop()
    with pytest.raises(N3Error):
        fresh.load(resealed(bytes(data)))


def window_only():
    """acting_device with the wheel's reader hearing light-window's nodes alone."""
    device = read_device_bundle(acting_device())
    part = next(p for p in device.parts if p.kind == "reader" and device.outputs[p.index] == "wheel")
    old = read_bundle(part.bundle)
    window = {p.sender_id for p in device.parts if p.kind == "node" and device.inputs[p.index] == "light-window"}
    senders = tuple(s for s in old.receiver.senders if s.sender_id in window)
    units = sum(len(s.gain) for s in senders)
    reader = ReaderParts(Receiver(senders, np.zeros((units, 1), np.int8), np.zeros(1, np.int32)), old.resolver,
                         old.learning, old.act)
    parts = tuple(replace(p, bundle=reader_to_bundle(reader)) if p is part else p for p in device.parts)
    return write_device_bundle(replace(device, parts=parts))


def test_a_device_refuses_a_look_at_an_input_it_lacks_or_its_reader_does_not_hear_and_at_a_deciding_output():
    loop, clock = taught_loop()
    with pytest.raises(KeyError):
        loop.reference("wheel", "light-moon")
    with pytest.raises(N3Error) as refused:
        loop.reference("night-light", "light-lamp")
    assert refused.value.code == C.N3_ERR_ARGUMENT
    deaf, _ = taught_loop(window_only())
    with pytest.raises(KeyError):
        deaf.reference("wheel", "light-lamp")


def test_a_look_at_one_input_before_the_reference_is_set_is_not_taken():
    loop, clock, _ = wired_loop()
    loop.reference("wheel", "light-lamp")
    (tick,) = run(loop, clock, 1)
    assert tick.referenced == ()
