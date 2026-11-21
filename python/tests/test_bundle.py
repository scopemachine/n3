"""bundle.md: a node and a receiver as bytes, and back."""
import struct
from dataclasses import replace

import numpy as np
import pytest

from n3.bundle import read_bundle, write_bundle
from n3.message import PORT_COLUMNAR, PORT_WIDE, fit_port_code
from n3.receiver import Receiver, SenderTable
from tests.test_core import tiny_core


def parts():
    rng = np.random.default_rng(0)
    ports = (fit_port_code(PORT_COLUMNAR, [(3, 0.01, 255)], 1.0), fit_port_code(PORT_WIDE, [(2, 0.01, 9180), (3, 0.02, 2295)], 30.0))
    senders = tuple(SenderTable(i, g, rng.integers(0, 65536, 5).astype(np.uint16), rng.integers(-32768, 32768, 5).astype(np.int16))
                    for i, g in ((4, 0), (5, 0), (9, 1)))
    receiver = Receiver(senders, rng.integers(-127, 128, (10, 3)).astype(np.int8), rng.integers(-9999, 9999, 3).astype(np.int32))
    return tiny_core(), ports, receiver


def same_core(a, b):
    return (a.input_shape, a.input_zero_point, a.template) == (b.input_shape, b.input_zero_point, b.template) and all(
        np.array_equal(getattr(x, f), getattr(y, f)) and getattr(x, f).dtype == getattr(y, f).dtype
        for x, y in zip(a.layers, b.layers) for f in ("weights", "bias", "multiplier", "shift")) and all(
        (x.pool, x.out_zero_point) == (y.pool, y.out_zero_point) for x, y in zip(a.layers, b.layers))


def test_a_bundle_reads_back_what_was_written():
    core, ports, receiver = parts()
    back = read_bundle(write_bundle(core=core, ports=ports, receiver=receiver))
    assert same_core(core, back.core) and back.ports == ports
    assert all(a.sender_id == b.sender_id and a.group == b.group and np.array_equal(a.gain, b.gain)
               and np.array_equal(a.offset, b.offset) for a, b in zip(receiver.senders, back.receiver.senders))
    assert np.array_equal(receiver.weights, back.receiver.weights) and np.array_equal(receiver.bias, back.receiver.bias)


def test_a_policy_reads_back_with_its_stuck_rule():
    from n3.policy import Policy
    for policy in (Policy(4, 1, 20, 20, 1234), Policy(4, 1, 20, 20, 1234, 2, 1, stuck_ticks=3000, rest_low=0,
                                                       rest_high=2)):
        assert read_bundle(write_bundle(policy=policy)).policy == policy
    assert (Policy(4, 1, 20, 20, 1).stuck_ticks, Policy(4, 1, 20, 20, 1).rests) == (0, False)   # n³'s default rule


def test_the_container_is_as_specified():
    core, ports, _ = parts()
    data = write_bundle(core=core, ports=ports)
    assert data[:4] == b"N3B\0" and struct.unpack_from("<HH", data, 4) == (1, 2) and len(data) % 4 == 0
    tag, reserved, length = struct.unpack_from("<HHI", data, 8)
    assert (tag, reserved) == (1, 0) and struct.unpack_from("<H", data, 16 + length + (-length % 4))[0] == 2
    assert data[16:22] == bytes([1, 2, 6, 6, 1, 0x80])          # template, layers, h, w, channels, zero point -128
    assert write_bundle(core=core, ports=ports) == data          # the same node always gives the same bytes


def test_a_bundle_may_hold_only_some_sections():
    _, _, receiver = parts()
    back = read_bundle(write_bundle(receiver=receiver))
    assert back.core is None and back.ports is None and back.receiver is not None


def test_unknown_sections_are_skipped():
    core, ports, _ = parts()
    data = bytearray(write_bundle(core=core, ports=ports))
    struct.pack_into("<H", data, 6, 3)
    data += struct.pack("<HHI", 999, 0, 5) + b"hello\0\0\0"
    assert same_core(core, read_bundle(bytes(data)).core)


@pytest.mark.parametrize("damage", ["magic", "version", "truncated", "length past the end", "repeated tag"])
def test_damaged_bundles_are_rejected(damage):
    core, ports, _ = parts()
    data = bytearray(write_bundle(core=core, ports=ports))
    if damage == "magic":
        data[0] = ord("X")
    elif damage == "version":
        struct.pack_into("<H", data, 4, 2)
    elif damage == "truncated":
        data = data[:-8]
    elif damage == "length past the end":
        struct.pack_into("<I", data, 12, len(data))
    else:
        length = struct.unpack_from("<I", data, 12)[0]
        struct.pack_into("<H", data, 16 + length + (-length % 4), 1)
    with pytest.raises(ValueError):
        read_bundle(bytes(data))


INT32_MAX = 2 ** 31 - 1


def test_a_bias_that_could_overflow_the_accumulator_is_refused():
    """arithmetic.md, sections 3, 7 and 10: a damaged or forged bias must not take an int32 sum out of range."""
    core, ports, receiver = parts()
    layer = core.layers[0]
    kh, kw, ci = layer.weights.shape[1:]
    edge = INT32_MAX - kh * kw * ci * 255 * 128
    fits = replace(core, layers=(replace(layer, bias=np.full_like(layer.bias, -edge)),) + core.layers[1:])
    read_bundle(write_bundle(core=fits, ports=ports))                                     # just inside: accepted
    over = replace(core, layers=(replace(layer, bias=np.full_like(layer.bias, -edge - 1)),) + core.layers[1:])
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(core=over, ports=ports))
    features = receiver.weights.shape[0]
    loud = replace(receiver, bias=np.full_like(receiver.bias, INT32_MAX - features * 511 * 128 + 1))
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(receiver=loud))


def test_a_head_bias_that_could_overflow_is_refused():
    from n3.head import Head
    units = 216
    weights = np.ones((units, 3), np.int8)
    ok = Head(weights, np.array([INT32_MAX - units * 255 * 128, 0, 0], np.int32), 1, 1)
    over = Head(weights, np.array([INT32_MAX - units * 255 * 128 + 1, 0, 0], np.int32), 1, 1)
    core, ports, _ = parts()
    read_bundle(write_bundle(core=core, ports=ports, head=ok))
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(core=core, ports=ports, head=over))
