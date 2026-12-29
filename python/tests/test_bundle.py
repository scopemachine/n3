"""bundle.md: a view and a receiver as bytes, and back."""
import hashlib
import struct
from dataclasses import replace

import numpy as np
import pytest

from n3e.bundle import read_bundle, write_bundle
from n3e.front import Unsupported
from n3e.message import fit_port_code
from n3e.receiver import Receiver, SenderTable
from n3e.intakes.conv import PORT_COLUMNAR, PORT_WIDE
from n3e.parts import view_from_bundle as from_bundle, view_to_bundle as to_bundle
from tests.helpers import bank_view
from tests.test_conv import tiny_front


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
    from n3e.policy import Policy
    for policy in (Policy(4, 1, 20, 20, 1234), Policy(4, 1, 20, 20, 1234, 2, stuck_ticks=3000, rest_low=0,
                                                       rest_high=2)):
        assert read_bundle(write_bundle(policy=policy)).policy == policy
    assert (Policy(4, 1, 20, 20, 1).stuck_ticks, Policy(4, 1, 20, 20, 1).rests) == (0, False)   # n³'s default rule


def test_the_container_is_as_specified():
    front, ports, _ = parts()
    data = write_bundle(front=front, ports=ports)
    assert data[:4] == b"N3B\0" and struct.unpack_from("<HH", data, 4) == (1, 2) and len(data) % 4 == 0
    tag, reserved, length = struct.unpack_from("<HHI", data, 8)
    assert (tag, reserved) == (1, 0) and struct.unpack_from("<H", data, 16 + length + (-length % 4))[0] == 2
    assert data[16:25] == bytes([2, 0, 5, 0]) + b"graph"        # FRONT: version 2 of the graph, a name of 5 bytes
    assert write_bundle(front=front, ports=ports) == data          # the same view always gives the same bytes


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


# --- FRONT (bundle.md, 2): a header, then the blob of what it runs ----------------------------------------------------

FRONT_AT = 16                                     # the FRONT payload, in a bundle that starts with it


def front_bytes():
    front, ports, _ = parts()
    return front, bytearray(write_bundle(front=front, ports=ports))


def test_the_front_header_carries_identity_and_declarations():
    front, data = front_bytes()
    version, name_length, reserved = struct.unpack_from("<HBB", data, FRONT_AT)
    name = bytes(data[FRONT_AT + 4:FRONT_AT + 28])
    digest = bytes(data[FRONT_AT + 28:FRONT_AT + 60])
    h, w, c, n_ports, reserved2, scratch, cost, state, blob_length = struct.unpack_from("<HHHBBIIII", data, FRONT_AT + 60)
    assert (version, name_length, reserved, name) == (2, 5, 0, b"graph" + bytes(19))
    assert reserved2 == 0
    assert digest == hashlib.sha256(front.blob).digest() == front.digest and (h, w, c) == front.declared.input_shape
    assert (n_ports, scratch, cost, state) == (2, front.declared.scratch_bytes, front.declared.cost, 0)
    ports = [struct.unpack_from("<BBHI", data, FRONT_AT + 84 + 8 * k) for k in range(n_ports)]
    assert ports == [(p.port_id, 0, p.units, p.largest) for p in front.declared.ports]
    blob_at = FRONT_AT + 84 + 8 * n_ports
    assert blob_length == len(front.blob) and bytes(data[blob_at:blob_at + blob_length]) == front.blob


@pytest.mark.parametrize("change", [lambda d: d.__setitem__(FRONT_AT + 4, ord("k")),                  # "kraph"
                                    lambda d: struct.pack_into("<H", d, FRONT_AT, 1)])                # graph 1
def test_a_front_that_runs_what_is_not_here_is_unsupported(change):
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
    lambda d: struct.pack_into("<I", d, FRONT_AT + 68, 1),          # scratch bytes
    lambda d: struct.pack_into("<I", d, FRONT_AT + 72, 1),          # cost
    lambda d: struct.pack_into("<I", d, FRONT_AT + 76, 4),          # state bytes, for a front that keeps none
    lambda d: struct.pack_into("<I", d, FRONT_AT + 80, 8),          # blob length
    lambda d: struct.pack_into("<I", d, FRONT_AT + 88, 254),        # the columnar port's largest value
    lambda d: d.__setitem__(FRONT_AT + 85, 1),                      # a port's reserved byte
    lambda d: d.__setitem__(FRONT_AT + 67, 1),                      # the header's reserved byte
])
def test_a_front_header_that_disagrees_with_its_blob_is_damaged(damage):
    _, data = front_bytes()
    damage(data)
    with pytest.raises(ValueError) as refused:
        read_bundle(bytes(data))
    assert not isinstance(refused.value, Unsupported)


# --- a front that keeps a state (bundle.md, 2; front.md, 6) ------------------------------------------------------

def payload(data, tag):
    at = 8
    for _ in range(struct.unpack_from("<H", data, 6)[0]):
        found, _, length = struct.unpack_from("<HHI", data, at)
        if found == tag:
            return data[at + 8:at + 8 + length]
        at += 8 + length + (-length % 4)
    raise AssertionError(f"no section {tag}")


def test_a_stateful_front_reads_back():
    parts, _ = bank_view()
    data = to_bundle(parts)
    back = from_bundle(data)
    assert back.front == parts.front and back.front.declared.state_bytes == 4 * (1 + 3 + 1)
    assert struct.unpack_from("<I", payload(data, 1), 76)[0] == back.front.declared.state_bytes


def test_a_views_reserved_bytes_stay_zero():
    """protocol.md, 1 and 5: the header's byte 4, the view card's bytes 2, 3 and 10 and its flags 3 and 4."""
    from n3e.runtime import View
    parts, experience = bank_view()
    view = View(to_bundle(parts))
    reports = [view.step(x) for x in experience[:200]]
    sent = [r.out for r in reports if r.out]
    assert sent and all(m[4] == 0 for m in sent)                                     # the header's reserved byte
    assert all(r.card[2:4] == b"\0\0" and r.card[10] == 0 and not r.card[11] & 0b11000 for r in reports)
