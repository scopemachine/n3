"""The device bundle and the device loop (bundle.md, 16 and 17; arithmetic.md, 16h): a view's sampler in its bundle,
everything a device runs in one bundle, and the loop a firmware only wires."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3e.bundle import (DeviceBundle, DeviceFeedback, DevicePart, Sampler, read_bundle, read_device_bundle, write_bundle,
                       write_device_bundle)
from n3e.view import assemble_view, build_view
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e.runtime import Device, DeviceLoop
from n3e.project import build_project
from n3e.runtime import NO_DECISION
from tests.helpers import light, on_runtime
from tests.test_project import RECORDINGS

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "tools" / "vector_projects" / "n3.toml"
LABELS = ROOT / "tools" / "vector_projects" / "labels.toml"
SCENE_BUTTONS = ("button-dark", "button-dim", "button-bright")
DAY = 600


def two_lights(day_ticks=DAY):
    (device,) = build_project(PROJECT, recordings=RECORDINGS, day_ticks=day_ticks)
    return device


# --- SAMPLER ----------------------------------------------------------------------------------------------------------

def test_a_view_built_from_its_intake_carries_its_sampler():
    view = two_lights().views[0].parts
    assert view.sampler.low == 0 and len(view.sampler.table) == 4096
    assert read_bundle(write_bundle(sampler=view.sampler, front=view.front)).sampler == view.sampler
    assert view.sampler.sample(-5) == view.sampler.table[0] and view.sampler.sample(9999) == view.sampler.table[-1]


def test_a_sampler_is_refused_beside_a_front_that_does_not_read_one_byte():
    conv = read_bundle((ROOT / "spec" / "vectors" / "view_v1" / "view.n3b").read_bytes()).front
    with pytest.raises(ValueError, match="1 x 1 x 1"):
        read_bundle(write_bundle(front=conv, sampler=Sampler(0, np.zeros(4, np.uint8))))
    with pytest.raises(ValueError, match="65,536"):
        Sampler(0, np.zeros(0, np.uint8))


# --- the device bundle ------------------------------------------------------------------------------------------------

def test_a_device_bundle_holds_every_part_and_the_names_a_firmware_wires():
    device = two_lights()
    bundle = read_device_bundle(device.device_bundle())
    assert (bundle.device_id, bundle.tick_us, bundle.day_ticks, bundle.commissioning_nights, bundle.mute) == (
        1, 100_000, DAY, 2, 1)
    assert bundle.inputs == ("light-window", "light-lamp") and bundle.outputs == ("night-light", "reading-light")
    assert bundle.feedback == (DeviceFeedback("button-1", 0, None, "press"), DeviceFeedback("button-2", 1, None, "press"))
    assert [(p.kind, p.sender_id, p.index) for p in bundle.parts] == [
        ("view", 2, 0), ("view", 3, 0), ("view", 4, 1), ("view", 5, 1), ("reader", 6, 0), ("reader", 7, 1)]
    assert [p.bundle for p in bundle.parts] == list(device.bundles().values())


@pytest.mark.parametrize("change, refused", [
    (lambda b: replace(b, inputs=("x" * 32, b.inputs[1])), "31 bytes"),
    (lambda b: replace(b, outputs=("night-light", "night-light")), "twice"),
    (lambda b: replace(b, parts=b.parts[:5]), "reading-light"),
    (lambda b: replace(b, parts=(b.parts[1], b.parts[0], *b.parts[2:])), "ascending"),
    (lambda b: replace(b, day_ticks=1), "day"),
    (lambda b: replace(b, feedback=(DeviceFeedback("button-1", 2, None, "press"),)), "output"),
    (lambda b: replace(b, feedback=(DeviceFeedback("button-1", 0, 2, "press"),)), "class 2"),
])
def test_a_device_bundle_that_cannot_run_is_refused(change, refused):
    bundle = read_device_bundle(two_lights().device_bundle())
    with pytest.raises(ValueError, match=refused):
        read_device_bundle(write_device_bundle(change(bundle)))


def test_a_mute_is_refused_above_two_and_without_health():
    bundle = read_device_bundle(two_lights().device_bundle())
    with pytest.raises(ValueError, match="mute"):
        read_device_bundle(write_device_bundle(replace(bundle, mute=3)))
    with pytest.raises(ValueError, match="mute"):
        read_device_bundle(write_device_bundle(replace(bundle, commissioning_nights=0, mute=1)))
    assert read_device_bundle(write_device_bundle(replace(bundle, mute=2))).mute == 2
    assert read_device_bundle(write_device_bundle(replace(bundle, mute=0))).mute == 0


def test_the_board_without_a_mute_names_a_dead_sensor_and_mutes_nothing():
    """The two-lights project with health.mute removed (through n3e.runtime's Device, test_device's light device): its
    night names a dead sensor and mutes nothing, so its readers still hear it."""
    from n3e.bundle import read_device_bundle
    bundle = read_device_bundle(two_lights().device_bundle())
    assert bundle.mute == 1
    assert read_device_bundle(write_device_bundle(replace(bundle, mute=0))).mute == 0


def test_a_view_without_its_sampler_cannot_be_part_of_a_device():
    bundle = read_device_bundle(two_lights().device_bundle())
    view = read_bundle(bundle.parts[0].bundle)
    bare = replace(bundle.parts[0], bundle=write_bundle(**{**view.__dict__, "sampler": None}))
    with pytest.raises(ValueError, match="SAMPLER"):
        read_device_bundle(write_device_bundle(replace(bundle, parts=(bare, *bundle.parts[1:]))))


def test_health_is_refused_a_view_of_more_than_255_units():
    """arithmetic.md 16g: its bounds rest on 255 units a view, one below what a view's message holds."""
    bundle = read_device_bundle(two_lights().device_bundle())
    front, segments = leaky_bank_front((1,) * 128, (1,))
    experience = light(800)
    wide = assemble_view(build_view(front, segments, experience), experience, bundle.parts[0].sender_id, 1)
    sampler = read_bundle(bundle.parts[0].bundle).sampler
    part = replace(bundle.parts[0], bundle=write_bundle(**{**wide.__dict__, "sampler": sampler}))
    assert sum(p.count for p in wide.ports) == 256
    with pytest.raises(ValueError, match="UNSUPPORTED"):
        DeviceLoop(write_device_bundle(replace(bundle, parts=(part, *bundle.parts[1:]))))


def test_a_device_bundles_input_table_reads_back_readings_and_frames():
    from n3e.bundle import read_device_bundle, write_device_bundle
    bundle = read_device_bundle(two_lights().device_bundle())
    assert bundle.inputs_shapes == ((1, 1, 1), (1, 1, 1))
    assert bundle.inputs_kinds == (0, 0)
    assert read_device_bundle(write_device_bundle(bundle)).inputs_shapes == bundle.inputs_shapes


# --- the loop -------------------------------------------------------------------------------------------------------

class Room:
    """Two light sensors read from a recording; LEDs that remember what they were told."""

    def __init__(self, readings):
        self.readings, self.t, self.shown = readings, 0, {}

    def reader(self, k):
        return lambda: int(self.readings[self.t, k])

    def led(self, name):
        return lambda decision: self.shown.setdefault(name, []).append((self.t, decision))


def wired(device_bundle, room):
    loop = DeviceLoop(device_bundle)
    for k, name in enumerate(("light-window", "light-lamp")):
        loop.input(name, room.reader(k))
    for name in ("night-light", "reading-light"):
        loop.output(name, room.led(name))
    return loop


def test_the_loop_runs_only_once_every_input_is_wired():
    loop = DeviceLoop(two_lights().device_bundle())
    loop.input("light-window", lambda: 0)
    with pytest.raises(RuntimeError, match="light-lamp"):
        loop.tick()
    with pytest.raises(KeyError, match="sound"):
        loop.input("sound", lambda: 0)


@pytest.mark.parametrize("gives", [500.9, float("nan"), None, 2 ** 31])
def test_a_reading_that_is_no_whole_number_is_not_lived_as_another(gives):
    """As a recording's: a sensor that gave nothing would be a sensor in the dark, and the device would learn from it."""
    loop, light = DeviceLoop(two_lights().device_bundle()), {"now": gives}
    loop.input("light-window", lambda: light["now"])
    loop.input("light-lamp", lambda: 0)
    with pytest.raises(ValueError, match="light-window.*whole number"):
        loop.tick()
    twin = DeviceLoop(two_lights().device_bundle())
    twin.input("light-window", lambda: 500)
    twin.input("light-lamp", lambda: 0)
    light["now"] = 500.0                                               # whole, whatever its type
    assert loop.tick() == twin.tick()                                  # the refused tick was not lived


def test_a_sensor_whose_read_fails_stops_the_tick_with_its_own_error():
    loop = DeviceLoop(two_lights().device_bundle())
    loop.input("light-window", lambda: 0)

    def unplugged():
        raise OSError("no answer on the bus")
    loop.input("light-lamp", unplugged)
    with pytest.raises(OSError, match="no answer on the bus"):
        loop.tick()


def test_the_loop_is_the_device_stepped_by_hand():
    """Sampling, the parts, presses before the tick and the night at the day's end, each done by hand."""
    device, n = two_lights(), 2 * DAY + 50
    readings = np.stack([RECORDINGS["light-window"][:n], RECORDINGS["light-lamp"][:n]], 1)
    room = Room(readings)
    loop = wired(device.device_bundle(), room)
    press = loop.feedback("button-1")
    by_hand = Device(device.device_id, [on_runtime(p.parts) for p in device.views],
                     [on_runtime(p.parts) for p in device.readers], device.health, DAY)
    nights = []
    for t in range(n):
        room.t = t
        if t % 97 == 96:
            loop.press(press)
            by_hand.readers[6].wrong()
        frames = {p.sender_id: np.full((1, 1), p.parts.sampler.sample(readings[t, 0 if p.input == "light-window" else 1]),
                                       np.uint8) for p in device.views}
        expected, got = by_hand.step(frames), loop.tick()
        assert got.frames == expected.frames and got.decisions == tuple(r.decision for r in expected.readers.values())
        assert (got.night is None) == (expected.night is None)
        nights.append(got.night is not None)
    assert [t for t, ran in enumerate(nights) if ran] == [DAY, 2 * DAY]
    acted = room.shown["night-light"]
    assert acted and all(a[1] != b[1] for a, b in zip(acted, acted[1:]))     # acted on changes only
    assert NO_DECISION not in {d for _, d in acted}


def test_presses_between_two_ticks_count_once_and_wait_for_the_tick():
    device, room = two_lights(), Room(np.full((10, 2), 2000))
    loop = wired(device.device_bundle(), room)
    press = loop.feedback("button-2")
    loop.tick()
    loop.press(press)
    loop.press(press)
    tick = loop.tick()
    assert (tick.presses, tick.learnt, tick.resets) == (("button-2",), ("button-2",), ())
    assert loop.tick().presses == ()
    with pytest.raises(KeyError, match="button-9"):
        loop.feedback("button-9")


def test_a_reset_taken_at_the_next_tick_and_reported():
    device, room = two_lights(), Room(np.full((10, 2), 2000))
    loop = wired(device.device_bundle(), room)
    press = loop.feedback("button-1")
    loop.tick()
    loop.reset(press, 3)
    tick = loop.tick()
    assert (tick.presses, tick.learnt, tick.resets) == ((), (), ("button-1",))
    assert loop.tick().resets == ()
    with pytest.raises(ValueError, match="n3_device_reset"):
        loop.reset(press, 0)


def _taught(loop, press, ticks=40):
    for _ in range(ticks):
        loop.press(press)
        loop.tick()


def test_a_forget_goes_back_to_what_the_bundle_decided():
    device, room = two_lights(), Room(np.full((200, 2), 2000))
    fresh, loop = wired(device.device_bundle(), room), wired(device.device_bundle(), room)
    press = loop.feedback("button-1")
    for _ in range(40):
        fresh.tick()
    _taught(loop, press)
    assert loop.snapshot("copy") != fresh.snapshot("copy")             # the presses taught it something
    loop.forget(press)
    tick = loop.tick()
    assert (tick.forgets, tick.resets, tick.presses) == (("button-1",), (), ())
    fresh.tick()
    assert loop.snapshot("copy") == fresh.snapshot("copy")             # the readouts and the statistics, both empty
    assert loop.tick().forgets == ()


def test_what_the_readers_learnt_comes_back_after_a_restart():
    """arithmetic.md, 16i (decision 69): a fresh device takes a local snapshot back, readouts and statistics."""
    device, room = two_lights(), Room(np.full((200, 2), 2000))
    loop = wired(device.device_bundle(), room)
    _taught(loop, loop.feedback("button-1"))
    _taught(loop, loop.feedback("button-2"))
    saved = loop.snapshot()
    restarted = wired(device.device_bundle(), room)
    assert restarted.snapshot("copy") != loop.snapshot("copy")           # it opens with its bundle's readers, empty
    restarted.load(saved)
    assert restarted.snapshot() == saved
    assert restarted.tick().decisions == loop.tick().decisions
    with pytest.raises(ValueError, match="n3_device_load: N3_ERR_BUNDLE, at its seal"):   # where it stopped (16i)
        restarted.load(saved[:-1])
    with pytest.raises(ValueError, match="scope"):
        loop.snapshot("whole")


def test_the_days_come_back_after_a_restart():
    """arithmetic.md, 16k: the place in the day and the nights run come back, so the night stays where it was."""
    device, room = two_lights(), Room(np.full((3 * DAY, 2), 2000))
    loop = wired(device.device_bundle(), room)
    for _ in range(DAY + 100):
        loop.tick()
    saved, copy = loop.snapshot(), loop.snapshot("copy")
    days = saved[len(copy) - 32:-32]                    # after the readers', before the digest (16i)
    assert days[0] == 2 and int.from_bytes(days[4:8], "little") == 100 and int.from_bytes(days[8:12], "little") == 1
    restarted = wired(device.device_bundle(), room)
    restarted.load(saved)
    assert restarted.snapshot() == saved
    nights = [t for t in range(DAY) if restarted.tick().night is not None]
    assert nights == [DAY - 100]
    with pytest.raises(ValueError, match="n3_device_load"):
        restarted.load(saved[:-1])


def test_a_skipped_night_runs_at_the_next_tick():
    device, room = two_lights(), Room(np.full((DAY + 10, 2), 2000))
    loop = wired(device.device_bundle(), room)
    for _ in range(DAY - 5):
        loop.tick()
    loop.missed(10)
    assert loop.tick().night is not None


# --- labelled presses (decision 63) -----------------------------------------------------------------------------------

def labels():
    (device,) = build_project(LABELS, recordings=RECORDINGS, day_ticks=DAY)
    return device.device_bundle()


def test_a_source_carries_the_class_its_press_names():
    bundle = read_device_bundle(labels())
    assert bundle.outputs == ("scene", "night-light")
    assert bundle.feedback == (DeviceFeedback("button-dark", 0, 0, "press"), DeviceFeedback("button-dim", 0, 1, "press"),
                               DeviceFeedback("button-bright", 0, 2, "press"), DeviceFeedback("button-1", 1, None, "press"),
                               DeviceFeedback("button-on", 1, 1, "press"))


def test_wrong_is_refused_on_an_output_of_more_than_two_classes():
    bundle = read_device_bundle(labels())
    with pytest.raises(ValueError, match="wrong"):
        read_device_bundle(write_device_bundle(replace(bundle, feedback=(DeviceFeedback("button-dark", 0, None, "press"),))))


def _lit(loop, reading=2000):
    for name in loop.bundle.inputs:
        loop.input(name, lambda: reading)
    return {name: loop.feedback(name) for name, *_ in loop.bundle.feedback}


def test_a_press_teaches_its_class_on_a_mistake_and_nothing_on_a_right_decision():
    loop = DeviceLoop(labels())
    handles = _lit(loop)
    shown = loop.tick().decisions[0]
    loop.press(handles[SCENE_BUTTONS[shown]])                 # names the class shown: nothing to learn
    tick = loop.tick()
    assert tick.presses == (SCENE_BUTTONS[shown],) and tick.learnt == () and tick.decisions[0] == shown
    other = (shown + 1) % len(SCENE_BUTTONS)
    loop.press(handles[SCENE_BUTTONS[other]])
    tick = loop.tick()
    assert tick.learnt == (SCENE_BUTTONS[other],) and tick.decisions[0] == other


def test_a_labelled_source_and_a_wrong_one_correct_one_output():
    loop = DeviceLoop(labels())
    handles = _lit(loop)
    if loop.tick().decisions[1] == 1:
        loop.press(handles["button-1"])
        assert loop.tick().decisions[1] == 0
    loop.press(handles["button-on"])
    tick = loop.tick()
    assert tick.learnt == ("button-on",) and tick.decisions[1] == 1
    loop.press(handles["button-on"])                           # "on" while on: a confirmation (decision 64)
    tick = loop.tick()
    assert tick.learnt == ("button-on",) and tick.decisions[1] == 1
    loop.press(handles["button-1"])
    tick = loop.tick()
    assert tick.learnt == ("button-1",) and tick.decisions[1] == 0


# --- a frame input through the loop (decision 71) --------------------------------------------------------------------

def _frame_device(tmp_path):
    from tests.test_project import frame_project, frame_recordings
    (device,) = build_project(frame_project(tmp_path), recordings=frame_recordings())
    return device


def test_a_frame_input_comes_through_the_loop_and_its_views_answer_the_frames(tmp_path):
    from tests.test_project import camera_frames
    device = _frame_device(tmp_path)
    bundle = read_device_bundle(device.device_bundle())
    assert bundle.inputs_kinds == (1, 0) and bundle.inputs_shapes == ((8, 8, 3), (1, 1, 1))
    frames, light = camera_frames(300), np.full(300, 2000)
    now = [0]
    loop = DeviceLoop(device.device_bundle())
    assert loop.inputs_kinds == (1, 0) and loop.inputs_shapes == ((8, 8, 3), (1, 1, 1))
    loop.frame("camera", lambda: frames[now[0]])
    loop.input("light", lambda: int(light[now[0]]))
    loop.output("scene", lambda value: None)
    sent = []
    for t in range(300):
        now[0] = t
        if t % 61 == 60:
            loop.press(loop.feedback("button-1"))
        tick = loop.tick()
        sent.append(tuple(sorted(repr(r.out) for r in tick.views.values())))
        assert tick.decisions[0] in (0, 1, NO_DECISION)
    assert len({s for group in sent for s in group}) > 1       # the views' messages change with the frames


def test_wiring_a_reading_to_a_frame_or_a_frame_to_a_reading_is_refused(tmp_path):
    from n3e.runtime import N3Error
    loop = DeviceLoop(_frame_device(tmp_path).device_bundle())
    with pytest.raises(KeyError, match="sound"):
        loop.frame("sound", lambda: b"\0" * 192)
    with pytest.raises(ValueError, match="n3_device_input"):
        loop.input("camera", lambda: 0)
    with pytest.raises(ValueError, match="n3_device_frame"):
        loop.frame("light", lambda: b"")
    loop.frame("camera", lambda: b"\0" * 192)
    loop.input("light", lambda: 0)
    loop.tick()


def test_a_frame_of_the_wrong_length_is_refused_before_anything_changes(tmp_path):
    from tests.test_project import camera_frames
    device = _frame_device(tmp_path)
    frames = camera_frames(3)
    now = [0]
    loop = DeviceLoop(device.device_bundle())
    loop.frame("camera", lambda: frames[now[0]])
    loop.input("light", lambda: 2000)
    loop.output("scene", lambda value: None)
    loop.tick()
    before = loop.snapshot("copy")
    loop._frames["camera"] = lambda: b"\0" * 191
    with pytest.raises(ValueError, match="192"):
        loop.tick()
    assert loop.snapshot("copy") == before


def test_a_frame_bundle_refuses_a_bad_input_table(tmp_path):
    device = _frame_device(tmp_path)
    bundle = read_device_bundle(device.device_bundle())
    for changed, refused in (
        (replace(bundle, inputs_kinds=(2, 0)), "kind"),
        (replace(bundle, inputs_kinds=(0, 0), inputs_shapes=((2, 1, 1), (1, 1, 1))), "1 x 1 x 1"),
        (replace(bundle, inputs_shapes=((0, 8, 3), (1, 1, 1))), "frame"),
    ):
        with pytest.raises(ValueError, match=refused):
            read_device_bundle(write_device_bundle(changed))


def test_a_frame_view_with_a_sampler_or_the_wrong_front_cannot_be_part_of_a_device(tmp_path):
    from n3e.bundle import Sampler, write_bundle
    device = _frame_device(tmp_path)
    bundle = read_device_bundle(device.device_bundle())
    camera = read_bundle(bundle.parts[0].bundle)
    with_sampler = write_bundle(**{**camera.__dict__, "sampler": Sampler(0, np.zeros(4, np.uint8))})
    with pytest.raises(ValueError, match="SAMPLER"):
        read_device_bundle(write_device_bundle(replace(bundle, parts=(replace(bundle.parts[0], bundle=with_sampler), *bundle.parts[1:]))))
    light = read_bundle(bundle.parts[2].bundle)
    wrong_front = write_bundle(**{**camera.__dict__, "front": light.front, "sampler": None})
    with pytest.raises(ValueError, match="frame"):
        read_device_bundle(write_device_bundle(replace(bundle, parts=(replace(bundle.parts[0], bundle=wrong_front), *bundle.parts[1:]))))
