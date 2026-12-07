"""arithmetic.md 16i, "A snapshot" (decision 67): what a device learnt, written on a device call, carried by the
firmware, and taken back whole on the unit it came from or on another of the same bundle."""
import hashlib
import struct

import pytest

from n3.cli import main
from n3.runtime import DeviceLoop, N3Error
from n3.snapshot import HEAD, Snapshot, check
from tests.test_acting import DEVICE_V1, WHEEL, acting_device, run, wired_loop

DIGEST = 32


def taught(loop, clock):
    """A demonstration ended by `taught`, then presses on the output that decides: both kinds of reader learnt."""
    hand, button = loop.feedback("hand"), loop.feedback("button-1")
    run(loop, clock, 100, lambda loop, t: loop.target(hand, (t % 40) * 10))
    loop.taught("wheel")
    run(loop, clock, 30, lambda loop, t: loop.press(button) if t % 9 == 0 else None)
    run(loop, clock, 60)                    # every press folded before the snapshot
    return loop


def resealed(data):
    data = bytes(data[:-DIGEST])
    return data + hashlib.sha256(data).digest()


def statistics_at(data):
    return HEAD + struct.unpack_from("<I", data, 16)[0]


@pytest.fixture
def source():
    loop, clock, _ = wired_loop()
    return taught(loop, clock), clock


def fresh(ticks):
    """A unit of the same bundle that heard the same world for as long, untaught: its nodes, health and time alike."""
    loop, clock, _ = wired_loop()
    run(loop, clock, ticks)
    return loop, clock


def test_a_snapshot_is_laid_out_as_16i_says(source):
    loop, _ = source
    data, saved = loop.snapshot(), loop.save()
    size_saved, size_statistics = struct.unpack_from("<II", data, 16)
    assert data[:4] == b"n3sn" and data[4] == 1 and data[5:8] == bytes(3)
    assert data[8:12] == hashlib.sha256(acting_device()).digest()[:4]
    assert size_saved == len(saved) and data[HEAD:HEAD + size_saved] == saved
    assert len(data) == HEAD + size_saved + size_statistics + DIGEST
    assert data[-DIGEST:] == hashlib.sha256(data[:-DIGEST]).digest()


def test_the_statistics_are_each_reader_s_field_by_field(source):
    loop, _ = source
    data = loop.snapshot()
    at = statistics_at(data)
    counted, classes, d = struct.unpack_from("<BBH", data, at)       # night-light, a natural reader
    assert counted in (0, 1) and classes == 2
    natural = 4 + classes * (4 + 8 * d + 8 * d * (d + 1) // 2)
    acting_d, zero, count = struct.unpack_from("<HHI", data, at + natural)   # the wheel, a reader that acts
    assert zero == 0 and count == 99         # the first tick's target came before anything was heard
    assert at + natural + 8 + 8 * (2 * acting_d + acting_d * (acting_d + 1) // 2) == len(data) - DIGEST


def test_a_copy_acts_as_its_source_does_once_both_take_the_snapshot_back(source):
    loop, clock = source
    data = loop.snapshot()
    copy, copy_clock = fresh(clock[0])
    loop.load(data)
    copy.load(data)
    hand = loop.feedback("hand")
    correct = lambda loop, t: loop.target(hand, 120) if t % 25 == 0 else None   # noqa: E731
    ours, theirs = run(loop, clock, 150, correct), run(copy, copy_clock, 150, correct)
    ours, theirs = [t.acting["wheel"].value for t in ours], [t.acting["wheel"].value for t in theirs]
    caught_up = next(k for k, (a, b) in enumerate(zip(ours, theirs)) if a == b)   # its own actuator, under the slew
    assert caught_up <= -(-abs(ours[0]) // WHEEL.slew) and ours[caught_up:] == theirs[caught_up:]
    assert loop.snapshot() == copy.snapshot()


def test_what_a_copy_took_stays_kept_across_its_restart(source):
    loop, _ = source
    copy, _ = fresh(10)
    copy.load(loop.snapshot())
    again, _, _ = wired_loop(kept=copy.kept())
    assert set(again.resumed) == {6, 7}
    again.restore(copy.save())
    assert again.snapshot() == copy.snapshot()


def test_any_damaged_byte_is_refused_and_nothing_changes(source):
    loop, _ = source
    data = loop.snapshot()
    copy, _ = fresh(10)
    before = copy.snapshot()
    for at in sorted({0, 4, 8, 16, 20, HEAD, statistics_at(data), len(data) - 1, *range(0, len(data), 997)}):
        damaged = bytearray(data)
        damaged[at] ^= 0x10
        with pytest.raises(N3Error):
            copy.load(bytes(damaged))
    for cut in (data[:-1], data + b"\0", data[:HEAD], b""):
        with pytest.raises(N3Error):
            copy.load(cut)
    assert copy.snapshot() == before


def test_behind_a_good_digest_every_field_is_still_checked(source):
    loop, _ = source
    data = loop.snapshot()
    copy, _ = fresh(10)
    before = copy.snapshot()
    at = statistics_at(data)
    d = struct.unpack_from("<H", data, at + 2)[0]
    changes = {
        "version": (4, b"\x02"),
        "a zero": (6, b"\x01"),
        "the fingerprint": (8, bytes(4)),
        "S": (16, struct.pack("<I", struct.unpack_from("<I", data, 16)[0] + 4)),
        "a natural count beyond N_MAX": (at + 4, struct.pack("<I", 2 ** 31)),
        "a negative diagonal": (at + 8 + 8 * d, struct.pack("<q", -1)),
        "the reader's classes": (at + 1, b"\x03"),
        "a reference deviation": (HEAD + struct.unpack_from("<I", data, 16)[0] - 4, struct.pack("<i", 2 ** 31 - 1)),
    }
    for what, (offset, value) in changes.items():
        damaged = bytearray(data)
        damaged[offset:offset + len(value)] = value
        with pytest.raises(N3Error):
            copy.load(resealed(damaged)), what
    assert copy.snapshot() == before


def test_a_snapshot_of_another_bundle_is_refused(source):
    loop, _ = source
    other = DeviceLoop(DEVICE_V1.read_bytes())
    with pytest.raises(N3Error):
        other.load(loop.snapshot())
    with pytest.raises(N3Error):
        loop.load(other.snapshot())


def test_the_host_parses_a_snapshot_and_checks_it_against_its_bundle(source):
    loop, _ = source
    data = loop.snapshot()
    snapshot = Snapshot.parse(data)
    assert snapshot.fingerprint == hashlib.sha256(acting_device()).digest()[:4] and snapshot.saved == loop.save()
    assert check(acting_device(), data) == snapshot
    with pytest.raises(ValueError, match="another bundle"):
        check(DEVICE_V1.read_bytes(), data)
    damaged = bytearray(data)
    damaged[HEAD] ^= 1
    with pytest.raises(ValueError, match="digest"):
        Snapshot.parse(bytes(damaged))
    damaged = bytearray(data)
    damaged[statistics_at(data) + 4:statistics_at(data) + 8] = struct.pack("<I", 2 ** 31)
    with pytest.raises(ValueError, match="refuses"):
        check(acting_device(), resealed(damaged))


def test_the_n3_command_checks_a_snapshot_against_its_bundle(source, tmp_path, capsys):
    loop, _ = source
    bundle, snapshot = tmp_path / "robot.n3b", tmp_path / "taught.n3s"
    bundle.write_bytes(acting_device())
    snapshot.write_bytes(loop.snapshot())
    assert main(["snapshot", str(bundle), str(snapshot)]) == 0
    assert "takes it" in capsys.readouterr().out
    bundle.write_bytes(DEVICE_V1.read_bytes())
    assert main(["snapshot", str(bundle), str(snapshot)]) == 1
    assert "another bundle" in capsys.readouterr().out
