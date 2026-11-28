"""protocol.md and arithmetic.md section 6: codes, nibbles and the v0 message."""
import numpy as np
import pytest

from n3.message import (KIND_PORTS, PORT_IDS, SENDER_NODE, Header, build_message, encode_codes, fit_calibration,
                        fit_port_code, message_size, pack_codes, parse_message, unpack_codes)
from n3.plugins.conv import PORT_COLUMNAR, PORT_WIDE


def test_codes_follow_the_real_rule_within_rounding():
    unit, port_scale = 0.0123, 1.9
    code = fit_port_code(PORT_COLUMNAR, [(216, unit, 255)], port_scale)
    u = np.arange(256)[None, :]
    exact = np.clip(u * unit / port_scale * 15, 0, 15)
    got = encode_codes(code, np.repeat(u, 1, 0)[:, :216])
    assert np.abs(got - exact[:, :216]).max() <= 0.5 + 1e-3 and got.dtype == np.uint8
    assert encode_codes(code, np.full((1, 216), 255)).max() == 15       # values past the clip saturate


def test_the_code_rule_is_the_integer_formula():
    code = fit_port_code(PORT_WIDE, [(12, 0.004, 196 * 255), (24, 0.009, 49 * 255)], 37.0)
    rng = np.random.default_rng(0)
    u = np.hstack([rng.integers(0, 196 * 255 + 1, (5, 12)), rng.integers(0, 49 * 255 + 1, (5, 24))])
    expected, start = [], 0
    for seg in code.segments:
        assert 1 <= seg.shift <= 31 and 0 < seg.mult < 2 ** 16
        assert (196 * 255 if start == 0 else 49 * 255) * seg.mult + 2 ** (seg.shift - 1) < 2 ** 32
        expected.append([[min(15, (int(v) * seg.mult + 2 ** (seg.shift - 1)) >> seg.shift) for v in row]
                         for row in u[:, start:start + seg.count]])
        start += seg.count
    assert encode_codes(code, u).tolist() == np.hstack(expected).tolist()


def test_the_multiplier_uses_the_precision_it_has():
    seg = fit_port_code(PORT_COLUMNAR, [(216, 0.0123, 255)], 1.9).segments[0]
    assert seg.mult >= 2 ** 15 and seg.mult / 2 ** seg.shift == pytest.approx(0.0123 * 15 / 1.9, rel=1e-4)


def test_encode_rejects_values_it_cannot_code():
    code = fit_port_code(PORT_COLUMNAR, [(4, 0.01, 255)], 1.0)
    for bad in ([[0, 1, 2, 2 ** 32]], [[0, -1, 2, 3]], [[0, 1, 2]]):
        with pytest.raises(ValueError):
            encode_codes(code, np.array(bad))


def test_nibbles_pack_high_first_and_pad_an_odd_count_with_zero():
    codes = np.array([[1, 2, 3], [15, 0, 9]], np.uint8)
    packed = pack_codes(codes)
    assert packed.tolist() == [[0x12, 0x30], [0xF0, 0x90]]
    assert np.array_equal(unpack_codes(packed, 3), codes)


def test_a_conv_nodes_message_is_138_bytes_and_little_endian():
    rng = np.random.default_rng(0)
    col, wide = rng.integers(0, 16, 216).astype(np.uint8), rng.integers(0, 16, 36).astype(np.uint8)
    header = Header(sender_id=7, node_type=SENDER_NODE, sequence=0x1234, confidence=0, kind=KIND_PORTS, trace_id=0xBEEF)
    data = build_message(header, [(PORT_COLUMNAR, col), (PORT_WIDE, wide)])
    assert len(data) == 138 == message_size([216, 36]) and message_size([192, 36]) == 126
    assert data[:8] == bytes([7, 1, 0x34, 0x12, 0, 1, 0xEF, 0xBE])
    assert data[8:10] == bytes([PORT_COLUMNAR, 216]) and data[118:120] == bytes([PORT_WIDE, 36])
    got_header, ports = parse_message(data)
    assert got_header == header and np.array_equal(ports[PORT_COLUMNAR], col) and np.array_equal(ports[PORT_WIDE], wide)


def test_sections_go_out_in_ascending_port_id():
    header = Header(1, SENDER_NODE, 0, 0, KIND_PORTS, 0)
    a, b = np.zeros(4, np.uint8), np.ones(2, np.uint8)
    assert build_message(header, [(PORT_WIDE, b), (PORT_COLUMNAR, a)]) == build_message(header, [(PORT_COLUMNAR, a), (PORT_WIDE, b)])


@pytest.mark.parametrize("damage", ["short header", "cut section", "zero count", "repeated port", "kind 0"])
def test_malformed_messages_are_rejected(damage):
    header = Header(1, SENDER_NODE, 0, 0, KIND_PORTS, 0)
    good = bytearray(build_message(header, [(PORT_COLUMNAR, np.zeros(4, np.uint8)), (PORT_WIDE, np.zeros(2, np.uint8))]))
    bad = {"short header": good[:5], "cut section": good[:-1], "zero count": good[:9] + b"\0" + good[10:],
           "repeated port": good[:12] + bytes([PORT_COLUMNAR]) + good[13:], "kind 0": good[:5] + b"\0" + good[6:]}[damage]
    with pytest.raises(ValueError):
        parse_message(bytes(bad))


def test_any_port_id_from_1_to_254_is_a_port_and_0_and_255_are_skipped():
    header = Header(1, SENDER_NODE, 0, 0, KIND_PORTS, 0)
    sections = [(0, np.ones(2, np.uint8)), (3, np.full(4, 5, np.uint8)), (254, np.zeros(3, np.uint8)), (255, np.ones(1, np.uint8))]
    assert list(parse_message(build_message(header, sections), known_ports=PORT_IDS)[1]) == [3, 254]


def test_build_rejects_codes_that_are_not_four_bits():
    with pytest.raises(ValueError):
        build_message(Header(1, SENDER_NODE, 0, 0, KIND_PORTS, 0), [(PORT_COLUMNAR, np.array([16], np.uint8))])


def test_calibration_takes_the_clip_scale_and_floors_the_spread():
    rng = np.random.default_rng(0)
    values = np.abs(rng.normal(size=(5000, 6)))
    values[:, 0] = 0.0                                           # a dead unit
    cal = fit_calibration(values)
    assert cal.scale == pytest.approx(np.percentile(values, 99.9))
    assert cal.spread[0] == pytest.approx(0.01 * np.median(values.std(0))) and (cal.spread[1:] == values.std(0)[1:]).all()
    assert fit_calibration(np.zeros((10, 3))).scale == 1.0       # nothing to clip: any scale works, 1 is safe
