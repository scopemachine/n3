"""A view larger than one radio frame (spec/arithmetic.md, 11, 12 and 16h; decision 93): its own device's readers read it
from the device's memory, and the radio never carries it."""
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3e.alarm import AlarmParams
from n3e.bundle import DeviceBundle, DeviceFeedback, DevicePart, write_device_bundle
from n3e.calibration import Published, table_of
from n3e.message import KIND_PORTS, SENDER_VIEW, SENDER_READER, Calibration, fit_port_code
from n3e.monitor import Novelty
from n3e.view import View, assemble_view, build_view
from n3e.parts import PEER_GROUP, ReaderParts, view_to_bundle, reader_to_bundle
from n3e.policy import ResolverPolicy, squared_change
from n3e.project import build_project
from n3e.reader import Learning
from n3e.receiver import Receiver, SenderTable, standardise
from n3e.runtime import Device, DeviceLoop, NO_DECISION
from n3e import ops
from tests.helpers import on_runtime

LARGE = Path(__file__).resolve().parents[2] / "tools" / "vector_projects" / "large.toml"
SIDE, SPLIT, PIXELS, UNITS = 16, 4, 256, 512
VIEW, READER, DEVICE = 4, 20, 40
TICKS = 400


def change(shape):
    """What each pixel gained, then what each lost, against its own recent past: two units a pixel."""
    def gained_and_lost(x):
        past = ops.leaky(x, 3)
        return {"change": ops.concat(ops.positive(ops.sub(x, past)), ops.positive(ops.sub(past, x)))}
    return ops.front(gained_and_lost, shape)


def scenes(n, seed):
    """A bright patch that jumps about one half of the frame, then the other: frames and the half it is in (1: right)."""
    rng = np.random.default_rng(seed)
    frames, right = rng.integers(0, 24, (n, SIDE, SIDE, 1)), np.arange(n) // 25 % 2
    for t in range(n):
        x, y = rng.integers(0, 5) + 8 * right[t], rng.integers(0, 12)
        frames[t, y:y + 4, x:x + 4] += 200
    return frames.astype(np.uint8), right


def quarter(k):
    """The units of the whole frame's view that the view of its k-th band of rows has, in that view's order."""
    band = np.arange(k * PIXELS // SPLIT, (k + 1) * PIXELS // SPLIT)
    return np.concatenate([band, PIXELS + band])


def reader_of(views):
    tables = tuple(SenderTable(n.policy.sender_id, group, *table_of(n.calibration)) for group, n in enumerate(views))
    return ReaderParts(Receiver(tables, np.zeros((UNITS, 2), np.int8), np.zeros(2, np.int32)),
                       ResolverPolicy(READER, 1, 20, 20), Learning(rebase_shift=6))


@pytest.fixture(scope="module")
def whole():
    """The view of 512 units in one port, at n³'s default threshold."""
    experience, _ = scenes(600, 1)
    front, segments = change((SIDE, SIDE, 1))
    return assemble_view(build_view(front, segments, experience), experience, VIEW, SENDER_VIEW)


@pytest.fixture(scope="module")
def split(whole):
    """The same 512 units over four views of 128, each on its band of the frame, with the whole view's codes and tables."""
    experience, _ = scenes(600, 1)
    front, segments = change((SIDE // SPLIT, SIDE, 1))
    published, parts = whole.calibration, []
    scale = build_view(*change((SIDE, SIDE, 1)), experience).calibrations[0].scale
    for k, bands in enumerate(np.split(experience, SPLIT, axis=1)):
        units = quarter(k)
        fitted = build_view(front, segments, bands)
        view = View(front, (fit_port_code(1, segments[0], scale),),
                    (Calibration(scale, fitted.calibrations[0].mean, fitted.calibrations[0].std),), fitted.segments)
        parts.append(replace(assemble_view(view, bands, VIEW + k, SENDER_VIEW),
                             calibration=Published(published.mean[units], published.spread[units])))
    return tuple(parts)


def device_of(views, shape):
    reader, inputs = reader_of(views), tuple(f"band-{k}" for k in range(len(views)))
    parts = [DevicePart("view", n.policy.sender_id, k, view_to_bundle(n)) for k, n in enumerate(views)]
    parts.append(DevicePart("reader", READER, 0, reader_to_bundle(reader)))
    return write_device_bundle(DeviceBundle(DEVICE, 100_000, 10 * TICKS, 0, tuple(parts), inputs, ("side",),
                                            (DeviceFeedback("wrong", 0, None, "press"),), 0, (1,) * len(views), (shape,) * len(views)))


class Run:
    """A device of the views and their reader on the same scenes, "wrong" pressed whenever the reader is."""

    def __init__(self, views, seed=2):
        self.frames, self.right = scenes(TICKS, seed)
        self.views, self.t = views, 0
        self.loop = DeviceLoop(device_of(views, (SIDE // len(views), SIDE, 1)))
        for k in range(len(views)):
            self.loop.frame(f"band-{k}", lambda k=k: self.bands(self.t)[k])
        self.loop.output("side", lambda value: None)
        self.wrong, self.decision = self.loop.feedback("wrong"), NO_DECISION

    def bands(self, t):
        return np.split(self.frames[t], len(self.views), axis=0)

    def tick(self, t):
        self.t, pressed = t, self.decision not in (NO_DECISION, self.right[t - 1])
        if pressed:
            self.loop.press(self.wrong)
        tick = self.loop.tick()
        self.decision = tick.decisions[0]
        return tick, pressed

    def weights(self):
        head = 16                                       # arithmetic.md, 16i: the readout follows the snapshot's head
        return np.frombuffer(self.loop.snapshot("copy")[head:head + 8 * UNITS], "<i4").reshape(UNITS, 2)


def test_one_view_of_512_units_is_read_as_four_of_128(whole, split):
    """Done-when 1: the reader decides and learns tick for tick alike, though the four send and the one cannot."""
    order = np.concatenate([quarter(k) for k in range(SPLIT)])
    one, four, presses = Run((whole,)), Run(split), 0
    for t in range(TICKS):
        (got, pressed), (want, _) = one.tick(t), four.tick(t)
        presses += pressed
        assert got.decisions == want.decisions and NO_DECISION not in got.decisions, t
        assert np.array_equal(one.weights()[order], four.weights()), t
    assert presses > 5 and one.weights().any()


def test_the_radio_never_carries_it_and_the_heartbeat_carries_its_card(whole):
    run, beats = Run((whole,)), 0
    for t in range(TICKS):
        tick, _ = run.tick(t)
        report = tick.views[VIEW]
        assert report.sent == 0 and report.out == b""
        assert not any(frame[0] == VIEW or frame[5] == KIND_PORTS for frame in tick.frames)
        for frame in tick.heartbeats:
            entries = [frame[9 + 18 * k:27 + 18 * k] for k in range(frame[8])]
            assert [(e[0], e[1]) for e in entries] == [(VIEW, SENDER_VIEW), (READER, SENDER_READER)]
            assert entries[0][2:] == report.card
            beats += 1
    assert beats >= TICKS // 21


def test_its_policy_runs_and_only_the_sending_is_left_out(whole):
    """arithmetic.md 11: novelty's alarm takes a value whenever a view that fits would send; no sequence number goes."""
    calibrating = tuple(replace(a, calibrate=60_000) for a in whole.alarms)
    view, z_sent, passed = on_runtime(replace(whole, alarms=calibrating)), None, 0
    for frame in scenes(TICKS, 3)[0]:
        assert view.step(frame).sent == 0
        if z_sent is None or squared_change(view.code, z_sent) > whole.policy.change_threshold:
            z_sent, passed = view.code, passed + 1
        assert view._state.alarms[0].seen == passed
    assert 1 < passed < TICKS
    assert (view._state.counters.sequence, view._state.counters.sent) == (0, 0)


def test_the_binding_steps_a_device_by_hand_as_the_loop_does(whole, split):
    for views in ((whole,), split):
        run = Run(views)
        by_hand = Device(DEVICE, [on_runtime(n) for n in views], [on_runtime(reader_of(views))])
        for t in range(120):
            tick, pressed = run.tick(t)
            if pressed:
                by_hand.readers[READER].wrong()
            want = by_hand.step({n.policy.sender_id: b for n, b in zip(views, run.bands(t))})
            assert (tick.frames, tick.views, tick.readers) == (want.frames, want.views, want.readers), t


# --- what fits a frame, and the units a view may have ----------------------------------------------------------------

def plain(ports, seed=5):
    """A view whose units are its input's bytes, `ports` of them in turn: (parts, one input)."""
    def in_turn(x):
        index, out = np.arange(sum(ports))[:, None], {}
        for k, (start, units) in enumerate(zip(np.cumsum((0, *ports)), ports)):
            out[f"p{k}"] = ops.resample(x, (1, units, 1), index[start:start + units], np.ones((units, 1), np.int64), 0)
        return out
    experience = np.random.default_rng(seed).integers(0, 256, (200, 1, sum(ports), 1)).astype(np.uint8)
    view = build_view(*ops.front(in_turn, (1, sum(ports), 1)), experience)
    return assemble_view(view, experience, VIEW, SENDER_VIEW, theta=0, alarm=AlarmParams(calibrate=50)), experience[0]


@pytest.mark.parametrize("ports, sends", [((255,), True), ((256,), False), ((116,) * 4, True), ((117,) * 4, False),
                                          ((236, 236), True), ((240, 240), False)])
def test_a_view_fits_a_frame_by_its_ports_and_its_message(ports, sends):
    """A port's count is a byte, and a message of 8 + 2 a port + a byte every two units is at most 250."""
    parts, frame = plain(ports)
    report = on_runtime(parts).step(frame)
    size = 8 + sum(2 + (units + 1) // 2 for units in ports)
    assert (report.sent, len(report.out)) == ((KIND_PORTS, size) if sends else (0, 0))


def test_a_view_of_1024_units_holds_the_worst_its_bundle_allows():
    """arithmetic.md 12: z from end to end of its range each tick, against a mean at the other end and sixteen full
    directions: novelty and the policy's change are exact, at 1,024 x 2047² and 1,024 x 1022²."""
    parts, frame = plain((1024,))
    units, spread = 1024, Published(np.full(1024, 120, np.uint8), np.zeros(1024, np.uint8))
    table = SenderTable(VIEW, 0, *table_of(spread))
    low, high = (standardise(table, np.full((1, units), code, np.uint8))[0] for code in (0, 15))
    assert set(low) == {-511} and set(high) == {511}
    change_of_all = units * 1022 ** 2
    worst = replace(parts, calibration=spread, novelty=Novelty(np.full(units, -511, np.int16), np.full((16, units), 127, np.int8)))
    dark, bright = np.zeros_like(frame), np.full_like(frame, 255)
    for threshold, passes in ((change_of_all - 1, 3), (change_of_all, 1)):
        view = on_runtime(replace(worst, policy=replace(worst.policy, change_threshold=threshold)))
        view._view.alarms[0].calibrate = 60_000
        energies = [view.step(x).novelty for x in (bright, dark, bright)]
        assert energies == [units * 2047 ** 2, 0, units * 2047 ** 2]
        assert view._state.alarms[0].seen == passes


@pytest.mark.parametrize("widths", [(1025,), (512, 513)])
def test_a_view_of_1025_units_is_refused(widths):
    """By the runtime, over all its ports: the builder opens every front through it."""
    with pytest.raises(ValueError, match="1025 units.*at most 1024"):
        plain(widths)


def test_a_view_no_frame_carries_listens_to_no_peers(whole):
    """A peer of its units would have to send them (arithmetic.md, 12)."""
    table = SenderTable(9, PEER_GROUP, *table_of(whole.calibration))
    peers = Receiver((table,), np.zeros((UNITS, 0), np.int8), np.zeros(0, np.int32))
    with pytest.raises(ValueError, match="BUNDLE"):
        on_runtime(replace(whole, peers=peers))


# --- in a project ----------------------------------------------------------------------------------------------------

RECORDINGS = {"camera": scenes(600, 1)[0][:, :8], "light": np.random.default_rng(4).integers(0, 4096, 600)}
FAR = '''
[[inputs]]
name = "porch"
kind = "photoresistor"
range = [0, 4095]
stuck_after_s = 300
[[outputs]]
name = "far"
classes = ["left", "right"]
rebase_s = 6.4
reader = "readers:Everything"
[[feedback]]
output = "far"
from = "button-2"
[[devices]]
name = "elsewhere"
inputs = ["porch"]
outputs = ["far"]
tick_ms = 100
kept_bytes = 0
[[views]]
name = "porch-1"
intake = "n3/intakes/leaky_bank"
input = "porch"
intake_args = { time_constants_s = [0.2, 0.8], jitter_s = [1.6] }
'''


def test_a_project_builds_it_with_its_alarm_from_the_rate_its_message_changes_at():
    (built,) = build_project(LARGE, recordings=RECORDINGS)
    view = next(p for p in built.views if p.name == "camera-change")
    assert sum(p.count for p in view.parts.ports) == UNITS and len(built.device_bundle())
    assert view.parts.alarms[0].window >= 1


def test_a_reader_of_another_device_is_refused_it_by_name_and_size(tmp_path):
    folder = tmp_path / "project"
    shutil.copytree(LARGE.parent / "intakes", folder / "intakes")
    (folder / "readers.py").write_text("from n3e.v1 import Reader\n\n\nclass Everything(Reader):\n"
                                       "    def hears(self, build):\n        return build.views + build.other_views\n")
    (folder / "n3.toml").write_text(LARGE.read_text() + FAR)
    with pytest.raises(ValueError, match="camera-change.*266 bytes.*250"):
        build_project(folder / "n3.toml", recordings={**RECORDINGS, "porch": RECORDINGS["light"]})
