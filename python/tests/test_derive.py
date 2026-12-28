"""spec/defaults.md, "Deriving settings": the alarm's window and hold from a deployment's reaction time."""
import pytest

from n3e.alarm import AlarmParams
from n3e.deployment import NotStated, parse
from n3e.derive import (HOLD_MIN, STUCK_TICKS_MAX, WINDOW_MIN, Stuck, alarm_for_deployment, alarm_for_reaction,
                       commissioning_nights, day_ticks, look_s, look_ticks, reader_learning, rebase_shift, send_theta,
                       stuck_for_input, stuck_ticks, tick_s, window_ticks, window2_ticks)

FITTED = AlarmParams(window=20, hold=10, k_sd=3, calibrate=100)


def test_enough_values_keep_the_fitted_rule():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=1.5, reaction_s=25)      # 37 values
    assert params == FITTED and reaction == pytest.approx(30 / 1.5)


def test_fewer_values_scale_window_and_hold_down_together():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=0.5, reaction_s=30)      # 15 values
    assert (params.window, params.hold) == (10, 5) and reaction == pytest.approx(15 / 0.5)
    assert (params.k_sd, params.calibrate, params.shift) == (3, 100, 0)                 # the rest stays


def test_the_floors_hold_and_the_reaction_says_what_is_possible():
    params, reaction = alarm_for_reaction(FITTED, rate_per_s=0.25, reaction_s=20)     # 5 values: below the floors
    assert (params.window, params.hold) == (WINDOW_MIN, HOLD_MIN)
    assert reaction == pytest.approx((WINDOW_MIN + HOLD_MIN) / 0.25) and reaction > 20


@pytest.mark.parametrize("rate, reaction", [(0, 10), (1, 0), (-1, 10)])
def test_rates_and_reactions_are_positive(rate, reaction):
    with pytest.raises(ValueError):
        alarm_for_reaction(FITTED, rate, reaction)


DEPLOYMENT = """
project = "example"
format = 0
[needs]
reaction_s = 30
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300
[[inputs]]
name = "camera"
kind = "camera"
range = [0, 255]
[[devices]]
name = "board"
inputs = ["light", "camera"]
tick_ms = 100
"""
TWO_TICKS = DEPLOYMENT.replace('["light", "camera"]', '["light"]') + """
[[devices]]
name = "eye"
inputs = ["camera"]
tick_ms = 250
"""


def the_device(text):
    device, = parse(text).devices
    return device


def test_the_tick_is_the_projects():
    assert tick_s(the_device(DEPLOYMENT)) == pytest.approx(0.1)
    with pytest.raises(NotStated, match=r"devices\.board\.tick_ms"):
        tick_s(the_device(DEPLOYMENT.replace("tick_ms = 100", "")))


def test_what_is_counted_for_an_input_is_counted_in_the_ticks_of_the_device_that_senses_it():
    """Half a second is five ticks of 100 ms, and two of 250 ms."""
    d = parse(TWO_TICKS.replace('kind = "camera"\n', 'kind = "camera"\nevery_ms = 500\n')
              .replace("rest = [0, 5]\n", "rest = [0, 5]\nevery_ms = 500\n"))
    assert (look_ticks(d, "light"), look_ticks(d, "camera")) == (5, 2)
    assert look_s(d, "light") == look_s(d, "camera") == pytest.approx(0.5)
    assert [day_ticks(device) for device in d.devices] == [864_000, 345_600]


def test_a_project_that_states_no_device_has_no_tick():
    with pytest.raises(NotStated, match="devices.*light"):
        look_s(parse(DEPLOYMENT.split("[[devices]]")[0]), "light")


def test_the_alarm_follows_the_stated_reaction_and_needs_it():
    d = parse(DEPLOYMENT)
    assert alarm_for_deployment(FITTED, 0.5, d) == alarm_for_reaction(FITTED, 0.5, 30)
    with pytest.raises(NotStated, match=r"needs\.reaction_s"):
        alarm_for_deployment(FITTED, 0.5, parse(DEPLOYMENT.replace("reaction_s = 30", "")))


def test_stuck_after_seconds_is_whole_ticks_never_sooner():
    assert stuck_ticks(300, 0.1) == 3000
    assert stuck_ticks(0.25, 0.1) == 3
    assert stuck_ticks(0.05, 0.1) == 1


@pytest.mark.parametrize("seconds, tick", [(0, 0.1), (300, 0), (STUCK_TICKS_MAX * 0.1 + 1, 0.1)])
def test_stuck_ticks_must_be_positive_and_fit(seconds, tick):
    with pytest.raises(ValueError):
        stuck_ticks(seconds, tick)


def test_an_inputs_stuck_rule_comes_in_ticks_and_in_the_views_input_bytes():
    d = parse(DEPLOYMENT)
    to_byte = lambda reading: reading * 255 // 4095              # how the view encodes this sensor's readings
    assert stuck_for_input(d, "light", to_byte) == Stuck(ticks=3000, rest=(0, 0))
    assert stuck_for_input(parse(DEPLOYMENT.replace("rest = [0, 5]", "rest = [0, 400]")), "light", to_byte) == \
        Stuck(ticks=3000, rest=(0, 24))


def test_an_input_that_states_no_stuck_time_or_rest_says_so():
    d = parse(DEPLOYMENT)
    with pytest.raises(NotStated, match=r"inputs\.camera\.stuck_after_s"):
        stuck_for_input(d, "camera", lambda v: v)
    no_rest = parse(DEPLOYMENT.replace("rest = [0, 5]", ""))
    assert stuck_for_input(no_rest, "light", lambda v: v).rest is None


BOUNDARY = """
project = "light-habit"
format = 0

[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]

[[outputs]]
name = "led-1"
classes = ["off", "on"]

[[devices]]
name = "board-a"
inputs = ["light"]
outputs = ["led-1"]
kept_bytes = 131072
"""


def test_a_reader_learns_from_examples_where_its_device_keeps_bytes_across_nights():
    assert reader_learning(parse(BOUNDARY), "led-1") == "examples"


def test_a_reader_learns_from_corrections_alone_where_its_device_keeps_nothing():
    assert reader_learning(parse(BOUNDARY.replace("kept_bytes = 131072", "kept_bytes = 0")), "led-1") == "steps"


def test_how_a_reader_learns_needs_what_its_device_keeps():
    with pytest.raises(NotStated, match=r"devices\.board-a\.kept_bytes.*reader"):
        reader_learning(parse(BOUNDARY.replace("kept_bytes = 131072\n", "")), "led-1")
    with pytest.raises(NotStated, match=r"devices.*reader"):
        reader_learning(parse(BOUNDARY.split("[[devices]]")[0]), "led-1")


def with_rebase(seconds, tick_ms=100):
    return parse((BOUNDARY + f"tick_ms = {tick_ms}\n")
                 .replace('classes = ["off", "on"]', f'classes = ["off", "on"]\nrebase_s = {seconds}'))


@pytest.mark.parametrize("seconds, shift", [(25.6, 8), (20, 8), (30, 8), (40, 9), (0.2, 1), (6553.6, 16), (0, 0)])
def test_the_rebase_shift_makes_the_statistics_time_constant_about_the_stated_time(seconds, shift):
    """2^r ticks of 0.1 s: 25.6 s is 256 ticks, shift 8; log2 rounds to the nearest shift."""
    assert rebase_shift(with_rebase(seconds), "led-1") == shift


@pytest.mark.parametrize("seconds", [0.1, 0.14, 10000])
def test_a_rebase_time_the_bundle_cannot_hold_is_refused(seconds):
    with pytest.raises(ValueError, match="rebase_s"):
        rebase_shift(with_rebase(seconds), "led-1")


def test_the_rebase_shift_needs_the_stated_time_and_the_tick():
    with pytest.raises(NotStated, match=r"outputs\.led-1\.rebase_s"):
        rebase_shift(parse(BOUNDARY + "tick_ms = 100\n"), "led-1")
    with pytest.raises(NotStated, match="tick_ms"):
        rebase_shift(parse(BOUNDARY.replace('classes = ["off", "on"]', 'classes = ["off", "on"]\nrebase_s = 60')),
                     "led-1")


# --- health (arithmetic.md, 16g) ------------------------------------------------------------------------------------

def test_a_devices_day_is_a_day_of_its_ticks():
    assert day_ticks(the_device(DEPLOYMENT)) == 864_000
    assert day_ticks(the_device(DEPLOYMENT.replace("tick_ms = 100", "tick_ms = 7"))) == 12_342_857


def test_commissioning_covers_the_nights_within_the_stated_time_and_at_least_one():
    assert commissioning_nights(parse(DEPLOYMENT + "[health]\ncommissioning_s = 604800\n")) == 7
    assert commissioning_nights(parse(DEPLOYMENT + "[health]\ncommissioning_s = 90000\n")) == 2
    assert commissioning_nights(parse(DEPLOYMENT + "[health]\ncommissioning_s = 3600\n")) == 1


def test_commissioning_needs_its_stated_time():
    with pytest.raises(NotStated, match=r"health\.commissioning_s.*baseline"):
        commissioning_nights(parse(DEPLOYMENT))


# --- derived window memory (decision 54, general across fronts) ------------------------------------------------

def test_derived_windows_follow_the_reaction_window():
    assert window_ticks(30, 0.1) == 300
    assert window_ticks(60, 0.1) == 600
    assert window2_ticks(30, 0.1) == (300, 50)


@pytest.mark.parametrize("reaction, tick", [(0, 0.1), (30, 0), (-1, 0.1)])
def test_derived_window_needs_a_positive_window_and_tick(reaction, tick):
    with pytest.raises(ValueError):
        window_ticks(reaction, tick)


def test_a_lone_device_sends_every_change_of_its_codes():
    """θ saves the radio (spec/defaults.md, send threshold); a deployment of one device has none to save, and a
    threshold there leaves its readers holding a value sent mid-change (decision 55)."""
    from n3e.policy import DEFAULT_THETA
    assert send_theta(parse(BOUNDARY)) == 0
    from dataclasses import replace
    one = parse(BOUNDARY)
    assert send_theta(replace(one, devices=one.devices * 2)) == DEFAULT_THETA
