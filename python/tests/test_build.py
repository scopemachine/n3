"""spec/deployment.md, "Derived settings": a view's bundle and its readers' built from a project's deployment file."""
from dataclasses import replace

import numpy as np
import pytest

from n3e.alarm import AlarmParams
from n3e.build import health_settings, view_parts, reader_parts
from n3e.runtime import Device
from n3e.calibration import read_floored, table_of
from n3e.deployment import NotStated, parse
from n3e.derive import alarm_for_reaction
from n3e.view import build_view
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e.policy import DEFAULT_HEARTBEAT_TICKS
from n3e.reader import EXAMPLES, STEPS, Learning
from n3e.runtime import NO_DECISION, SENT_NOTHING, SENT_PORTS
from n3e.parts import reader_from_bundle as reader_from_bundle
from n3e.parts import reader_to_bundle as reader_to_bundle
from tests.helpers import PROBE_BANK, light, on_runtime

DEPLOYMENT = """
project = "example"
format = 0
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300
[[outputs]]
name = "led"
classes = ["off", "on"]
[[devices]]
name = "board"
inputs = ["light"]
outputs = ["led"]
tick_ms = 100
kept_bytes = 0
"""


def to_input(reading):
    return reading * 255 // 4095


def light_view():
    bank, segments = leaky_bank_front(*PROBE_BANK)
    experience = light(1500, seed=11)
    return build_view(bank, segments, experience), experience


def test_a_view_needs_the_reaction_time_or_an_alarm_chosen_knowingly():
    view, experience = light_view()
    with pytest.raises(NotStated, match="reaction_s"):
        view_parts(parse(DEPLOYMENT), "light", view, experience, to_input, sender_id=4)


def test_the_view_takes_its_stuck_rule_and_rhythm_from_the_file():
    view, experience = light_view()
    parts = view_parts(parse(DEPLOYMENT), "light", view, experience, to_input, sender_id=4, alarm=AlarmParams())
    assert parts.peers is None
    policy = parts.policy
    assert (policy.sender_id, policy.stuck_ticks, policy.rest_low, policy.rest_high) == (4, 3000, 0, 0)  # 300 s of 0.1 s
    assert policy.period_tenths == round(policy.heartbeat_ticks * 0.1 * 10)                             # the card's period
    runtime = on_runtime(parts)
    assert runtime.step(light(1, seed=12)[0]).sent == SENT_PORTS and runtime.step(light(1, seed=12)[0]).sent == SENT_NOTHING


def test_a_stated_reaction_time_sets_the_alarms_window_and_hold():
    view, experience = light_view()
    stated = parse(DEPLOYMENT + "[needs]\nreaction_s = 30\n")
    parts = view_parts(stated, "light", view, experience, to_input, sender_id=4)
    chosen = view_parts(parse(DEPLOYMENT), "light", view, experience, to_input, sender_id=4, alarm=AlarmParams())
    runtime = on_runtime(chosen)
    sends = sum(runtime.step(x).sent > 0 for x in experience)
    expected, _ = alarm_for_reaction(AlarmParams(), sends / (len(experience) * 0.1), 30)
    assert all((a.window, a.hold, a.k_sd, a.calibrate) == (expected.window, expected.hold, expected.k_sd,
                                                          expected.calibrate) for a in parts.alarms)
    assert [a.shift for a in parts.alarms] == [a.shift for a in chosen.alarms]          # each score keeps its scale


def test_the_input_must_be_stated():
    view, experience = light_view()
    with pytest.raises(KeyError, match="sound"):
        view_parts(parse(DEPLOYMENT), "sound", view, experience, to_input, sender_id=4, alarm=AlarmParams())


# --- the readers ----------------------------------------------------------------------------------------------------

READERS = (DEPLOYMENT.replace('classes = ["off", "on"]\n', 'classes = ["off", "on"]\nrebase_s = 25.6\n')
           .replace('outputs = ["led"]', 'outputs = ["led", "fan"]')) + """
[[outputs]]
name = "fan"
classes = ["off", "on"]
rebase_s = 0
[[feedback]]
output = "led"
from = "button"
"""


def built_view(sender_id=4):
    view, experience = light_view()
    return view_parts(parse(DEPLOYMENT), "light", view, experience, to_input, sender_id, alarm=AlarmParams())


def test_a_reader_reads_its_views_codes_from_an_empty_readout_and_learns_by_the_files_rule():
    view = built_view()
    parts = reader_parts(parse(READERS), "led", [view], sender_id=21)
    table, = parts.receiver.senders
    gain, offset = table_of(read_floored(view.calibration))                   # decision 94
    assert (table.sender_id, table.group) == (4, 0) and (table.gain == gain).all() and (table.offset == offset).all()
    assert parts.receiver.weights.shape == (len(gain), 2) and not parts.receiver.weights.any()
    assert not parts.receiver.bias.any()
    assert parts.learning == Learning(rebase_shift=8)                    # 25.6 s of 0.1 s ticks: 2^8
    policy = parts.policy
    assert (policy.sender_id, policy.task, policy.heartbeat_ticks) == (21, 1, DEFAULT_HEARTBEAT_TICKS)
    assert policy.period_tenths == round(DEFAULT_HEARTBEAT_TICKS * 0.1 * 10)
    assert reader_from_bundle(reader_to_bundle(parts)).learning == parts.learning


def test_each_view_it_hears_is_a_group_of_its_own_and_its_task_is_its_outputs_place():
    first, second = built_view(4), built_view(5)
    parts = reader_parts(parse(READERS.replace('output = "led"', 'output = "fan"')), "fan", [first, second],
                         sender_id=22)
    assert [(t.sender_id, t.group) for t in parts.receiver.senders] == [(4, 0), (5, 1)]
    assert parts.receiver.weights.shape == (2 * len(table_of(first.calibration)[0]), 2)
    assert parts.policy.task == 2 and parts.learning == Learning(rebase_shift=0)


@pytest.mark.parametrize("change, error, message", [
    (('output = "led"', 'output = "fan"'), NotStated, "feedback"),            # nothing corrects it: it cannot learn
    (("rebase_s = 25.6\n", ""), NotStated, "rebase_s"),
])
def test_a_reader_is_refused_what_it_cannot_learn_by(change, error, message):
    with pytest.raises(error, match=message):
        reader_parts(parse(READERS.replace(*change)), "led", [built_view()], sender_id=21)


def test_a_reader_of_more_features_than_a_reader_reads_is_refused_with_both_counts():
    view = built_view()
    units = len(table_of(view.calibration)[0])
    many = [replace(view, policy=replace(view.policy, sender_id=k)) for k in range(4, 5 + 4096 // units)]
    with pytest.raises(ValueError, match=f"{len(many) * units} features.*at most 4096"):
        reader_parts(parse(READERS), "led", many, sender_id=3)


def test_a_reader_of_examples_of_too_many_features_is_told_of_the_reader_of_steps():
    view = built_view()
    units = len(table_of(view.calibration)[0])
    many = [replace(view, policy=replace(view.policy, sender_id=k)) for k in range(4, 5 + 128 // units)]
    with pytest.raises(ValueError, match=f"{len(many) * units} features.*at most 128.*learns = .steps."):
        reader_parts(parse(READERS), "led", many, sender_id=3, learning=Learning.examples(8))


def test_a_reader_of_examples_is_refused_on_a_device_that_keeps_no_bytes():
    with pytest.raises(ValueError, match="kept_bytes is 0"):
        reader_parts(parse(READERS), "led", [built_view()], sender_id=21, learning=Learning.examples(8))


def test_a_device_that_keeps_bytes_gets_a_reader_of_examples_that_takes_no_step():
    view = built_view()
    deployment = parse(READERS.replace("kept_bytes = 0", "kept_bytes = 65536"))
    parts = reader_parts(deployment, "led", [view], sender_id=21)
    assert parts.learning == Learning.examples(rebase_shift=8)
    assert reader_from_bundle(reader_to_bundle(parts)).learning == parts.learning


def test_an_output_that_states_how_it_learns_does_so_whatever_its_device_keeps():
    kept = READERS.replace("kept_bytes = 0", "kept_bytes = 65536")
    stated = lambda text, how: parse(text.replace('name = "led"', f'name = "led"\nlearns = "{how}"'))   # noqa: E731
    assert reader_parts(stated(kept, "steps"), "led", [built_view()], sender_id=21).learning.kind == STEPS
    assert reader_parts(stated(kept, "examples"), "led", [built_view()], sender_id=21).learning.kind == EXAMPLES
    with pytest.raises(ValueError, match="kept_bytes is 0"):
        reader_parts(stated(READERS, "examples"), "led", [built_view()], sender_id=21)


def test_a_reader_of_examples_with_a_starting_readout_is_refused_since_its_first_press_would_drop_it():
    view = built_view()
    kept = parse(READERS.replace("kept_bytes = 0", "kept_bytes = 65536"))
    features = len(table_of(view.calibration)[0])
    born = np.ones((features, 2), np.int8), np.zeros(2, np.int32)
    with pytest.raises(ValueError, match="drop it"):
        reader_parts(kept, "led", [view], sender_id=21, readout=born)
    empty = np.zeros((features, 2), np.int8), np.zeros(2, np.int32)
    assert reader_parts(kept, "led", [view], sender_id=21, readout=empty).learning.kind == EXAMPLES


def test_a_born_readout_is_what_the_reader_starts_with_or_is_refused():
    """A lesson pushes as far as a bias of 256 does (arithmetic.md, 16e: T), and the runtime keeps no more: past it a
    reader would start with less than its type gave."""
    view = built_view()
    weights = np.zeros((len(view.calibration.mean), 2), np.int8)
    weights[0] = (-128, 127)

    def born(*bias):
        return on_runtime(reader_parts(parse(READERS), "led", [view], sender_id=21,
                                       readout=(weights, np.array(bias)))).readout
    most, half = born(256, -256), born(128, -128)
    assert (most.bias == 2 * half.bias).all() and (most.weights[0] * 256 == most.bias[0] * weights[0]).all()
    for bias in ((257, 0), (0, -257)):
        with pytest.raises(ValueError, match="led.*bias.*-256 to 256"):
            born(*bias)


def test_a_reader_built_so_learns_on_when_dim_from_presses_on_its_views_device():
    """Not rebased (the level itself is what the LED answers), a full step: presses when it is wrong, at most one
    tick in ten; it follows within a few."""
    view = built_view()
    deployment = parse(READERS.replace("rebase_s = 25.6", "rebase_s = 0"))
    reader = on_runtime(reader_parts(deployment, "led", [view], sender_id=21))
    device = Device(40, views=[on_runtime(view)], readers=[reader])
    stream, rng, decisions, presses = light(1600, seed=21), np.random.default_rng(0), [], 0
    wish = (stream[:, 0, 0] < 120).astype(int)
    for t, x in enumerate(stream):
        if t and reader.decision not in (NO_DECISION, wish[t - 1]) and rng.random() < 0.1:
            presses += reader.wrong()
        device.step({view.policy.sender_id: x})
        decisions.append(reader.decision)
    late = np.array(decisions[800:]) == wish[800:]
    assert presses <= 20 and late.mean() > 0.95, (presses, late.mean())


# --- health (arithmetic.md, 16g) ------------------------------------------------------------------------------------

HEALTH = READERS.replace('inputs = ["light"]\n', 'inputs = ["light", "window"]\n') + """
[[inputs]]
name = "window"
kind = "photoresistor"
range = [0, 4095]
[health]
commissioning_s = 172800
"""


def test_a_devices_health_names_each_views_input_and_takes_its_day_and_commissioning_from_the_file():
    settings = health_settings(parse(HEALTH), [(4, "light"), (5, "light"), (6, "window")])
    assert settings.inputs == {4: "light", 5: "light", 6: "window"}
    assert (settings.day_ticks, settings.commissioning_nights) == (864_000, 2)
    short = health_settings(parse(HEALTH), [(4, "light")], day_ticks=2400)       # a simulation's day
    assert (short.day_ticks, short.commissioning_nights) == (2400, 2)


def test_a_devices_views_read_inputs_of_one_device():
    with pytest.raises(KeyError, match="nothing"):
        health_settings(parse(HEALTH), [(4, "nothing")])
    elsewhere = HEALTH + '[[inputs]]\nname = "door"\nkind = "switch"\nrange = [0, 1]\n[[devices]]\nname = "other"\ninputs = ["door"]\n'
    with pytest.raises(ValueError, match="one device"):
        health_settings(parse(elsewhere), [(4, "light"), (5, "door")])


def test_health_needs_the_commissioning_time():
    with pytest.raises(NotStated, match="commissioning_s"):
        health_settings(parse(HEALTH.replace("commissioning_s = 172800\n", "")), [(4, "light")])


def test_health_mute_is_none_night_or_day_from_the_file():
    assert health_settings(parse(HEALTH), [(4, "light")]).mute == 0
    night = health_settings(parse(HEALTH.replace("commissioning_s = 172800\n", 'commissioning_s = 172800\nmute = "night"\n')),
                            [(4, "light")])
    day = health_settings(parse(HEALTH.replace("commissioning_s = 172800\n", 'commissioning_s = 172800\nmute = "day"\n')),
                          [(4, "light")])
    assert night.mute == 1 and day.mute == 2
    assert (night.inputs, night.day_ticks, night.commissioning_nights) == ({4: "light"}, 864_000, 2)
