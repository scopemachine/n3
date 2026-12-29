"""arithmetic.md section 7b and protocol.md section 6: the published calibration, its table and its update."""
import numpy as np
import pytest

from n3e.calibration import (FRAGMENT_UNITS, POW, Published, apply_fragment, fragments, parse_fragment, publish,
                            read_floored, table_of)
from n3e.message import KIND_CALIBRATION, SENDER_VIEW, Calibration, Header, fit_calibration
from n3e.receiver import SenderTable, sender_table, standardise

HEADER = Header(5, SENDER_VIEW, 0, KIND_CALIBRATION, 0)


def spec_gain(e):
    q = 128 - e
    a, b = q // 16, q % 16
    return min(POW[b] << (a - 5) if a >= 5 else (POW[b] + 2 ** (4 - a)) >> (5 - a), 65535)


def spec_table(m, e):
    """Section 7b written out for one unit."""
    gain = min(spec_gain(e), 524295 // m) if m else spec_gain(e)
    return gain, -((gain * m + 8) >> 4)


def every_byte_pair():
    m, e = np.meshgrid(np.arange(256), np.arange(256))
    return m.ravel(), e.ravel(), table_of(Published(m.ravel().astype(np.uint8), e.ravel().astype(np.uint8)))


def test_the_pow_table_is_the_rule():
    assert POW.tolist() == [round(2 ** 15 * 2 ** (b / 16)) for b in range(16)]
    assert POW.tolist()[:3] == [32768, 34219, 35734] and POW[-1] == 62757


def test_the_table_is_the_spec_for_every_byte_pair():
    m, e, (gain, offset) = every_byte_pair()
    expected = [spec_table(int(a), int(b)) for a, b in zip(m, e)]
    assert gain.tolist() == [g for g, _ in expected] and offset.tolist() == [o for _, o in expected]
    assert gain.dtype == np.uint16 and offset.dtype == np.int16 and offset.min() == -32768


def test_a_steady_unit_reads_0_at_its_usual_code():
    """A unit resting on code 3 at the least spread: its offset would be -196,605, which an int16 clamped to -32,768,
    so it read +511 at every code above 0 (decision 89). Bounded, its gain keeps z's 0 at its usual code."""
    table = SenderTable(1, 0, *table_of(Published(np.array([48], np.uint8), np.array([0], np.uint8))))
    codes = np.array([[0], [2], [3], [4], [15]], np.uint8)
    assert standardise(table, codes)[:, 0].tolist() == [-511, -511, 0, 511, 511]


def test_a_unit_whose_offset_fitted_is_read_as_before():
    """The bound changes only the units whose offset the int16 clamped; every other pair of bytes keeps its table."""
    m, e, (gain, offset) = every_byte_pair()
    old_gain = np.array([spec_gain(int(b)) for b in e])
    fitted = (old_gain * m + 8) >> 4 <= 32768
    assert np.array_equal(gain[fitted], old_gain[fitted])
    assert np.array_equal(offset[fitted], -((old_gain[fitted] * m[fitted] + 8) >> 4))
    assert 0 < (~fitted).sum() < len(m)


def test_the_gain_is_1024_over_the_spread():
    e = np.arange(0, 256, 16).astype(np.uint8)                       # spreads of 2^-8 ... 2^7 code steps
    gain, _ = table_of(Published(np.zeros_like(e), e))
    exact = np.minimum(1024 / 2.0 ** ((e.astype(int) - 128) / 16), 65535)
    assert np.allclose(gain, exact, rtol=1e-3, atol=0.5)


def test_published_bytes_follow_the_calibration():
    cal = Calibration(scale=3.0, mean=np.array([0.0, 1.0, 2.9, 9.0]), std=np.array([0.2, 0.2, 0.2, 0.2]))
    p = publish([cal])
    assert p.mean.tolist() == [0, 80, 232, 255]                        # 16 × 15 × mean / 3, clamped
    assert p.spread.tolist() == [round(128 + 16 * np.log2(15 * 0.2 / 3.0))] * 4 == [128] * 4


def test_a_reader_reads_a_unit_quieter_than_its_view_at_the_views_median_spread():
    """Decision 94: what a reader derives its table from floors each unit's spread at its view's median; the published
    bytes, which the view's own table and its alarms use, stay as they are."""
    published = Published(np.array([16, 32, 48, 64], np.uint8), np.array([40, 128, 130, 150], np.uint8))
    floored = read_floored(published)
    assert floored.spread.tolist() == [128, 128, 130, 150] and (floored.mean == published.mean).all()
    assert published.spread.tolist() == [40, 128, 130, 150]


def test_a_views_median_spread_is_the_lower_middle_and_a_lone_unit_is_its_own():
    assert read_floored(Published(np.zeros(2, np.uint8), np.array([10, 200], np.uint8))).spread.tolist() == [10, 200]
    assert read_floored(Published(np.zeros(1, np.uint8), np.array([3], np.uint8))).spread.tolist() == [3]


def test_ports_are_published_side_by_side_each_on_its_own_scale():
    a = Calibration(scale=1.0, mean=np.array([0.5]), std=np.array([0.1]))
    b = Calibration(scale=10.0, mean=np.array([5.0]), std=np.array([1.0]))
    p = publish([a, b])
    assert p.mean.tolist() == [120, 120] and p.spread[0] == p.spread[1]


def test_tables_from_published_calibration_standardise_within_rounding():
    rng = np.random.default_rng(0)
    values = np.abs(rng.normal(1.0, 0.5, size=(4000, 5)))
    cal = fit_calibration(values)
    codes = np.clip(np.rint(values / cal.scale * 15), 0, 15).astype(np.uint8)
    z = standardise(sender_table(3, 0, [cal]), codes) / 64
    exact = (codes * cal.scale / 15 - cal.mean) / cal.spread
    assert (np.abs(z - exact) < 0.04 + 0.03 * np.abs(exact)).all()


def test_an_update_fits_250_byte_packets_and_rebuilds_the_table():
    rng = np.random.default_rng(1)
    published = Published(rng.integers(0, 256, 252).astype(np.uint8), rng.integers(0, 256, 252).astype(np.uint8))
    parts = fragments(HEADER, version=7, published=published, first_sequence=65535)
    assert [len(f) for f in parts] == [249, 249, 45] and max(len(f) for f in parts) <= 250 and FRAGMENT_UNITS == 118
    headers = [parse_fragment(f)[0] for f in parts]
    assert [h.sequence for h in headers] == [65535, 0, 1] and {h.kind for h in headers} == {KIND_CALIBRATION}
    gain, offset = table_of(published)
    table = SenderTable(5, 0, np.zeros(252, np.uint16), np.zeros(252, np.int16))
    for f in reversed(parts):                                         # order does not matter
        table = apply_fragment(table, *parse_fragment(f)[1:])
    assert np.array_equal(table.gain, gain) and np.array_equal(table.offset, offset)
    _, version, first, mean, spread = parse_fragment(parts[1])
    assert (version, first, len(mean)) == (7, 118, 118) and np.array_equal(spread, published.spread[118:236])


def test_the_fragment_layout_is_little_endian():
    p = Published(np.array([1, 2], np.uint8), np.array([3, 4], np.uint8))
    data = fragments(HEADER, version=0x0102, published=p)[0]
    assert data[8:] == bytes([0x02, 0x01, 0, 0, 2, 1, 2, 3, 4])


@pytest.mark.parametrize("damage", ["short", "long", "zero count", "too many", "other kind"])
def test_damaged_fragments_are_rejected(damage):
    p = Published(np.arange(4, dtype=np.uint8), np.arange(4, dtype=np.uint8))
    good = bytearray(fragments(HEADER, version=1, published=p)[0])
    bad = {"short": good[:-1], "long": good + b"\0", "zero count": good[:12] + b"\0",
           "too many": good[:12] + bytes([119]) + bytes(238), "other kind": good[:5] + b"\x01" + good[6:]}[damage]
    with pytest.raises(ValueError):
        parse_fragment(bytes(bad))


def test_a_fragment_past_the_senders_units_is_refused():
    table = SenderTable(5, 0, np.zeros(10, np.uint16), np.zeros(10, np.int16))
    with pytest.raises(ValueError):
        apply_fragment(table, 1, 8, np.zeros(3, np.uint8), np.zeros(3, np.uint8))
