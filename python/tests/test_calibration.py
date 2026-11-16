"""arithmetic.md section 7b and protocol.md section 6: the published calibration, its table and its update."""
import numpy as np
import pytest

from n3.calibration import (FRAGMENT_UNITS, POW, Published, apply_fragment, fragments, parse_fragment, publish,
                            table_of)
from n3.message import KIND_CALIBRATION, NODE_IMAGERY, Calibration, Header, fit_calibration
from n3.receiver import SenderTable, sender_table, standardise

HEADER = Header(5, NODE_IMAGERY, 0, 0, KIND_CALIBRATION, 0)


def spec_table(m, e):
    """Section 7b written out for one unit."""
    q = 128 - e
    a, b = q // 16, q % 16
    g = POW[b] << (a - 5) if a >= 5 else (POW[b] + 2 ** (4 - a)) >> (5 - a)
    gain = min(g, 65535)
    return gain, max(-32768, min(32767, -((gain * m + 8) >> 4)))


def test_the_pow_table_is_the_rule():
    assert POW.tolist() == [round(2 ** 15 * 2 ** (b / 16)) for b in range(16)]
    assert POW.tolist()[:3] == [32768, 34219, 35734] and POW[-1] == 62757


def test_the_table_is_the_spec_for_every_byte_pair():
    m, e = np.meshgrid(np.arange(256), np.arange(256))
    gain, offset = table_of(Published(m.ravel().astype(np.uint8), e.ravel().astype(np.uint8)))
    expected = [spec_table(int(a), int(b)) for a, b in zip(m.ravel(), e.ravel())]
    assert gain.tolist() == [g for g, _ in expected] and offset.tolist() == [o for _, o in expected]
    assert gain.dtype == np.uint16 and offset.dtype == np.int16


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


# --- an affine shim travels as a calibration ------------------------------------------------------------------

def affine(a, b, cut):
    from n3.shim import Shim
    return Shim("affine", (a[:cut], b[:cut]), (a[cut:], b[cut:]))


def test_an_affine_shim_folded_into_the_calibration_standardises_like_the_shimmed_table():
    from n3.calibration import fold_shim
    from n3.shim import shim_table
    rng = np.random.default_rng(2)
    p = Published(rng.integers(40, 200, 252).astype(np.uint8), rng.integers(112, 160, 252).astype(np.uint8))
    shim = affine(rng.uniform(0.8, 1.25, 252), rng.uniform(-0.3, 0.3, 252), 216)
    codes = np.tile(np.arange(16, dtype=np.uint8)[:, None], (1, 252))
    table = SenderTable(1, 0, *table_of(p))
    shimmed = standardise(shim_table(table, shim), codes)
    folded = standardise(SenderTable(1, 0, *table_of(fold_shim(p, shim))), codes)
    inside = np.abs(shimmed) < 500                                   # away from the ±511 clamp
    assert (np.abs(folded - shimmed)[inside] <= 0.03 * np.abs(shimmed[inside]) + 4).all()


def test_the_identity_shim_changes_nothing():
    from n3.calibration import fold_shim
    rng = np.random.default_rng(3)
    p = Published(rng.integers(0, 256, 40).astype(np.uint8), rng.integers(0, 256, 40).astype(np.uint8))
    folded = fold_shim(p, affine(np.ones(40), np.zeros(40), 30))
    assert np.array_equal(folded.mean, p.mean) and np.array_equal(folded.spread, p.spread)


def test_a_fold_stays_within_the_bytes():
    from n3.calibration import fold_shim
    p = Published(np.array([8, 200, 100], np.uint8), np.array([128, 128, 250], np.uint8))
    folded = fold_shim(p, affine(np.array([1.0, 1.0, -2.0]), np.array([5.0, -5.0, 0.0]), 2))
    assert folded.mean.tolist()[:2] == [0, 255]                      # a mean pushed out of range is clamped
    assert folded.spread[2] == 255                                    # a reversed unit is not representable: muted
    from n3.shim import Shim
    with pytest.raises(ValueError):
        fold_shim(p, Shim("shared+wide", None, None))
