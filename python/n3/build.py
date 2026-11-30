"""A node's bundle from a project's deployment file (spec/deployment.md, "Derived settings"): the project gives its
front, its experience and its encoding of a reading; n³ derives the rest. The node has no head (bundle.md, 5): the
readers of its codes decide.

  node_parts   a node's parts for one stated input: codes and calibration on its experience, the stuck rule and rhythm
               from the file, the alarm from the reaction time (or one the builder chose knowingly)
"""
from dataclasses import replace

from n3 import derive
from n3.alarm import AlarmParams
from n3.message import SENDER_NODE
from n3.node import assemble_node
from n3.policy import DEFAULT_HEARTBEAT_TICKS
from n3.runtime import SENT_PORTS, NodeRuntime


def node_parts(deployment, input_name, node, experience_u8, to_input, sender_id, *, alarm=None,
               node_type=SENDER_NODE):
    """`node`: the front calibrated on `experience_u8` (n3.node.build_node, with its plug-in's segments); `to_input`: the
    project's encoding of one reading of the input into the front's input bytes. With `alarm` None, the alarm's window
    and hold come from needs.reaction_s and the rate the node sends at on its experience (NotStated when not stated)."""
    deployment.input(input_name)
    tick = derive.tick_s(deployment)
    stuck = derive.stuck_for_input(deployment, input_name, to_input)
    parts = assemble_node(node, experience_u8, None, sender_id, node_type, heartbeat_ticks=DEFAULT_HEARTBEAT_TICKS,
                          period_tenths=round(DEFAULT_HEARTBEAT_TICKS * tick * 10), alarm=alarm or AlarmParams(),
                          stuck=stuck)
    if alarm is not None:
        return parts
    runtime = NodeRuntime(parts)
    rate = sum(runtime.step(x).sent == SENT_PORTS for x in experience_u8) / (len(experience_u8) * tick)
    derived, _ = derive.alarm_for_deployment(AlarmParams(), rate, deployment)
    return replace(parts, alarms=tuple(replace(derived, shift=a.shift, levels=a.levels) for a in parts.alarms))
