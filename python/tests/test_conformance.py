"""Golden vectors: written once from the reference, then every implementation must reproduce them."""
import json
import re
from pathlib import Path

import numpy as np
import pytest

from n3e.bundle import read_bundle, write_bundle
from n3e.calibration import publish
from n3e.conformance import (CALL_REFERENCE, CALL_TAUGHT, KINDS, NO_SENDER, NOT_ACTED, OP_MUTE, OP_RECALIBRATE,
                            OP_UNMUTE, RESTART_COPY, RESTART_OWN, check_vectors, liveness_events, run_device,
                            run_liveness, run_view, run_reader, run_slice, slots, write_vectors)
from n3e.intakes.conv import export_view
from n3e.receiver import Receiver, fit_readout, pool, quantise_readout, sender_table
from n3e.view import view_codes
from n3e.parts import reader_to_bundle as reader_bundle
from n3e.parts import view_to_bundle as to_bundle
from tests.helpers import PEERS, image_view, heard_for
from tests.test_resolver import CAMERAS, announcement, reader_parts
from tests.test_conv import random_trunk, smooth_images

COMMITTED = Path(__file__).resolve().parents[2] / "spec" / "vectors"
BOARD = COMMITTED.parents[1] / "runtime" / "apps" / "esp-idf"


def small_case(n=12):
    experience = smooth_images(300)
    view = export_view(random_trunk(), experience)
    tables = (sender_table(1, 0, view.calibrations), sender_table(2, 0, view.calibrations))
    codes = view_codes(view, experience)
    y = np.arange(len(experience)) % 3
    blank = Receiver(tables, np.zeros((252, 3), np.int8), np.zeros(3, np.int32))
    receiver = Receiver(tables, *quantise_readout(*fit_readout(pool(blank, {1: codes, 2: codes}), y, 3)))
    inputs = np.stack([smooth_images(n, seed=5), smooth_images(n, seed=6)], 1)
    present = np.ones((n, 2), bool)
    present[1], present[2], present[3] = (True, False), (False, True), (False, False)
    return ({"view.n3b": write_bundle(front=view.front, ports=view.ports, calibration=publish(view.calibrations)),
             "receiver.n3b": write_bundle(receiver=receiver)}, {"inputs": inputs, "present": present}, {"senders": [1, 2], "version": 3})


def test_run_slice_gives_every_stage_in_its_wire_type():
    out = run_slice(*small_case())
    assert set(out) == set(KINDS["slice"][2])
    assert out["columnar"].shape == (12, 2, 216) and out["wide"].shape == (12, 2, 36) and out["messages"].shape == (12, 2, 138)
    assert out["features"].shape == (12, 252) and out["logits"].shape == (12, 3) and out["decisions"].shape == (12,)
    assert not out["features"][3].any()                                  # nobody present: the usual level
    assert (out["messages"][:, 1, 0] == 2).all()                         # sender id leads each message
    assert out["calibration"].shape == (2, 3, 250) and out["calibration"][:, :, 0].tolist() == [[249, 249, 45]] * 2


def test_the_tables_rebuilt_from_the_update_are_the_receivers():
    bundles, given, settings = small_case()
    out = run_slice(bundles, given, settings)
    receiver = read_bundle(bundles["receiver.n3b"]).receiver
    for k, sender in enumerate(receiver.senders):
        assert np.array_equal(out["gain"][k], sender.gain) and np.array_equal(out["offset"][k], sender.offset)


def test_written_vectors_check_clean_and_any_changed_byte_is_caught(tmp_path):
    bundles, given, settings = small_case()
    write_vectors(tmp_path, "slice", given, settings, bundles, provenance={"source": "test"})
    assert check_vectors(tmp_path) == []
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["kind"] == "slice" and manifest["files"]["wide"]["dtype"] == "<i4" and manifest["files"]["inputs"]["shape"][0] == 12
    logits = bytearray((tmp_path / "logits.bin").read_bytes())
    logits[0] ^= 1
    (tmp_path / "logits.bin").write_bytes(bytes(logits))
    assert check_vectors(tmp_path) == ["logits"]


def view_case(n=40):
    scenes = np.repeat(smooth_images(n // 4, seed=30), 4, 0)
    ops = np.zeros(n, np.uint8)
    ops[10], ops[15], ops[25] = OP_MUTE, OP_UNMUTE, OP_RECALIBRATE
    heard = np.stack([slots(messages) for messages in heard_for(scenes)])
    heard[5:8, 0, 0] = 0                                                 # a peer drops out for three ticks
    return {"view.n3b": to_bundle(image_view()[0])}, {"inputs": scenes, "ops": ops, "heard": heard}, {"mute": PEERS[0], "device": 50}


def test_the_view_set_records_every_tick(tmp_path):
    bundles, given, settings = view_case()
    out = run_view(bundles, given, settings)
    assert out["out"].shape == (40, 140) and out["report"].shape == (40, 32)
    assert set(out["out"][:, 0]) <= {0, 27, 138} and out["out"][0, 0] == 138       # ports messages, the device's heartbeats
    flags = out["report"][:, 16 + 11]                                    # the card follows 16 bytes of scores
    assert flags[25] & 32                                                # recalibrating
    write_vectors(tmp_path, "view", given, settings, bundles)
    assert check_vectors(tmp_path) == []


def reader_case(n=40):
    scenes = np.repeat(smooth_images(n // 4, seed=31), 4, 0)
    messages = [m + [announcement(20) if 5 <= k < 8 else b""] for k, m in enumerate(heard_for(scenes, peers=CAMERAS))]
    heard = np.stack([slots(m) for m in messages])
    heard[20:23, 1, 0] = 0                                               # camera 2 drops out for three ticks
    ops = np.zeros(n, np.uint8)
    ops[25], ops[30] = OP_MUTE, OP_UNMUTE
    return {"resolver.n3b": reader_bundle(reader_parts(heartbeat_ticks=5))}, {"ops": ops, "heard": heard}, {"mute": 2, "device": 60}


def test_the_resolver_set_records_every_tick(tmp_path):
    bundles, given, settings = reader_case()
    out = run_reader(bundles, given, settings)
    assert out["out"].shape == (40, 140) and out["report"].shape == (40, 20)
    assert set(out["out"][:, 0]) <= {0, 24, 27} and out["out"][0, 0] == 24       # decisions, the device's heartbeats
    role, used = out["report"][:, 1], out["report"][:, 2]
    assert role[0] == 1 and (role[5:18] == 0).all() and role[18] == 1          # stands by while reader 20 is heard
    assert used[25] == 3 and used[31] == 4                                      # camera 2 muted, then back
    write_vectors(tmp_path, "resolver", given, settings, bundles)
    assert check_vectors(tmp_path) == []


def test_the_liveness_set_records_suspicions_and_link_alarms(tmp_path):
    beats = [(t * 2000 + 10 * i, i, 20) for t in range(15) for i in range(3)]
    events = liveness_events(beats + [(28000 + 2000 * k, 2, 0) for k in range(1, 12)] + [(52000, NO_SENDER, 0)])
    state = run_liveness({}, {"events": events}, {"links": [0, 0, 1]})["state"]
    assert state[:45].tolist() == [[0, 0]] * 45 and state[-1].tolist() == [0b011, 0b011]
    write_vectors(tmp_path, "liveness", {"events": events}, {"links": [0, 0, 1]})
    assert check_vectors(tmp_path) == []


def acting_device_case(n=60):
    """test_acting's device (night-light decides, wheel acts; button-1 presses, hand targets, line sides): taught at
    20, a side at 25, saves before 26 and 30, a restart on the last local snapshot before 28, a copy on another unit
    before 32 with its reference."""
    from tests.test_acting import acting_device
    rng = np.random.default_rng(5)
    presses, values = np.zeros((n, 3), np.uint8), np.zeros((n, 3), np.int32)
    presses[1:20, 1], values[1:20, 1] = 1, rng.integers(-400, 400, 19)
    presses[25, 2], values[25, 2] = 1, -1
    presses[::7, 0] = 1
    calls, saves, restarts = np.zeros((n, 2), np.uint8), np.zeros(n, np.uint8), np.zeros(n, np.uint8)
    calls[20, 1], calls[32, 1] = CALL_TAUGHT, CALL_REFERENCE
    saves[[26, 30]], restarts[28], restarts[32] = 1, RESTART_OWN, RESTART_COPY
    readings = np.stack([1000 + 600 * np.sin(np.arange(n) / 5), 800 + 300 * np.cos(np.arange(n) / 3)], 1)
    return ({"device.n3b": acting_device()},
            {"readings": readings.astype(np.int32), "presses": presses, "values": values, "calls": calls,
             "saves": saves, "restarts": restarts})


def test_the_acting_device_set_replays_teaching_a_restart_and_a_copy(tmp_path):
    bundles, given = acting_device_case()
    write_vectors(tmp_path, "device", given, {}, bundles)
    assert check_vectors(tmp_path) == []
    out = run_device(bundles, given, {})
    assert set(KINDS["device"][2]) <= set(out)
    value, phase = out["acting"][:, 1, :4].copy().view("<i4")[:, 0], out["acting"][:, 1, 4]
    assert (phase[:20] == 0).all() and (phase[20:] == 1).all()          # taught, across the restart and the copy
    assert (out["acted"][:, 1] == value).all() and not out["acting"][:, 0].any()   # wheel acts every tick
    assert set(out["acted"][:, 0].tolist()) <= {NOT_ACTED, 0, 1}       # night-light acts on a change alone
    taken = out["taken"]                                                # presses, learnt, resets, forgets, targets ...
    assert (taken[1:20, 4] == 0b010).all() and taken[25, 5] == 0b100 and taken[20, 6] == 0b10 and taken[32, 7] == 0b10
    assert (taken[::7, 0] & 1).all()
    assert out["local"].shape[0] == out["copy"].shape[0] == 2
    assert out["local"][0, :4].tobytes() == out["copy"][0, :4].tobytes() == b"n3sn"
    assert out["local"][0, 5] == 1 and out["copy"][0, 5] == 0 and out["local"].shape[1] > out["copy"].shape[1]
    damaged = bytearray((tmp_path / "acting.bin").read_bytes())
    damaged[-8] ^= 1
    (tmp_path / "acting.bin").write_bytes(bytes(damaged))
    assert check_vectors(tmp_path) == ["acting"]


SETS = sorted(path.parent.name for path in COMMITTED.glob("*/manifest.json"))


def test_the_standard_sets_are_all_there():
    assert {"slice_v1", "view_v1", "view_state_v1", "resolver_v1", "liveness_v1", "conv_v1", "leaky_bank_v1", "reader_v1",
            "reader_examples_v1", "health_v1"} <= set(SETS)


@pytest.mark.parametrize("name", SETS)
def test_every_committed_set_still_holds(name):
    """A set of n³'s (its manifest names a kind) or a front's own (it names what they run: front.md, 5), each run by
    the harness every set goes through: a new set is checked without a change here."""
    assert check_vectors(COMMITTED / name) == []


def test_every_vector_path_fits_the_boards_file_system():
    """The conformance firmware reads the vectors from SPIFFS, whose names (with their folder) hold at most the
    configured length less the terminator; a longer name is unreadable on the board, not refused by the build."""
    defaults = (COMMITTED.parents[1] / "runtime" / "apps" / "esp-idf" / "sdkconfig.defaults").read_text()
    setting = next((line.split("=")[1] for line in defaults.splitlines()
                    if line.startswith("CONFIG_SPIFFS_OBJ_NAME_LEN=")), "32")      # ESP-IDF's default
    longest = max((f"/{p.relative_to(COMMITTED)}" for p in COMMITTED.rglob("*") if p.is_file()), key=len)
    assert len(longest) < int(setting), f"{longest} is {len(longest)} characters; SPIFFS holds {int(setting) - 1}"


def board_sets():
    """The sets the conformance firmware flashes: N3_BOARD_SETS in its main/CMakeLists.txt."""
    return re.search(r"set\(N3_BOARD_SETS([^)]*)\)", (BOARD / "main" / "CMakeLists.txt").read_text()).group(1).split()


def test_the_board_flashes_every_set_its_tests_read():
    """A set a board test names is on the board's list, and every set on the list is committed."""
    tests = re.findall(r'\{"(test_\w+)"', (BOARD / "main" / "conformance.c").read_text())
    read = {name for test in tests
            for name in re.findall(r'"(\w+_v\d+)"', (BOARD.parents[1] / "tests" / f"{test}.c").read_text())}
    assert tests and read <= set(board_sets()) <= set(SETS), sorted(read - set(board_sets()))


def test_the_boards_sets_fit_its_partition():
    """The conformance firmware flashes its sets into the `vectors` partition (SPIFFS) and only reads them there. One page in
    16 is a table, each carries a header, and a file has pages of index: ESP-IDF's builder, which refuses what does not
    fit, takes these sets up to nine tenths of the partition. 85% leaves it room."""
    row = next(line.split(",") for line in (BOARD / "partitions.csv").read_text().splitlines()
               if line.startswith("vectors"))
    size = int(row[4], 16)
    held = sum(-(-p.stat().st_size // 256) * 256 for name in board_sets() for p in (COMMITTED / name).rglob("*")
               if p.is_file())
    takes = size * 85 // 100
    assert held <= takes, f"the sets hold {held:,} B; the partition {size:,} B takes {takes:,}"


def test_a_set_may_leave_outputs_out_and_a_missing_optional_array_means_none(tmp_path):
    bundles, given = acting_device_case()
    presses = given["presses"].copy()
    presses[:, 1:] = 0                                      # the targets and sides need their values
    bare = {"readings": given["readings"], "presses": presses}
    write_vectors(tmp_path / "bare", "device", bare, {}, bundles)
    assert check_vectors(tmp_path / "bare") == []
    manifest = json.loads((tmp_path / "bare" / "manifest.json").read_text())
    assert "saves" not in manifest["files"] and manifest["files"]["local"]["shape"] == [0, 0]
    write_vectors(tmp_path / "left", "device", given, {"empty": ["views", "heartbeat"]}, bundles)
    manifest = json.loads((tmp_path / "left" / "manifest.json").read_text())
    assert manifest["files"]["views"]["shape"][0] == 0 and manifest["files"]["heartbeat"]["shape"][0] == 0
    assert (tmp_path / "left" / "views.bin").stat().st_size == 0 and check_vectors(tmp_path / "left") == []
    damaged = bytearray((tmp_path / "left" / "readers.bin").read_bytes())
    damaged[0] ^= 1
    (tmp_path / "left" / "readers.bin").write_bytes(bytes(damaged))
    assert check_vectors(tmp_path / "left") == ["readers"]
