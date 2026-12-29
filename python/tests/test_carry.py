"""arithmetic.md 16i, "A copy carried into a bundle that adds views" (decision 95): what a device of one bundle learnt,
carried on the host into a bundle with the same outputs and views and some views more, a sensor fitted after it learnt."""
import shutil
from dataclasses import dataclass

import numpy as np
import pytest

from n3e.bundle import read_bundle, read_device_bundle
from n3e.cli import main
from n3e.project import build_project
from n3e.runtime import DeviceLoop
from n3e.snapshot import Acting, Deciding, carry, copy_of, readers
from tests.test_project import PROJECTS, recording

RECORDINGS = {"light-left": recording(1), "light-right": recording(2), "light-middle": recording(3)}
TAUGHT_ON = 200                     # the ticks the hand drove, whose world the reference took
MIDDLE_INPUT = """[[inputs]]
name = "light-middle"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300

[[outputs]]"""
MIDDLE_VIEW = """[[views]]
name = "middle-quick"
intake = "n3/intakes/leaky_bank"
input = "light-middle"
intake_args = { time_constants_s = [0.2, 0.8, 1.6, 3.2], jitter_s = [1.6] }

[[views]]
name = "right-quick\""""
NIGHT_LIGHT = """[[outputs]]
name = "night-light"
classes = ["off", "on"]
rebase_s = 0

"""
BUTTON = """[[feedback]]
output = "night-light"
from = "button-1"

"""


def with_middle(text):
    """The acting board (act.toml) with a third light between the two, read by a quicker view written between theirs: the
    ids after it shift, and both readers hear it (steer hears the quicker views, night-light every view)."""
    text = text.replace("[[outputs]]", MIDDLE_INPUT, 1)
    text = text.replace('inputs = ["light-left", "light-right"]', 'inputs = ["light-left", "light-middle", "light-right"]')
    return text.replace('[[views]]\nname = "right-quick"', MIDDLE_VIEW)


@dataclass(frozen=True)
class Board:
    old: bytes                      # the acting board (act.toml)
    new: bytes                      # the same, with the middle light
    copy: bytes                     # what a device of `old` learnt
    local: bytes                    # the same device's local snapshot


def built(folder, name, text, recordings=RECORDINGS):
    (folder / name).write_text(text)
    (device,) = build_project(folder / name, recordings=recordings, day_ticks=600)
    return device.device_bundle()


def wired(bundle, clock):
    loop = DeviceLoop(bundle)
    for name in loop.bundle.inputs:
        loop.input(name, lambda name=name: int(RECORDINGS[name][clock[0] % len(RECORDINGS[name])]))
    for name in loop.bundle.outputs:
        loop.output(name, lambda value: None)
    return loop


def taught(bundle):
    """A hand drives steer for 200 ticks, then button-1 presses night-light: both readers learnt."""
    clock = [0]
    loop = wired(bundle, clock)
    hand, button = loop.feedback("hand"), loop.feedback("button-1")
    for t in range(400):
        if t < TAUGHT_ON:
            loop.target(hand, 4 * (t % 50) - 100)
        elif t == TAUGHT_ON:
            loop.taught("steer")
        elif t % 9 == 0:
            loop.press(button)
        loop.tick()
        clock[0] += 1
    return loop


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    folder = tmp_path_factory.mktemp("act")
    shutil.copytree(PROJECTS, folder, dirs_exist_ok=True)
    return folder


@pytest.fixture(scope="module")
def board(files):
    act = (files / "act.toml").read_text()
    old = built(files, "old.toml", act)
    loop = taught(old)
    return Board(old, built(files, "new.toml", with_middle(act)), loop.snapshot("copy"), loop.snapshot("local"))


def lived(bundle, copy, ticks=700):
    """Each tick's decisions and acting reports on a fresh unit of `bundle` given `copy`, hearing the teaching's world
    over and over: past a night (600 ticks), with no lesson."""
    clock = [0]
    loop = wired(bundle, clock)
    loop.load(copy)
    out = []
    for _ in range(ticks):
        tick = loop.tick()
        clock[0] = (clock[0] + 1) % TAUGHT_ON
        acting = tick.acting["steer"]
        out.append((tick.decisions, acting.value, acting.gate_open, tick.night is not None))
    return out


def groups(bundle, output):
    """The input each group of `output`'s reader reads, by group, and its units."""
    device = read_device_bundle(bundle)
    inputs = {p.sender_id: device.inputs[p.index] for p in device.parts if p.kind == "view"}
    reader = read_bundle(next(p.bundle for p in device.parts
                              if p.kind == "reader" and device.outputs[p.index] == output))
    return [(inputs[s.sender_id], s) for s in sorted(reader.receiver.senders, key=lambda s: s.group)]


def places(board, output):
    """(each old feature's index in the new reader, the new features' indices): the new reader's groups but the middle
    light's are the old reader's, in order."""
    old_units = [len(s.gain) for _, s in groups(board.old, output)]
    kept, added, at = [], [], 0
    for name, table in groups(board.new, output):
        span = list(range(at, at + len(table.gain)))
        (added if name == "light-middle" else kept).append(span)
        at += len(table.gain)
    assert [len(k) for k in kept] == old_units
    return np.array([j for span in kept for j in span]), np.array([j for span in added for j in span])


def outputs(bundle):
    """The outputs of the device's readers, in the device's order (16i)."""
    device = read_device_bundle(bundle)
    return [device.outputs[p.index] for p in device.parts if p.kind == "reader"]


# --- reading and writing the readers of a copy ---------------------------------------------------------------------

def test_a_copy_read_and_written_again_is_the_same_bytes(board):
    states = readers(board.old, board.copy)
    assert [type(s) for s in states] == [Acting if o == "steer" else Deciding for o in outputs(board.old)]
    assert copy_of(board.old, states) == board.copy


# --- carried -------------------------------------------------------------------------------------------------------

def test_the_carried_device_acts_and_decides_as_the_old_one_until_it_learns(board):
    """Both readers, past a night's refit; the gate stayed shut, as nothing moved from what the teaching saw."""
    old, new = lived(board.old, board.copy), lived(board.new, carry(board.copy, board.old, board.new))
    assert any(night for *_, night in old)
    assert not any(gate for _, _, gate, _ in old)
    assert new == old


def test_every_old_value_moves_to_its_features_place(board):
    before = dict(zip(outputs(board.old), readers(board.old, board.copy)))
    after = dict(zip(outputs(board.new), readers(board.new, carry(board.copy, board.old, board.new))))
    assert set(before) == set(after)
    for output, old in before.items():
        new, (kept, _) = after[output], places(board, output)
        u = np.concatenate(([0], kept + 1))                 # the bias's index first, as 16f and 16l count
        if isinstance(old, Acting):
            assert (new.phase, new.reference_set, new.looking, new.rows) == (old.phase, old.reference_set,
                                                                              old.looking, old.rows)
            assert (new.b, new.b_refit) == (old.b, old.b_refit)
            for field in ("w", "w_refit", "mean", "spread"):
                assert np.array_equal(getattr(new, field)[kept], getattr(old, field)), field
            assert np.array_equal(new.sums[u], old.sums) and np.array_equal(new.cross[u], old.cross)
            assert np.array_equal(new.gram[np.ix_(u, u)], old.gram)
        else:
            assert np.array_equal(new.b, old.b) and new.rebased == old.rebased
            assert np.array_equal(new.w[kept], old.w)
            assert np.array_equal(new.rebase_mean[kept], old.rebase_mean)
            assert np.array_equal(new.rebase_deviation[kept], old.rebase_deviation)
            assert (new.counted, new.classes) == (old.counted, old.classes)
            assert np.array_equal(new.n, old.n) and np.array_equal(new.sums[:, u], old.sums)
            assert np.array_equal(new.gram[:, u][:, :, u], old.gram)


def calibration_spread(board, output, added):
    """16 × 2^((e − 128) / 16) × gain, rounded, for each of the middle light's units as `output`'s reader reads it."""
    device = read_device_bundle(board.new)
    view = next(p for p in device.parts if p.kind == "view" and device.inputs[p.index] == "light-middle")
    (table,) = [s for name, s in groups(board.new, output) if name == "light-middle"]
    e = read_bundle(view.bundle).calibration.spread.astype(float)
    spread = np.floor(16 * 2 ** ((e - 128) / 16) * table.gain.astype(float) + 0.5).astype(np.int64)
    assert len(spread) == len(added)
    return spread


def test_a_new_feature_starts_at_nothing_and_at_the_spread_its_calibration_reads(board):
    after = dict(zip(outputs(board.new), readers(board.new, carry(board.copy, board.old, board.new))))
    for output, new in after.items():
        _, added = places(board, output)
        assert len(added)
        u = added + 1
        if isinstance(new, Acting):
            assert not new.w[added].any() and not new.w_refit[added].any() and not new.mean[added].any()
            assert np.array_equal(new.spread[added], calibration_spread(board, output, added))
            assert not new.sums[u].any() and not new.cross[u].any()
            assert not new.gram[u].any() and not new.gram[:, u].any()
        else:
            assert not new.w[added].any()
            assert not new.sums[:, u].any() and not new.gram[:, u].any() and not new.gram[:, :, u].any()
            assert new.rebased              # a rebasing started: the usual level 0, the calibration's spread
            assert not new.rebase_mean[added].any()
            assert np.array_equal(new.rebase_deviation[added], calibration_spread(board, output, added))


# --- refused -------------------------------------------------------------------------------------------------------

def changed(files, name, change, recordings=RECORDINGS):
    return built(files, name, change(with_middle((files / "act.toml").read_text())), recordings)


def recalibrated(files):
    return changed(files, "recalibrated.toml", lambda text: text, {**RECORDINGS, "light-left": recording(4)})


def missing(files):
    slow = '[[views]]\nname = "right-slow"'
    return changed(files, "missing.toml", lambda text: text[:text.index(slow)])


def stepped(files):
    return changed(files, "stepped.toml", lambda text: text.replace("step = 0.5", "step = 0.25", 1))


def without_night_light(files):
    def change(text):
        text = text.replace(NIGHT_LIGHT, "").replace(BUTTON, "")
        return text.replace('outputs = ["steer", "night-light"]', 'outputs = ["steer"]')
    return changed(files, "without.toml", change)


@pytest.mark.parametrize("new, refused", [
    (recalibrated, "another table"),
    (missing, "no view"),
    (stepped, "changed"),
    (without_night_light, "outputs"),
])
def test_a_new_bundle_that_does_not_keep_what_the_copy_read_is_refused(files, board, new, refused):
    with pytest.raises(ValueError, match=refused):
        carry(board.copy, board.old, new(files))


def test_a_local_snapshot_another_bundles_copy_and_a_damaged_one_are_refused(board):
    with pytest.raises(ValueError, match="local"):
        carry(board.local, board.old, board.new)
    with pytest.raises(ValueError, match="another bundle"):
        carry(board.copy, board.new, board.new)
    damaged = bytearray(board.copy)
    damaged[40] ^= 1
    with pytest.raises(ValueError, match="digest"):
        carry(bytes(damaged), board.old, board.new)


# --- the command -----------------------------------------------------------------------------------------------------

def test_n3_carry_writes_the_carried_copy_and_writes_nothing_when_refused(tmp_path, board, capsys):
    old, new, copy = tmp_path / "old.n3b", tmp_path / "new.n3b", tmp_path / "copy.n3s"
    old.write_bytes(board.old)
    new.write_bytes(board.new)
    copy.write_bytes(board.copy)
    out = tmp_path / "carried.n3s"
    assert main(["carry", str(old), str(new), str(copy), "--out", str(out)]) == 0
    assert out.read_bytes() == carry(board.copy, board.old, board.new)
    assert "carried" in capsys.readouterr().out
    refused = tmp_path / "refused.n3s"
    assert main(["carry", str(new), str(new), str(copy), "--out", str(refused)]) == 1
    assert "another bundle" in capsys.readouterr().out and not refused.exists()
