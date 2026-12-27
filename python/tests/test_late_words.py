"""A correction that comes late (arithmetic.md, 16e; deployment.md, `feedback.delay_s`): a person speaks about a second after
what they speak of, and the word is about what stood out most in that time."""
import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from n3 import derive
from n3.bundle import DeviceFeedback, _write_learning, read_bundle, read_device_bundle, write_device_bundle
from n3.deployment import load, parse
from n3.parts import reader_from_bundle, reader_to_bundle
from n3.project import build_project
from n3.reader import ACTS, NATURAL, Learning
from n3.runtime import NO_DECISION, DeviceLoop, Now, Reader
from tests.helpers import on_runtime
from tests.test_acting import ROBOT, acting_parts
from tests.test_reader import SENDER, fed_parts, ports

QUIET, TOUCH, HARDER = (8, 8, 8), (14, 8, 3), (15, 8, 1)          # an input of 0s, one far from the usual, one farther
MIRROR = TOUCH[::-1]                                              # as far as TOUCH, another way
OFF, ON = 0, 1
MOMENTS = 20
WRAP = 1 << 32
KINDS = {"corrections": Learning(moments=MOMENTS), "natural": Learning(step=0, kind=NATURAL, moments=MOMENTS)}


def born_off(learning=KINDS["corrections"]):
    """A reader that is off until taught, whose input is 20 a code away from 8."""
    scale = np.full(3, 20)
    return on_runtime(fed_parts(16 * scale, -128 * scale, learning, bias=[256, 0]))


def senses(reader, *scenes, now=None):
    """One tick a scene; None: its node is muted, so it decides nothing."""
    for k, codes in enumerate(scenes):
        (reader.mute if codes is None else reader.unmute)(SENDER)
        reader.step([ports(codes or QUIET)], None if now is None else Now((now + k) % WRAP))
    return reader


def does(reader, codes):
    return senses(reader, codes).decision


def same_readout(a, b):
    return (np.array_equal(a.readout.weights, b.readout.weights) and np.array_equal(a.readout.bias, b.readout.bias))


# --- what it is about -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("silence", [0, 1, 10, 19])
def test_a_late_word_teaches_what_the_same_word_on_time_does(kind, silence):
    on_time, late = (senses(born_off(KINDS[kind]), QUIET, QUIET, TOUCH) for _ in range(2))
    assert on_time.correct(ON) == 1
    senses(late, *[QUIET] * silence)
    assert late.correct(ON, late=MOMENTS) == 1
    assert same_readout(on_time, late)


def test_after_a_late_word_it_answers_the_touch_and_stays_as_it_was_when_left_alone():
    reader = senses(born_off(), QUIET, TOUCH, *[QUIET] * 10)
    reader.correct(ON, late=MOMENTS)
    assert does(reader, TOUCH) == ON and does(reader, QUIET) == OFF


def test_the_same_word_taken_as_on_time_teaches_the_silence():
    """What the delay is for: without it, the word goes to the quiet instant it was said in."""
    reader = senses(born_off(), QUIET, TOUCH, *[QUIET] * 10)
    reader.correct(ON)
    assert does(reader, QUIET) == ON


@pytest.mark.parametrize("silence, about", [(4, TOUCH), (5, QUIET)])
def test_it_reaches_back_as_far_as_stated_and_no_further(silence, about):
    reader, told = senses(born_off(), TOUCH, *[QUIET] * silence), senses(born_off(), about)
    reader.correct(ON, late=5), told.correct(ON)
    assert same_readout(reader, told)


def test_ticks_that_were_skipped_are_time_passed():
    """Five ticks of 0.1 s are half a second whether or not the device ran each of them."""
    reader, told = senses(born_off(), TOUCH, now=0), senses(born_off(), QUIET)
    senses(reader, QUIET, now=5)
    reader.correct(ON, late=5), told.correct(ON)
    assert same_readout(reader, told)


@pytest.mark.parametrize("scenes, about", [
    pytest.param((TOUCH, QUIET, HARDER, QUIET), HARDER, id="what stood out more, the later"),
    pytest.param((HARDER, QUIET, TOUCH, QUIET), HARDER, id="what stood out more, the earlier"),
    pytest.param((TOUCH, QUIET, MIRROR, QUIET), MIRROR, id="of equals, the latest"),
    pytest.param((QUIET, QUIET, QUIET), QUIET, id="nothing stood out"),
])
def test_of_several_things_the_word_goes_to_one(scenes, about):
    reader, told = senses(born_off(), *scenes), senses(born_off(), about)
    reader.correct(ON, late=MOMENTS), told.correct(ON)
    assert same_readout(reader, told)


def test_older_moments_make_room_for_new_ones():
    reader, told = senses(born_off(), HARDER, *[QUIET] * 45, TOUCH, *[QUIET] * 3), senses(born_off(), TOUCH)
    reader.correct(ON, late=MOMENTS), told.correct(ON)
    assert same_readout(reader, told)


@pytest.mark.parametrize("kind", KINDS)
def test_across_the_tick_counters_wrap_it_reaches_back_as_from_0(kind):
    lives = [senses(born_off(KINDS[kind]), QUIET, TOUCH, *[QUIET] * 6, now=first) for first in (0, WRAP - 4)]
    for reader in lives:
        reader.correct(ON, late=MOMENTS)
    assert same_readout(*lives) and does(lives[1], TOUCH) == ON


# --- a word after a word --------------------------------------------------------------------------------------------

def test_the_same_word_again_finds_it_taught():
    reader = senses(born_off(), TOUCH, QUIET, QUIET)
    assert reader.correct(ON, late=MOMENTS) == 1
    senses(reader, QUIET)
    assert reader.correct(ON, late=MOMENTS) == 0


def test_wrong_said_twice_about_one_thing_goes_back():
    reader = senses(born_off(), TOUCH, QUIET, QUIET)
    assert reader.wrong(late=MOMENTS) == 1 and does(born_off(), TOUCH) == OFF
    senses(reader, QUIET)
    assert reader.wrong(late=MOMENTS) == 1
    assert does(reader, TOUCH) == OFF


# --- when there is nothing to be about ------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", KINDS)
def test_a_tick_it_decided_nothing_on_is_no_moment(kind):
    reader = born_off(KINDS[kind])
    assert reader.correct(ON, late=MOMENTS) == reader.wrong(late=MOMENTS) == 0      # it has not run
    senses(reader, None, None)
    assert reader.decision == NO_DECISION
    assert reader.correct(ON, late=MOMENTS) == reader.wrong(late=MOMENTS) == 0
    told = senses(born_off(KINDS[kind]), TOUCH)
    senses(reader, TOUCH, None, None)
    assert reader.correct(ON) == 0                                                  # the last decision was none
    reader.correct(ON, late=MOMENTS), told.correct(ON)
    assert same_readout(reader, told)


@pytest.mark.parametrize("kind", KINDS)
def test_a_reach_beyond_what_it_keeps_is_refused_and_changes_nothing(kind):
    reader = senses(born_off(KINDS[kind]), TOUCH)
    before = reader.readout
    for call in (lambda: reader.correct(ON, late=MOMENTS + 1), lambda: reader.wrong(late=MOMENTS + 1)):
        with pytest.raises(ValueError, match="N3_ERR_ARGUMENT"):
            call()
    assert np.array_equal(before.weights, reader.readout.weights) and np.array_equal(before.bias, reader.readout.bias)


# --- the bundle and its memory --------------------------------------------------------------------------------------

def test_a_reader_reads_back_with_its_moments_and_without_them_is_the_bytes_it_was():
    parts = fed_parts([16], [0], Learning(step=64, moments=255))
    assert reader_from_bundle(reader_to_bundle(parts)).learning == parts.learning
    without = reader_to_bundle(replace(parts, learning=Learning(step=64)))
    assert without[-2:] == b"\0\0" and len(without) == len(reader_to_bundle(parts))


@pytest.mark.parametrize("bad", [dict(moments=-1), dict(moments=256), dict(rebase_shift=4, kind=ACTS, moments=1)])
def test_moments_out_of_range_or_for_a_reader_that_acts_are_refused(bad):
    with pytest.raises(ValueError, match="moments"):
        Learning(**bad)


def test_a_reader_that_acts_with_moments_is_refused_by_the_runtime():
    parts = acting_parts()
    data = bytearray(reader_to_bundle(parts))
    data[data.index(_write_learning(parts.learning)) + 6] = 1
    with pytest.raises(ValueError):
        read_bundle(bytes(data))
    with pytest.raises(ValueError, match="N3_ERR_BUNDLE"):
        Reader(bytes(data))


# --- a project ------------------------------------------------------------------------------------------------------

PADS = Path(__file__).resolve().parent / "outside" / "project"
BUTTON = '[[feedback]]\noutput = "lamp"\nfrom = "button"\n'
SAYS_ON = '[[feedback]]\noutput = "lamp"\nfrom = "says-on"\nclass = "on"\n'
SAYS_OFF = '[[feedback]]\noutput = "lamp"\nfrom = "says-off"\nclass = "off"\n'


def pads(tmp_path, *feedback):
    """The pads and the lamp of a project outside n³ (outside/project), told by these sources."""
    folder = tmp_path / f"pads-{len(list(tmp_path.iterdir()))}"
    shutil.copytree(PADS, folder)
    path = folder / "n3.toml"
    path.write_text(path.read_text().replace(BUTTON, "\n".join(feedback)))
    return path


class Lamp:
    def __init__(self, bundle):
        self.loop, self.pressed = DeviceLoop(bundle), (0, 0, 0, 0)
        self.loop.frame("pads", lambda: bytes(self.pressed))

    def lives(self, ticks, *pressed):
        self.pressed = pressed or (0, 0, 0, 0)
        for _ in range(ticks):
            tick = self.loop.tick()
        return tick.decisions[0]

    def told(self, source):
        """What the word changed, if anything."""
        self.loop.press(self.loop.feedback(source))
        return self.loop.tick().learnt


def test_a_lamp_told_a_second_after_a_tap_learns_as_one_told_during_it(tmp_path):
    def taught(says, silence):
        (build,) = build_project(pads(tmp_path, says))
        lamp = Lamp(build.device_bundle())
        lamp.lives(20)
        lamp.lives(3, 200, 0, 0, 0)
        if silence:
            lamp.lives(silence)
        assert lamp.told("says-on") == ("says-on",)
        return lamp.loop.snapshot("copy")[16:-32]         # the readout, between what names the bundle and the digest (16i)
    during, after = taught(SAYS_ON, 0), taught(SAYS_ON + "delay_s = 2\n", 10)
    assert during == after


def test_a_late_source_and_one_on_time_beside_it_are_each_taken_as_they_are(tmp_path):
    (build,) = build_project(pads(tmp_path, SAYS_ON + "delay_s = 2\n", SAYS_OFF))
    lamp = Lamp(build.device_bundle())
    for _ in range(4):
        lamp.lives(30)
        if lamp.lives(3, 200, 0, 0, 0) != ON:
            lamp.lives(10)
            lamp.told("says-on")                                  # about the tap, a second ago
        if lamp.lives(30) != OFF:
            lamp.told("says-off")                                 # about now
    assert lamp.lives(3, 200, 0, 0, 0) == ON and lamp.lives(30) == OFF


def test_a_word_after_a_restart_is_not_about_what_came_before_it(tmp_path):
    (build,) = build_project(pads(tmp_path, SAYS_ON + "delay_s = 2\n"))
    first, second = Lamp(build.device_bundle()), Lamp(build.device_bundle())
    first.lives(3, 200, 0, 0, 0)
    second.loop.load(first.loop.snapshot())
    assert second.told("says-on") == () and first.told("says-on") == ("says-on",)


@pytest.mark.parametrize("delay_s, tick_ms, ticks", [(2, 100, 20), (0.3, 100, 3), (1.1, 100, 11), (0.25, 100, 3), (0.05, 100, 1),
                                                     (0, 100, 0), (2.55, 10, 255)])
def test_the_delay_is_whole_ticks_and_never_shorter_than_stated(delay_s, tick_ms, ticks):
    assert derive.late_ticks(delay_s, tick_ms / 1000) == ticks


def test_a_reader_keeps_what_its_latest_source_reaches(tmp_path):
    (build,) = build_project(pads(tmp_path, SAYS_ON + "delay_s = 2\n", SAYS_OFF + "delay_s = 0.5\n", BUTTON))
    bundle = read_device_bundle(build.device_bundle())
    assert bundle.feedback == (DeviceFeedback("says-on", 0, 1, "press", 20), DeviceFeedback("says-off", 0, 0, "press", 5),
                               DeviceFeedback("button", 0, None, "press", 0))
    assert read_bundle(bundle.parts[-1].bundle).learning.moments == 20


def test_a_project_that_states_no_delay_builds_as_before(tmp_path):
    (stated,), (unstated,) = (build_project(pads(tmp_path, BUTTON + extra)) for extra in ("delay_s = 0\n", ""))
    assert stated.device_bundle() == unstated.device_bundle()


def test_a_delay_too_long_to_keep_is_refused_by_name(tmp_path):
    with pytest.raises(ValueError, match=r"feedback\.says-on\.delay_s.*25\.5"):
        build_project(pads(tmp_path, SAYS_ON + "delay_s = 26\n"))


@pytest.mark.parametrize("stated", ["delay_s = -1", 'delay_s = "2"', "delay_s = true"])
def test_a_delay_is_a_number_of_seconds(tmp_path, stated):
    with pytest.raises(ValueError, match=r"feedback\.says-on\.delay_s"):
        load(pads(tmp_path, SAYS_ON + stated + "\n"))


@pytest.mark.parametrize("kind", ["target", "side"])
def test_a_target_or_a_side_is_never_late(kind):
    with pytest.raises(ValueError, match="delay_s is for a press"):
        parse(ROBOT.replace(f'kind = "{kind}"', f'kind = "{kind}"\ndelay_s = 1'))


def test_a_source_later_than_its_reader_keeps_is_refused(tmp_path):
    (build,) = build_project(pads(tmp_path, SAYS_ON + "delay_s = 2\n"))
    device = read_device_bundle(build.device_bundle())
    later = write_device_bundle(replace(device, feedback=(device.feedback[0]._replace(late=21),)))
    with pytest.raises(ValueError, match="21"):
        read_device_bundle(later)                                 # and in C: test_device.c
