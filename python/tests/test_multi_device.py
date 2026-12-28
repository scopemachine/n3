"""Messages between devices (spec/arithmetic.md, 16h, experimental): a reader may hear a view of another device of
the project, and the device takes what that view sent through n3_device_hear. How it travelled stays outside n3."""
import sys
import textwrap

import numpy as np
import pytest

from n3e.bundle import read_device_bundle
from n3e.policy import DEFAULT_THETA, change_threshold
from n3e.project import build_project
from n3e.runtime import Device, DeviceLoop, NO_DECISION
from n3e.snapshot import Snapshot
from tests.helpers import on_runtime
from tests.test_project import LEVEL, recording

DAY = 600
TICKS = 900

HOUSE = """
project = "house"
format = 0
[needs]
reaction_s = 30
[[inputs]]
name = "window"
kind = "photoresistor"
range = [0, 4095]
stuck_after_s = 300
[[inputs]]
name = "door"
kind = "photoresistor"
range = [0, 4095]
stuck_after_s = 300
[[outputs]]
name = "led"
classes = ["off", "on"]
rebase_s = 0
reader = "readers:Across"
[[feedback]]
output = "led"
from = "button"
[[devices]]
name = "lamp"
inputs = ["window"]
outputs = ["led"]
tick_ms = 100
kept_bytes = 0
[[devices]]
name = "porch"
inputs = ["door"]
tick_ms = 100
kept_bytes = 0
[[views]]
name = "window-light"
intake = "lights:Level"
input = "window"
intake_args = { time_constants_s = [0.2, 1.6] }
[[views]]
name = "door-light"
intake = "lights:Level"
input = "door"
intake_args = { time_constants_s = [0.2, 1.6] }
"""

SOLO = HOUSE.replace('''[[inputs]]
name = "door"
kind = "photoresistor"
range = [0, 4095]
stuck_after_s = 300
''', "").replace('''[[devices]]
name = "porch"
inputs = ["door"]
tick_ms = 100
kept_bytes = 0
''', "").replace('''[[views]]
name = "door-light"
intake = "lights:Level"
input = "door"
intake_args = { time_constants_s = [0.2, 1.6] }
''', "")

ACROSS = """
    from n3e.v1 import Reader

    class Across(Reader):
        def hears(self, build):
            return build.views + build.other_views
"""

ALONE = """
    from n3e.v1 import Reader

    class Across(Reader):
        pass
"""

READINGS = {"window": recording(1, TICKS), "door": recording(2, TICKS)}


def house(tmp_path, readers=ACROSS, toml=HOUSE):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "readers.py").write_text(textwrap.dedent(readers))
    (tmp_path / "n3.toml").write_text(toml)
    for module in ("lights", "readers"):
        sys.modules.pop(module, None)
    return build_project(tmp_path / "n3.toml", recordings=READINGS, day_ticks=DAY)


class Porch:
    """The device that only sends: its loop, fed from the recording."""

    def __init__(self, build):
        self.loop, self.t = DeviceLoop(build.device_bundle()), 0
        self.loop.input("door", lambda: int(READINGS["door"][self.t]))

    def frames(self, t):
        self.t = t
        return self.loop.tick().frames


def lamp_loop(build):
    loop, clock = DeviceLoop(build.device_bundle()), [0]
    loop.input("window", lambda: int(READINGS["window"][clock[0]]))
    loop.output("led", lambda value: None)
    return loop, clock


def reference(build):
    return Device(build.device_id, [on_runtime(p.parts) for p in build.views],
                  [on_runtime(p.parts) for p in build.readers], build.health, DAY)


def window_frames(build, t):
    return {p.sender_id: np.full((1, 1), p.parts.sampler.sample(READINGS["window"][t]), np.uint8) for p in build.views}


def test_a_reader_may_name_a_view_of_another_device(tmp_path):
    lamp, porch = house(tmp_path)
    (reader,) = lamp.readers
    heard = {s.sender_id for s in reader.parts.receiver.senders}
    assert heard == {p.sender_id for p in (*lamp.views, *porch.views)}
    assert porch.views[0].sender_id not in {p.sender_id for p in lamp.views} and not porch.readers


SLOW_PORCH = HOUSE.replace('inputs = ["door"]\ntick_ms = 100', 'inputs = ["door"]\ntick_ms = 200')


def test_each_device_of_a_project_ticks_at_its_own_length(tmp_path):
    """The porch's 300 s without a change are 1,500 of its ticks of 200 ms; the lamp's are 3,000 of 100 ms."""
    lamp, porch = house(tmp_path, toml=SLOW_PORCH)
    assert [read_device_bundle(d.device_bundle()).tick_us for d in (lamp, porch)] == [100_000, 200_000]
    assert [d.views[0].parts.policy.stuck_ticks for d in (lamp, porch)] == [3000, 1500]
    assert [d.views[0].parts.policy.period_tenths for d in (lamp, porch)] == [20, 40]


LOOKS_ACROSS = """
    from n3e.v1 import Reader

    class Across(Reader):
        def hears(self, build):
            build.features("door-light", [0, 4095])
            return build.views + build.other_views
"""


def test_what_a_reader_hears_tick_by_tick_of_a_device_of_another_tick_is_refused(tmp_path):
    """Between two devices of one tick it is a row a tick; with two, no one row is right."""
    house(tmp_path / "one", LOOKS_ACROSS)
    with pytest.raises(ValueError, match="door-light.*200 ms.*100 ms"):
        house(tmp_path / "two", LOOKS_ACROSS, SLOW_PORCH)


def test_the_standard_reader_still_hears_its_own_device_only(tmp_path):
    lamp, _ = house(tmp_path, ALONE)
    assert [s.sender_id for s in lamp.readers[0].parts.receiver.senders] == [p.sender_id for p in lamp.views]


def test_a_view_another_device_hears_sends_every_change_of_its_codes(tmp_path):
    """The lamp's reader hears the porch's view, which then sends every change (θ 0, decision 88); the lamp's own view,
    heard on its device alone, keeps n³'s default, as both do while the lamp hears only itself."""
    def thresholds(lamp, porch):
        return [p.parts.policy.change_threshold for p in (*lamp.views, *porch.views)]

    def default(part):
        return change_threshold(DEFAULT_THETA, part.parts.calibration.mean.size)

    across, alone = house(tmp_path / "across"), house(tmp_path / "alone", ALONE)
    assert thresholds(*across) == [default(across[0].views[0]), 0] and default(across[0].views[0]) > 0
    assert thresholds(*alone) == [default(p) for p in (*alone[0].views, *alone[1].views)]


def test_two_devices_on_a_perfect_link_are_the_reference(tmp_path):
    """What the porch sends one tick, the lamp hears that tick: the reference's finish(heard)."""
    lamp, porch = house(tmp_path)
    loop, clock = lamp_loop(lamp)
    button, by_hand, far = loop.feedback("button"), reference(lamp), Porch(porch)
    door = porch.views[0].sender_id
    heard_door = 0
    for t in range(TICKS):
        clock[0] = t
        if t % 61 == 60:
            loop.press(button)
            by_hand.readers[lamp.readers[0].sender_id].wrong()
        sent = far.frames(t)
        heard_door += any(message[0] == door for message in sent)
        for message in sent:
            loop.hear(message)
        expected, got = by_hand.step(window_frames(lamp, t), sent), loop.tick()
        assert got.frames == expected.frames, t
        assert got.decisions == tuple(r.decision for r in expected.readers.values()), t
        assert got.readers == expected.readers, t
    assert heard_door > 10 and NO_DECISION not in got.decisions
    assert loop.tick().readers[lamp.readers[0].sender_id].used == 2


def test_a_device_that_hears_nothing_expires_the_far_view(tmp_path):
    lamp, porch = house(tmp_path)
    loop, clock = lamp_loop(lamp)
    far, reader = Porch(porch), lamp.readers[0].sender_id
    for message in far.frames(0):
        loop.hear(message)
    assert loop.tick().readers[reader].used == 2
    silence = 2 * lamp.readers[0].parts.policy.heartbeat_ticks
    used = [loop.tick().readers[reader].used for _ in range(silence + 1)]
    assert used[:silence] == [2] * silence and used[silence] == 1


def test_a_far_device_that_ticks_half_as_often_is_still_heard(tmp_path):
    """Its own clock: what it sends reaches the lamp every other tick, and it stays heard."""
    lamp, porch = house(tmp_path)
    loop, clock = lamp_loop(lamp)
    far, reader = Porch(porch), lamp.readers[0].sender_id
    used = []
    for t in range(600):
        clock[0] = t
        if t % 2 == 0:
            for message in far.frames(t // 2):
                loop.hear(message)
        used.append(loop.tick().readers[reader].used)
    assert set(used) == {2}


def test_only_the_newest_message_of_a_sender_waits_for_the_tick(tmp_path):
    lamp, porch = house(tmp_path)
    far = Porch(porch)
    door = porch.views[0].sender_id
    sent = [m for t in range(TICKS) for m in far.frames(t) if m[0] == door]
    other = next(m for m in sent if m[8:] != sent[-1][8:])

    def taught_by(*messages):
        """What the reader learnt from one press after hearing them: its snapshot keeps it."""
        loop, _ = lamp_loop(lamp)
        button = loop.feedback("button")
        for message in messages:
            loop.hear(message)
        loop.tick()
        loop.press(button)
        loop.tick()
        return loop.snapshot("copy")

    assert taught_by(other, sent[-1]) == taught_by(sent[-1]) != taught_by(other)


def test_a_message_nobody_on_the_device_hears_is_ignored(tmp_path):
    lamp, porch = house(tmp_path)
    loop, _ = lamp_loop(lamp)
    far = Porch(porch)
    door_message = next(m for m in far.frames(0) if m[0] == porch.views[0].sender_id)
    assert loop.hear(door_message) is True
    own = loop.tick().frames[0]
    assert loop.hear(own) is False                                            # the lamp's own view
    assert loop.hear(bytes((250,)) + door_message[1:]) is False               # a sender no part hears
    with pytest.raises(ValueError, match="MESSAGE"):
        loop.hear(door_message[:5])
    with pytest.raises(ValueError, match="MESSAGE"):
        loop.hear(door_message + bytes(300))


def test_a_device_of_a_project_of_its_own_hears_no_one(tmp_path):
    lamp, porch = house(tmp_path, ALONE)
    loop, _ = lamp_loop(lamp)
    assert all(loop.hear(message) is False for message in Porch(porch).frames(0))


def test_the_far_view_is_in_the_readers_table_of_the_bundle_only(tmp_path):
    """No new section: what a device hears is what its parts' sender tables name and it does not host."""
    lamp, porch = house(tmp_path)
    bundle = read_device_bundle(lamp.device_bundle())
    assert porch.views[0].sender_id not in {p.sender_id for p in bundle.parts}


def test_a_devices_own_reader_hears_its_view_every_tick_whatever_theta(tmp_path):
    """The lamp in a project of two devices (the default theta withholds a quiet view's frames from the radio) decides and
    learns as the same lamp alone (theta 0): its own reader reads its view's codes every tick, not only the sent frames.
    A press learns from the codes the reader keeps, so pressed often, one stale tick parts the two."""
    two, alone = house(tmp_path / "two", ALONE)[0], house(tmp_path / "one", ALONE, SOLO)[0]
    (loop_two, clock_two), (loop_one, clock_one) = lamp_loop(two), lamp_loop(alone)
    button_two, button_one = loop_two.feedback("button"), loop_one.feedback("button")
    view_two, withheld = two.views[0].sender_id, 0

    def learnt(loop):
        return Snapshot.parse(loop.snapshot("copy")).body

    for t in range(TICKS):
        clock_two[0] = clock_one[0] = t
        if t % 7 == 6:
            loop_two.press(button_two)
            loop_one.press(button_one)
        got_two, got_one = loop_two.tick(), loop_one.tick()
        withheld += not got_two.views[view_two].sent
        assert got_two.decisions == got_one.decisions, t
        assert learnt(loop_two) == learnt(loop_one), t
    assert withheld > 100, "the default theta must withhold frames here, or the test shows nothing"
