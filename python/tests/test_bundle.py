"""bundle.md: a node and a receiver as bytes, and back."""
import hashlib
import struct
from dataclasses import replace

import numpy as np
import pytest

from n3.bundle import read_bundle, write_bundle
from n3.front import Unsupported
from n3.head import Head
from n3.maintain import Canaries
from n3.message import fit_port_code
from n3.receiver import Receiver, SenderTable
from n3.plugins.conv import PORT_COLUMNAR, PORT_WIDE, ConvGraph, ConvParams
from n3.parts import node_from_bundle as from_bundle, node_to_bundle as to_bundle
from tests.helpers import CANARY_STEPS, bank_demo
from tests.test_plugin_conv import random_layer, tiny_front


def parts():
    rng = np.random.default_rng(0)
    ports = (fit_port_code(PORT_COLUMNAR, [(3, 0.01, 255)], 1.0), fit_port_code(PORT_WIDE, [(2, 0.01, 9180), (3, 0.02, 2295)], 30.0))
    senders = tuple(SenderTable(i, g, rng.integers(0, 65536, 5).astype(np.uint16), rng.integers(-32768, 32768, 5).astype(np.int16))
                    for i, g in ((4, 0), (5, 0), (9, 1)))
    receiver = Receiver(senders, rng.integers(-127, 128, (10, 3)).astype(np.int8), rng.integers(-9999, 9999, 3).astype(np.int32))
    return tiny_front(), ports, receiver


def test_a_bundle_reads_back_what_was_written():
    front, ports, receiver = parts()
    back = read_bundle(write_bundle(front=front, ports=ports, receiver=receiver))
    assert back.front == front and back.front.blob == front.blob and back.ports == ports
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
    front, ports, _ = parts()
    data = write_bundle(front=front, ports=ports)
    assert data[:4] == b"N3B\0" and struct.unpack_from("<HH", data, 4) == (1, 2) and len(data) % 4 == 0
    tag, reserved, length = struct.unpack_from("<HHI", data, 8)
    assert (tag, reserved) == (1, 0) and struct.unpack_from("<H", data, 16 + length + (-length % 4))[0] == 2
    assert data[16:25] == bytes([1, 0, 5, 0]) + b"graph"        # FRONT: plug-in version 1, a name of 5 bytes
    assert write_bundle(front=front, ports=ports) == data          # the same node always gives the same bytes


def test_a_bundle_may_hold_only_some_sections():
    _, _, receiver = parts()
    back = read_bundle(write_bundle(receiver=receiver))
    assert back.front is None and back.ports is None and back.receiver is not None


def test_unknown_sections_are_skipped():
    front, ports, _ = parts()
    data = bytearray(write_bundle(front=front, ports=ports))
    struct.pack_into("<H", data, 6, 3)
    data += struct.pack("<HHI", 999, 0, 5) + b"hello\0\0\0"
    assert read_bundle(bytes(data)).front == front


@pytest.mark.parametrize("damage", ["magic", "version", "truncated", "length past the end", "repeated tag"])
def test_damaged_bundles_are_rejected(damage):
    front, ports, _ = parts()
    data = bytearray(write_bundle(front=front, ports=ports))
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


@pytest.mark.parametrize("port_id", [0, 255])
def test_a_port_id_outside_1_to_254_is_damaged(port_id):
    front, ports, _ = parts()
    with pytest.raises(ValueError, match="port id"):
        read_bundle(write_bundle(front=front, ports=(replace(ports[0], port_id=port_id), ports[1])))


INT32_MAX = 2 ** 31 - 1


def test_a_receiver_bias_that_could_overflow_the_accumulator_is_refused():
    """arithmetic.md, section 7: a damaged or forged bias must not take an int32 sum out of range."""
    _, _, receiver = parts()
    features = receiver.weights.shape[0]
    loud = replace(receiver, bias=np.full_like(receiver.bias, INT32_MAX - features * 511 * 128 + 1))
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(receiver=loud))


def test_a_head_bias_that_could_overflow_is_refused():
    front, ports, _ = parts()
    units = front.declared.ports[0].units
    weights = np.ones((units, 3), np.int8)
    ok = Head(weights, np.array([INT32_MAX - units * 255 * 128, 0, 0], np.int32), 1, 1)
    over = Head(weights, np.array([INT32_MAX - units * 255 * 128 + 1, 0, 0], np.int32), 1, 1)
    read_bundle(write_bundle(front=front, ports=ports, head=ok))
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(front=front, ports=ports, head=over))


def test_a_head_names_the_port_it_reads_and_0_keeps_the_first():
    front, ports, _ = parts()
    columnar, wide = front.declared.ports
    first = Head(np.ones((columnar.units, 2), np.int8), np.zeros(2, np.int32), 1, 1)
    on_wide = Head(np.ones((wide.units, 2), np.int8), np.zeros(2, np.int32), 1, 1, port=PORT_WIDE)
    data = write_bundle(front=front, ports=ports, head=first)
    assert read_bundle(data).head.port == 0
    assert read_bundle(write_bundle(front=front, ports=ports, head=on_wide)).head.port == PORT_WIDE
    offset = data.index(struct.pack("<BBHH", 2, 1, columnar.units, 1))          # HEAD: classes, shift, units, mult
    assert data[offset + 6] == 0                                                 # then the port byte: 0, as before


def test_a_head_must_fit_the_port_it_reads():
    front, ports, _ = parts()
    columnar, wide = front.declared.ports
    with pytest.raises(ValueError, match="port"):                               # no such port
        read_bundle(write_bundle(front=front, ports=ports, head=Head(np.ones((columnar.units, 2), np.int8),
                                                                    np.zeros(2, np.int32), 1, 1, port=7)))
    with pytest.raises(ValueError, match="units"):                              # the wide port has other units
        read_bundle(write_bundle(front=front, ports=ports, head=Head(np.ones((columnar.units, 2), np.int8),
                                                                    np.zeros(2, np.int32), 1, 1, port=PORT_WIDE)))


def test_a_head_bias_is_checked_against_its_ports_largest_value():
    front, ports, _ = parts()
    wide = front.declared.ports[1]
    weights = np.ones((wide.units, 2), np.int8)
    edge = INT32_MAX - wide.units * wide.largest * 128
    read_bundle(write_bundle(front=front, ports=ports, head=Head(weights, np.array([edge, 0], np.int32), 1, 1, port=PORT_WIDE)))
    with pytest.raises(ValueError, match="int32"):
        read_bundle(write_bundle(front=front, ports=ports,
                                 head=Head(weights, np.array([edge + 1, 0], np.int32), 1, 1, port=PORT_WIDE)))


# --- FRONT (bundle.md, 2): a header n³ reads, then a blob only the plug-in reads -----------------------------------

FRONT_AT = 16                                     # the FRONT payload, in a bundle that starts with it


def front_bytes():
    front, ports, _ = parts()
    return front, bytearray(write_bundle(front=front, ports=ports))


def test_the_front_header_carries_identity_and_declarations():
    front, data = front_bytes()
    version, name_length, reserved = struct.unpack_from("<HBB", data, FRONT_AT)
    name = bytes(data[FRONT_AT + 4:FRONT_AT + 28])
    digest = bytes(data[FRONT_AT + 28:FRONT_AT + 60])
    h, w, c, n_ports, scratch, cost, state, blob_length = struct.unpack_from("<BBBBIIII", data, FRONT_AT + 60)
    assert (version, name_length, reserved, name) == (1, 5, 0, b"graph" + bytes(19))
    assert digest == hashlib.sha256(front.blob).digest() == front.digest and (h, w, c) == front.declared.input_shape
    assert (n_ports, scratch, cost, state) == (2, front.declared.scratch_bytes, front.declared.cost, 0)
    ports = [struct.unpack_from("<BBHI", data, FRONT_AT + 80 + 8 * k) for k in range(n_ports)]
    assert ports == [(p.port_id, 0, p.units, p.largest) for p in front.declared.ports]
    blob_at = FRONT_AT + 80 + 8 * n_ports
    assert blob_length == len(front.blob) and bytes(data[blob_at:blob_at + blob_length]) == front.blob


@pytest.mark.parametrize("change", [lambda d: d.__setitem__(FRONT_AT + 4, ord("k")),                  # "kraph"
                                    lambda d: struct.pack_into("<H", d, FRONT_AT, 2)])                # graph 2
def test_a_plugin_the_runtime_has_not_registered_is_unsupported(change):
    _, data = front_bytes()
    change(data)
    with pytest.raises(Unsupported, match="aph"):
        read_bundle(bytes(data))


@pytest.mark.parametrize("damage", [
    lambda d: d.__setitem__(FRONT_AT + 2, 0),                       # a name of no bytes
    lambda d: d.__setitem__(FRONT_AT + 2, 25),                      # longer than 24
    lambda d: d.__setitem__(FRONT_AT + 3, 1),                       # reserved
    lambda d: d.__setitem__(FRONT_AT + 9, 1),                       # a byte after the name
    lambda d: d.__setitem__(FRONT_AT + 28, d[FRONT_AT + 28] ^ 1),   # the digest
    lambda d: d.__setitem__(FRONT_AT + 59, d[FRONT_AT + 59] ^ 1),   # its last byte
    lambda d: d.__setitem__(FRONT_AT + 116, d[FRONT_AT + 116] ^ 1), # the blob itself: its digest no longer holds
    lambda d: d.__setitem__(FRONT_AT + 60, 7),                      # input height
    lambda d: struct.pack_into("<I", d, FRONT_AT + 64, 1),          # scratch bytes
    lambda d: struct.pack_into("<I", d, FRONT_AT + 68, 1),          # cost
    lambda d: struct.pack_into("<I", d, FRONT_AT + 72, 4),          # state bytes, for a front that keeps none
    lambda d: struct.pack_into("<I", d, FRONT_AT + 76, 8),          # blob length
    lambda d: struct.pack_into("<I", d, FRONT_AT + 84, 254),        # the columnar port's largest value
    lambda d: d.__setitem__(FRONT_AT + 81, 1),                      # a port's reserved byte
])
def test_a_front_header_that_disagrees_with_its_blob_is_damaged(damage):
    _, data = front_bytes()
    damage(data)
    with pytest.raises(ValueError) as refused:
        read_bundle(bytes(data))
    assert not isinstance(refused.value, Unsupported)


def test_a_shadow_has_the_fronts_plugin_input_and_ports():
    front, ports, _ = parts()
    rng = np.random.default_rng(5)
    twin = ConvGraph(ConvParams((6, 6, 1), (random_layer(rng, 1, 2, True), random_layer(rng, 2, 3, True))),
                      (1.0, 1.0)).make()[0]
    back = read_bundle(write_bundle(front=front, ports=ports, shadow=twin))
    assert back.shadow == twin and back.shadow != front
    other = ConvGraph(ConvParams((6, 6, 1), (random_layer(rng, 1, 2, True), random_layer(rng, 2, 4, True))),
                       (1.0, 1.0)).make()[0]
    with pytest.raises(ValueError, match="shadow"):
        read_bundle(write_bundle(front=front, ports=ports, shadow=other))



# --- a front that keeps a state, and its canaries (bundle.md, 2 and 12; front.md, 6) ---------------------------------

def payload(data, tag):
    at = 8
    for _ in range(struct.unpack_from("<H", data, 6)[0]):
        found, _, length = struct.unpack_from("<HHI", data, at)
        if found == tag:
            return data[at + 8:at + 8 + length]
        at += 8 + length + (-length % 4)
    raise AssertionError(f"no section {tag}")


def test_a_stateful_front_and_its_canaries_of_several_steps_read_back():
    parts, _ = bank_demo()
    data = to_bundle(parts)
    back = from_bundle(data)
    assert back.front == parts.front and back.front.declared.state_bytes == 4 * (1 + 3 + 1)
    assert struct.unpack_from("<I", payload(data, 1), 72)[0] == back.front.declared.state_bytes
    assert payload(data, 11)[:4] == bytes([3, 2, parts.canaries.threshold, CANARY_STEPS - 1])
    assert back.canaries.steps == CANARY_STEPS and np.array_equal(back.canaries.recorded, parts.canaries.recorded)
    assert np.array_equal(back.canaries.inputs, parts.canaries.inputs)


def test_canaries_of_several_steps_need_a_front_that_keeps_a_state():
    front = tiny_front()
    h, w, _ = front.declared.input_shape
    canaries = Canaries(np.zeros((4, h, w), np.uint8), np.zeros((2, 3), np.uint8), steps=2)
    with pytest.raises(ValueError, match="state"):
        read_bundle(write_bundle(front=front, canaries=canaries))


# --- a node without a head (bundle.md, 5) -------------------------------------------------------------------------

def test_a_node_without_a_head_reads_back_without_one_and_keeps_no_canaries():
    parts, _ = bank_demo()
    back = from_bundle(to_bundle(replace(parts, head=None, canaries=None)))
    assert back.head is None and back.canaries is None and back.front == parts.front
    with pytest.raises(ValueError, match="head"):
        read_bundle(write_bundle(front=parts.front, canaries=parts.canaries))
