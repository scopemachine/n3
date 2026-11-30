"""spec/deployment.md, "Derived settings": a node's bundle built from a project's deployment file."""
import pytest

from n3.alarm import AlarmParams
from n3.build import node_parts
from n3.deployment import NotStated, parse
from n3.derive import alarm_for_reaction
from n3.front import make_front
from n3.node import build_node
from n3.plugins import leaky_bank
from n3.runtime import NO_CLASS, NodeRuntime, from_bundle, to_bundle
from tests.helpers import light

DEPLOYMENT = """
project = "example"
format = 0
plugins = ["leaky-bank"]
[board]
target = "esp32s3"
tick_ms = 100
[[inputs]]
name = "light"
kind = "photoresistor"
range = [0, 4095]
rest = [0, 5]
stuck_after_s = 300
[[outputs]]
name = "led"
classes = ["off", "on"]
"""


def to_input(reading):
    return reading * 255 // 4095


def light_node():
    bank = make_front(leaky_bank.LEAKY_BANK, leaky_bank.probe_bank(0.1))
    experience = light(1500, seed=11)
    return build_node(bank, leaky_bank.port_segments(bank), experience), experience


def test_a_node_needs_the_reaction_time_or_an_alarm_chosen_knowingly():
    node, experience = light_node()
    with pytest.raises(NotStated, match="reaction_s"):
        node_parts(parse(DEPLOYMENT), "light", node, experience, to_input, sender_id=4)


def test_the_node_has_no_head_and_takes_its_stuck_rule_and_rhythm_from_the_file():
    node, experience = light_node()
    parts = node_parts(parse(DEPLOYMENT), "light", node, experience, to_input, sender_id=4, alarm=AlarmParams())
    assert parts.head is None and parts.canaries is None and parts.shadow is None and parts.peers is None
    policy = parts.policy
    assert (policy.sender_id, policy.stuck_ticks, policy.rest_low, policy.rest_high) == (4, 3000, 0, 0)  # 300 s of 0.1 s
    assert policy.period_tenths == round(policy.heartbeat_ticks * 0.1 * 10)                             # the card's period
    runtime = NodeRuntime(from_bundle(to_bundle(parts)))
    assert {runtime.step(x).cls for x in light(50, seed=12)} == {NO_CLASS}


def test_a_stated_reaction_time_sets_the_alarms_window_and_hold():
    node, experience = light_node()
    stated = parse(DEPLOYMENT + "[needs]\nreaction_s = 30\n")
    parts = node_parts(stated, "light", node, experience, to_input, sender_id=4)
    chosen = node_parts(parse(DEPLOYMENT), "light", node, experience, to_input, sender_id=4, alarm=AlarmParams())
    runtime = NodeRuntime(chosen)
    sends = sum(runtime.step(x).sent > 0 for x in experience)
    expected, _ = alarm_for_reaction(AlarmParams(), sends / (len(experience) * 0.1), 30)
    assert all((a.window, a.hold, a.k_sd, a.calibrate) == (expected.window, expected.hold, expected.k_sd,
                                                          expected.calibrate) for a in parts.alarms)
    assert [a.shift for a in parts.alarms] == [a.shift for a in chosen.alarms]          # each score keeps its scale


def test_the_input_must_be_stated():
    node, experience = light_node()
    with pytest.raises(KeyError, match="sound"):
        node_parts(parse(DEPLOYMENT), "sound", node, experience, to_input, sender_id=4, alarm=AlarmParams())
