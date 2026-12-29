"""A sense's own pace (arithmetic.md, 16j): an input slower than its device is looked at only when it has something new, and all
that its views count in ticks they count in looks. So beside anything faster it is what it would be alone on a slower device."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from n3e import derive, seen
from n3e.bundle import DeviceBundle, DevicePart, read_device_bundle, write_device_bundle
from n3e.deployment import parse
from n3e.parts import view_to_bundle
from n3e.project import build_project
from n3e.rhythm import FLAG_STUCK, ViewCard
from n3e.runtime import C, DeviceLoop, N3Error
from tests.helpers import image_view
from tests.test_seen import LET_GO, PRESSED, Pads, build

TICK_MS, EVERY = 100, 4
SLOWER = {"tick_ms = 100": f"tick_ms = {EVERY * TICK_MS}"}
OWN_PACE = {'name = "pads"': f'name = "pads"\nevery_ms = {EVERY * TICK_MS}'}


# --- beside a faster sense it is what it would be alone -------------------------------------------------------------------

@pytest.fixture(scope="module")
def alone(tmp_path_factory):
    """The lamp and its pads on a device that ticks as often as the pads have something new."""
    return build("project", tmp_path_factory.mktemp("alone"), **SLOWER)


@pytest.fixture(scope="module")
def beside(tmp_path_factory):
    """The same pads, as slow, on a device that ticks EVERY times as often."""
    return build("project", tmp_path_factory.mktemp("beside"), **OWN_PACE)


def play(looks, seed=4):
    """Pads touched and let go for a few looks at a time."""
    rng, frames = np.random.default_rng(seed), []
    while len(frames) < looks:
        frames += [(rng.integers(0, 2, 4) * 200).astype(np.uint8)] * int(rng.integers(1, 9))
    return frames[:looks]


def test_its_views_do_at_each_look_what_they_would_do_at_each_tick_of_a_slower_device(alone, beside):
    slow, fast = Pads(alone), Pads(beside)
    for look, frame in enumerate(play(200)):
        if look % 50 == 49:                                 # and after a gap as long for both
            slow.loop.missed(7)
            fast.loop.missed(7 * EVERY)
        lived = slow.tick(frame).record()["views"]
        for since in range(EVERY):
            assert fast.tick(frame).record()["views"] == {"holds": {**lived["holds"], "looked": since == 0}}
            assert fast.last.decisions == slow.last.decisions


def test_a_pace_stated_as_the_devices_own_changes_nothing(tmp_path):
    stated = build("project", tmp_path / "stated", **{'name = "pads"': f'name = "pads"\nevery_ms = {TICK_MS}'})
    assert stated.device_bundle() == build("project", tmp_path / "not", **{}).device_bundle()


def test_what_is_stated_in_seconds_lasts_as_long_at_any_pace(beside, alone):
    """The stuck time of 10 minutes, and the second a hold is remembered."""
    (at_looks,), (at_ticks,) = beside.views, alone.views
    assert at_looks.parts.policy.stuck_ticks == at_ticks.parts.policy.stuck_ticks
    assert at_looks.parts.front.blob == at_ticks.parts.front.blob
    assert seen.names(beside)["views"][0]["keeps"][0]["fades_s"] == 1.0


# --- when it is looked at --------------------------------------------------------------------------------------------------

class Asked:
    """A device on its ticks, and on which of them its pads were asked."""

    def __init__(self, device):
        self.t, self.asked, self.loop = 0, [], DeviceLoop(device.device_bundle())
        self.loop.frame("pads", self._read)

    def _read(self):
        self.asked.append(self.t)
        return LET_GO

    def run(self, ticks):
        for _ in range(ticks):
            will = self.loop.will_read("pads")
            self.loop.tick()
            assert will == (self.asked[-1] == self.t)       # said beforehand, for a camera that must be started
            self.t += 1
        return self

    def missed(self, n):
        self.loop.missed(n)
        self.t += n
        return self


def test_it_is_asked_on_the_first_tick_and_then_only_when_it_has_something_new(beside):
    assert Asked(beside).run(13).asked == [0, 4, 8, 12]


def test_a_look_that_fell_due_in_a_gap_comes_at_the_next_tick_and_none_sooner_than_the_sensor_can(beside):
    assert Asked(beside).run(6).missed(1).run(6).asked == [0, 4, 8, 12]             # none fell due in it
    assert Asked(beside).run(6).missed(5).run(9).asked == [0, 4, 11, 15, 19]
    assert Asked(beside).run(6).missed(2 ** 32 - 1).missed(9).run(5).asked[2:] == [6 + 2 ** 32 + 8, 6 + 2 ** 32 + 12]


def test_between_looks_what_it_said_stands(beside):
    """Its codes for the readers, its card for a heartbeat; and it sends nothing."""
    device = Pads(beside)
    (sender,) = (view.sender_id for view in beside.views)
    for frame in play(30, seed=9):
        first = device.tick(frame).last.views[sender]
        for _ in range(EVERY - 1):
            later = device.tick(PRESSED - frame).last.views[sender]     # nobody asks what is there now
            assert later.card == first.card and later.out == b"" and later.sent == 0


# --- two senses, one slower, on a device with health --------------------------------------------------------------------------

ROOM = """
project = "room"
format = 0
[needs]
reaction_s = 5
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 1023]
stuck_after_s = 6000
[[inputs]]
name = "warmth"
kind = "thermometer"
range = [0, 1023]
stuck_after_s = 600
every_ms = 400
[[outputs]]
name = "blind"
classes = ["up", "down"]
rebase_s = 0
[[feedback]]
output = "blind"
from = "button"
[health]
commissioning_s = 172800
[[devices]]
name = "board"
inputs = ["light", "warmth"]
outputs = ["blind"]
tick_ms = 100
kept_bytes = 0
"""
VIEW = """
[[views]]
name = "{name}"
intake = "senses:Far"
input = "{input}"
intake_args = {{ middle = {middle} }}
"""
SENSES = '''
from n3e.v1 import Intake, Reading, ops


class Far(Intake):
    """How far the reading is from `middle` now. It keeps nothing: a memory of its own would follow on whatever the sensor does."""
    takes = Reading

    def __init__(self, middle):
        self.middle = middle

    def sample(self, reading):
        return abs(reading - self.middle) // 4

    def runs(self, x, build):
        return {"far": ops.scale(x, 4)}
'''
VIEWS = "".join(VIEW.format(name=f"{sensor}-{middle}", input=sensor, middle=middle)
                for sensor in ("light", "warmth") for middle in (0, 512))
WARM = (4, 5)                                               # the senders of the thermometer's views, after the board and the light's
DAY = 8000


def world(ticks, seed):
    """(light, warmth) a tick: what wanders over half a minute, as two sensors read it."""
    rng, x, out = np.random.default_rng(seed), 0.0, np.empty(ticks)
    for t in range(ticks):
        x += -x / 300 + rng.normal(0, 14)
        out[t] = x
    return tuple(np.clip(512 + out + rng.normal(0, 4, ticks), 0, 1023).astype(int) for _ in range(2))


def room(tmp_path, toml=ROOM, day_ticks=DAY, **changed):
    for old, new in changed.items():
        assert old in toml
        toml = toml.replace(old, new)
    (tmp_path / "n3.toml").write_text(toml + VIEWS)
    (tmp_path / "senses.py").write_text(SENSES)
    light, warmth = world(4000, 1)
    (device,) = build_project(tmp_path / "n3.toml", {"light": light, "warmth": warmth[::EVERY]}, day_ticks)
    return device


def lived(device, light, warmth):
    """Its ticks; each with the readings of its report."""
    loop, now = DeviceLoop(device.device_bundle()), SimpleNamespace(t=0)
    loop.input("light", lambda: light[now.t])
    loop.input("warmth", lambda: warmth[now.t])
    for now.t in range(len(light)):
        yield loop.tick(), tuple(loop._report.readings[0:2])


def test_a_slow_sensor_that_reads_at_random_is_named_and_a_fast_one_is_not_blamed(tmp_path):
    """Read again and again between two of its readings it would follow on from itself, and pass for a sensor that is well."""
    nights, breaks = 5, 3
    light, warmth = world(nights * DAY + 1, 7)
    warmth[breaks * DAY:] = np.random.default_rng(2).integers(100, 900, len(warmth) - breaks * DAY)
    warmth = np.repeat(warmth[::EVERY], EVERY)              # what it would answer to whoever asked between two of its readings
    reports = [tick.night.health for tick, _ in lived(room(tmp_path), light, warmth) if tick.night]
    assert len(reports) == nights
    assert [report.named for report in reports] == [[]] * breaks + [["warmth"]] * (nights - breaks)
    assert all(reports[-1].view(sender).damaged and reports[-1].view(sender).worth == 0 for sender in WARM)


def test_a_dead_slow_sensor_is_muted_within_the_day_by_two_of_its_own_windows(tmp_path):
    """A window is 250 looks: a thousand ticks of the thermometer's, 250 of the light's; each input's closes by itself."""
    light, warmth = world(DAY - 1, 8)
    warmth[2001:] = 512
    device = room(tmp_path, **{"commissioning_s = 172800": 'commissioning_s = 172800\nmute = "day"'})
    closed = {t: tick.window for t, (tick, _) in enumerate(lived(device, light, warmth)) if tick.window}
    of = {name: [t for t, window in closed.items() if name in [line.input for line in window.inputs]]
          for name in ("light", "warmth")}
    assert of["light"][:3] == [250, 500, 750] and of["warmth"][:3] == [1000, 2000, 3000]    # the first look pairs with none
    muted = [(t, window.muted_inputs()) for t, window in closed.items() if window.muted_inputs()]
    assert muted == [(4000, ["warmth"])]                    # its windows to 3000 and to 4000 name it


READER = """
from pathlib import Path

import numpy as np

from n3e.v1 import Reader


class Told(Reader):
    def readout(self, build):
        rising = np.arange(39) * 20
        read = rising - rising % 80                         # what a sensor asked on one tick in four would have said
        np.savez(Path(__file__).with_name("heard.npz"), light=build.features("light-0", rising),
                 warmth=build.features("warmth-0", rising), at_its_looks=build.features("warmth-0", read))
"""


def test_a_reader_type_is_told_what_its_reader_will_hear_at_each_tick(tmp_path):
    """It plays a world at the device's ticks (build.tick_s), whatever the pace of the senses in it; between two looks the last stands."""
    (tmp_path / "readers.py").write_text(READER)
    room(tmp_path, **{"rebase_s = 0": 'rebase_s = 0\nreader = "readers:Told"'})
    heard = np.load(tmp_path / "heard.npz")
    assert len(heard["warmth"]) == len(heard["light"]) == 39
    assert np.array_equal(heard["warmth"], heard["at_its_looks"])
    assert len(np.unique(heard["light"][:4], axis=0)) > 1 == len(np.unique(heard["warmth"][:4], axis=0))


# --- what it is told and shows ---------------------------------------------------------------------------------------------------

def test_the_bundle_and_the_names_say_how_often_it_is_looked_at(tmp_path):
    device = room(tmp_path)
    assert read_device_bundle(device.device_bundle()).inputs_every == (1, EVERY)
    names = seen.names(device)
    assert [(found["name"], found["every"]) for found in names["inputs"]] == [("light", 1), ("warmth", EVERY)]
    assert {"what": "a look at warmth", "kind": "time", "seconds": 0.4} in names["paces"]
    assert not any(pace["what"] == "a look at light" for pace in names["paces"])          # it is a tick


def test_its_reading_stays_the_last_one_read(tmp_path):
    """For the report, and for a reward's critic."""
    rising = np.arange(40) * 20
    for t, (_, readings) in enumerate(lived(room(tmp_path), rising, rising)):
        assert readings == (rising[t], rising[t - t % EVERY])


@pytest.mark.parametrize("every_ms, refused", [(250, "200 or 300"), (50, "100"), (25_700, "256"), (0, "every_ms"), ('"slow"', "every_ms")])
def test_a_pace_that_is_no_whole_number_of_ticks_is_refused_with_the_nearest_that_are(every_ms, refused):
    with pytest.raises(ValueError, match=refused):
        derive.look_ticks(parse(ROOM.replace("every_ms = 400", f"every_ms = {every_ms}")), "warmth")


def test_a_pace_is_256_ticks_at_most():
    assert derive.look_ticks(parse(ROOM.replace("every_ms = 400", "every_ms = 25600")), "warmth") == 256


def test_health_is_refused_for_an_input_it_would_see_too_seldom_to_score(tmp_path):
    """A night's score takes 502 looks a day (16g): at a tick of one second, one every 172 s."""
    seldom = {"tick_ms = 100": "tick_ms = 1000", "stuck_after_s = 6000": "stuck_after_s = 60000"}
    room(tmp_path, **seldom, **{"every_ms = 400": "every_ms = 172000"})
    with pytest.raises(ValueError, match="warmth.*502"):
        room(tmp_path, **seldom, **{"every_ms = 400": "every_ms = 173000"})


def test_a_view_that_listens_to_peers_is_refused_a_pace_of_its_own(tmp_path):
    """It would miss what they send between its looks (16j, "Not yet")."""
    parts, *_ = image_view()
    device = DeviceBundle(200, 100_000, 1000, 0, (DevicePart("view", parts.policy.sender_id, 0, view_to_bundle(parts)),), ("eye",),
                          (), (), inputs_kinds=(1,), inputs_shapes=(parts.front.declared.input_shape,))
    DeviceLoop(write_device_bundle(device))
    with pytest.raises(N3Error) as refused:
        DeviceLoop(write_device_bundle(replace(device, inputs_every=(2,))))
    assert refused.value.code == C.N3_ERR_UNSUPPORTED


def test_it_is_called_stuck_when_its_stated_time_has_passed(tmp_path):
    """600 s at the same reading: 1,500 looks, 6,000 ticks."""
    light, _ = world(7000, 5)
    flagged = [bool(ViewCard.unpack(tick.views[WARM[0]].card).flags & FLAG_STUCK)
               for tick, _ in lived(room(tmp_path, day_ticks=20_000), light, np.full(7000, 700))]
    assert flagged.index(True) == pytest.approx(6000, abs=EVERY) and all(flagged[flagged.index(True):])
