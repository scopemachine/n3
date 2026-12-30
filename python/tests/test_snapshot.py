"""arithmetic.md 16i, "A snapshot" (decisions 67 and 69): what a device learnt, written on a device call in one of two
scopes, carried by the firmware, and taken back whole on the unit it came from or on another of the same bundle."""
import hashlib
import struct
from pathlib import Path

import pytest

from n3e.cli import main
from n3e.runtime import DeviceLoop, N3Error, Reader
from n3e.snapshot import HEAD, Snapshot, carry, check, copy_of, readers
from tests.test_acting import DEVICE_V1, WHEEL, acting_device, run, wired_loop

DIGEST = 32
LABELS = Path(__file__).resolve().parents[2] / "spec" / "vectors" / "device_label_v1" / "device.n3b"  # one reader of examples, one of steps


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


def sections(loop):
    """Where each reader's readout and statistics lie in a snapshot (16i's table), by reader in the device's order:
    [(readout_at, statistics_at, statistics_end, acts, features)], and where the days begin (the end of the readers')."""
    at, out = HEAD, []
    for part in (p for p in loop.bundle.parts if p.kind == "reader"):
        reader = Reader(part.bundle)
        f, c = reader._reader.receiver.n_features, reader._reader.receiver.n_classes
        d, acts = f + 1, reader.acts
        readout = 4 + 16 * f + 16 if acts else 4 * (f * c + c + 2 * f) + 4
        statistics = 8 + 16 * d + 4 * (d * (d + 1) // 2) if acts else (
            4 + c * (4 + 8 * (d + d * (d + 1) // 2)) if reader.keeps_examples else 4)
        out.append((at, at + readout, at + readout + statistics, acts, f))
        at += readout + statistics
    return out, at


@pytest.fixture
def source():
    loop, clock, _ = wired_loop()
    return taught(loop, clock), clock


def fresh(ticks):
    """A unit of the same bundle that heard the same world for as long, untaught: its views, health and time alike."""
    loop, clock, _ = wired_loop()
    run(loop, clock, ticks)
    return loop, clock


def test_a_snapshot_is_laid_out_as_16i_says(source):
    loop, _ = source
    local, copy = loop.snapshot(), loop.snapshot("copy")
    assert loop.snapshot("local") == local
    parts, readers_end = sections(loop)
    for data, scope in ((local, 1), (copy, 0)):
        assert data[:4] == b"n3sn" and data[4] == 2 and data[5] == scope and data[6] == len(parts)
        assert data[7] == (sum(p.kind == "view" for p in loop.bundle.parts) if loop.bundle.commissioning_nights else 0)
        assert data[8:12] == hashlib.sha256(acting_device()).digest()[:4]
        assert struct.unpack_from("<I", data, 12)[0] == len(data) - DIGEST
        assert data[-DIGEST:] == hashlib.sha256(data[:-DIGEST]).digest()
    assert len(copy) == readers_end + DIGEST
    assert local[HEAD:readers_end] == copy[HEAD:readers_end]
    days = local[readers_end:-DIGEST]                     # 16k: commissioning, zeros, the place, the nights run
    assert days[0] == loop.bundle.commissioning_nights and days[1:4] == bytes(3)
    day, nights = struct.unpack_from("<II", days, 4)
    assert 0 < day < loop.bundle.day_ticks and nights < 2 ** 16


def test_the_statistics_are_each_reader_s_field_by_field(source):
    loop, _ = source
    data = loop.snapshot("copy")
    (_, examples, examples_end, _, _), (_, acting, acting_end, _, _) = sections(loop)[0][:2]
    counted, classes, d = struct.unpack_from("<BBH", data, examples)       # night-light, a reader of examples
    assert counted in (0, 1) and classes == 2
    assert examples + 4 + classes * (4 + 8 * d + 8 * d * (d + 1) // 2) == examples_end
    acting_d, zero, count = struct.unpack_from("<HHI", data, acting)      # the wheel, a reader that acts
    assert zero == 0 and count == 99         # the first tick's target came before anything was heard
    assert acting + 8 + 16 * acting_d + 4 * (acting_d * (acting_d + 1) // 2) == acting_end == len(data) - DIGEST


def test_a_copy_acts_as_its_source_does_once_both_take_the_snapshot_back(source):
    loop, clock = source
    data = loop.snapshot("copy")
    copy, copy_clock = fresh(clock[0])
    loop.load(data)
    copy.load(data)
    hand = loop.feedback("hand")
    correct = lambda loop, t: loop.target(hand, 120) if t % 25 == 0 else None   # noqa: E731
    ours, theirs = run(loop, clock, 150, correct), run(copy, copy_clock, 150, correct)
    ours, theirs = [t.acting["wheel"].value for t in ours], [t.acting["wheel"].value for t in theirs]
    caught_up = next(k for k, (a, b) in enumerate(zip(ours, theirs)) if a == b)   # its own actuator, under the slew
    assert caught_up <= -(-abs(ours[0]) // WHEEL.slew) and ours[caught_up:] == theirs[caught_up:]
    assert loop.snapshot("copy") == copy.snapshot("copy")


def test_a_copy_leaves_the_units_own_days_and_a_local_snapshot_sets_them(source):
    loop, clock = source
    young, _ = fresh(10)
    before = young.snapshot()
    young.load(loop.snapshot("copy"))
    days = lambda data: data[len(loop.snapshot("copy")) - DIGEST:-DIGEST]   # noqa: E731
    assert days(young.snapshot()) == days(before) and young.snapshot("copy") == loop.snapshot("copy")
    young.load(loop.snapshot())
    assert days(young.snapshot()) == days(loop.snapshot()) != days(before)


def test_what_a_unit_took_stays_across_its_restart_through_its_local_snapshot(source):
    loop, _ = source
    unit, _ = fresh(10)
    unit.load(loop.snapshot("copy"))
    local = unit.snapshot()
    again, _, _ = wired_loop()
    assert again.snapshot("copy") != unit.snapshot("copy")       # it opens with its bundle's readers, statistics empty
    again.load(local)
    assert again.snapshot() == local


@pytest.mark.parametrize("scope", ["copy", "local"])
def test_any_damaged_byte_is_refused_and_nothing_changes(source, scope):
    loop, _ = source
    data = loop.snapshot(scope)
    copy, _ = fresh(10)
    before = copy.snapshot()
    for at in sorted({0, 4, 5, 8, 12, HEAD, len(data) - DIGEST - 1, len(data) - 1, *range(0, len(data), 997)}):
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
    local = loop.snapshot()
    parts, days_at = sections(loop)
    (readout, stats, _, _, f), (act_readout, act_stats, act_end, _, act_f) = parts[0], parts[1]
    d = struct.unpack_from("<H", local, stats + 2)[0]
    copy, _ = fresh(10)
    before = copy.snapshot()
    changes = {
        "version": (4, b"\x01"),
        "scope": (5, b"\x02"),
        "readers": (6, b"\x05"),
        "health's views": (7, b"\x00"),
        "the fingerprint": (8, bytes(4)),
        "the stated length": (12, struct.pack("<I", len(local))),
        "a weight beyond W_MAX": (readout, struct.pack("<i", 2 ** 23)),
        "a rebase mean beyond the range of z": (stats - 4 - 8 * f, struct.pack("<i", 2 ** 31 - 1)),
        "rebasing started, neither 0 nor 1": (stats - 4, b"\x02"),
        "a zero after it": (stats - 3, b"\x01"),
        "a count of examples beyond N_MAX": (stats + 4, struct.pack("<I", 2 ** 31)),
        "a negative diagonal": (stats + 8 + 8 * d, struct.pack("<q", -1)),
        "the reader's classes": (stats + 1, b"\x03"),
        "the rows' d": (act_stats, struct.pack("<H", act_f + 2)),
        "a reference deviation beyond 16l": (act_stats - 4, struct.pack("<i", 2 ** 31 - 1)),
        "nights of commissioning that are not the device's": (days_at, bytes([loop.bundle.commissioning_nights + 1])),
        "a zero in the days": (days_at + 1, b"\x01"),
    }
    for what, (offset, value) in changes.items():
        damaged = bytearray(local)
        damaged[offset:offset + len(value)] = value
        with pytest.raises(N3Error):
            copy.load(resealed(damaged))
        assert copy.snapshot() == before, what


def test_a_snapshot_of_another_bundle_is_refused(source):
    loop, _ = source
    other = DeviceLoop(DEVICE_V1.read_bytes())
    for scope in ("copy", "local"):
        with pytest.raises(N3Error):
            other.load(loop.snapshot(scope))
        with pytest.raises(N3Error):
            loop.load(other.snapshot(scope))


def test_the_host_parses_a_snapshot_and_checks_it_against_its_bundle(source):
    loop, _ = source
    data, copy = loop.snapshot(), loop.snapshot("copy")
    snapshot = Snapshot.parse(data)
    assert snapshot.fingerprint == hashlib.sha256(acting_device()).digest()[:4]
    assert (snapshot.scope, Snapshot.parse(copy).scope) == ("local", "copy") and snapshot.readers == 2
    assert snapshot.body == data[HEAD:-DIGEST] and len(Snapshot.parse(copy).body) == len(copy) - HEAD - DIGEST
    assert check(acting_device(), data) == snapshot and check(acting_device(), copy).scope == "copy"
    with pytest.raises(ValueError, match="another bundle"):
        check(DEVICE_V1.read_bytes(), data)
    damaged = bytearray(data)
    damaged[HEAD] ^= 1
    with pytest.raises(ValueError, match="digest"):
        Snapshot.parse(bytes(damaged))
    damaged = bytearray(data)
    damaged[5] = 7
    with pytest.raises(ValueError, match="version"):
        Snapshot.parse(resealed(damaged))
    damaged = bytearray(data)
    stats = sections(loop)[0][0][1]
    damaged[stats + 4:stats + 8] = struct.pack("<I", 2 ** 31)
    with pytest.raises(ValueError, match="refuses"):
        check(acting_device(), resealed(damaged))


@pytest.mark.parametrize("scope", ["copy", "local"])
def test_the_n3_command_checks_a_snapshot_against_its_bundle(source, tmp_path, capsys, scope):
    loop, _ = source
    bundle, snapshot = tmp_path / "robot.n3b", tmp_path / "taught.n3s"
    bundle.write_bytes(acting_device())
    snapshot.write_bytes(loop.snapshot(scope))
    assert main(["snapshot", str(bundle), str(snapshot)]) == 0
    out = capsys.readouterr().out
    assert "takes it" in out and f"a {scope} snapshot" in out
    bundle.write_bytes(DEVICE_V1.read_bytes())
    assert main(["snapshot", str(bundle), str(snapshot)]) == 1
    assert "another bundle" in capsys.readouterr().out


def test_a_reader_of_steps_goes_on_from_the_lessons_it_had():
    """Its steps shrink as lessons add up (16e), so a restart that dropped the count would make the next press outweigh them all:
    once it has heard the light again, the same press teaches both alike, byte for byte."""
    bundle = LABELS.read_bytes()

    def pressed(loop, ticks, now):
        button = loop.feedback("button-1")
        for t in ticks:
            now["light"] = 400 + 37 * (t % 50)
            if t % 7 == 3:
                loop.press(button)
            loop.tick()
        return loop

    def wired():
        loop, now = DeviceLoop(bundle), {"light": 0}
        for name in loop.bundle.inputs:
            loop.input(name, lambda: now["light"])
        return loop, now
    first, now = wired()
    pressed(first, range(150), now)
    data = first.snapshot("local")
    *_, night_light = readers(bundle, first.snapshot("copy"))
    assert night_light.lessons > 5
    again, its_now = wired()
    again.load(data)
    assert again.snapshot("copy") == first.snapshot("copy")
    for loop, light in ((first, now), (again, its_now)):
        light["light"] = 900
        for _ in range(200):                # what a snapshot leaves out, the messages kept and the views' memory, comes level
            loop.tick()
        loop.press(loop.feedback("button-1"))
        loop.tick()
    assert readers(bundle, first.snapshot("copy"))[-1].lessons > night_light.lessons
    copy = first.snapshot("copy")
    assert again.snapshot("copy") == copy
    assert copy_of(bundle, readers(bundle, copy)) == copy and carry(copy, bundle, bundle) == copy
