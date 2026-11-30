"""Bundles from a project's deployment file (spec/deployment.md, "Derived settings"): the project gives its fronts,
their experience, its encoding of a reading and the step its readers take; n³ derives the rest. A node has no head
(bundle.md, 5): the readers of its codes decide.

  node_parts     a node's parts for one stated input: codes and calibration on its experience, the stuck rule and
                 rhythm from the file, the alarm from the reaction time (or one the builder chose knowingly)
  reader_parts   a reader's parts for one stated output: an empty readout over the nodes it hears, learning from
                 corrections on its mistakes, rebased as the file says
"""
from dataclasses import replace

import numpy as np

from n3 import derive
from n3.alarm import AlarmParams
from n3.calibration import table_of
from n3.deployment import NotStated
from n3.message import SENDER_NODE
from n3.node import assemble_node
from n3.policy import DEFAULT_HEARTBEAT_TICKS, ResolverPolicy
from n3.reader import Learning
from n3.receiver import Receiver, SenderTable
from n3.resolver import ResolverParts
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
                          period_tenths=_period_tenths(tick), alarm=alarm or AlarmParams(),
                          stuck=stuck)
    if alarm is not None:
        return parts
    runtime = NodeRuntime(parts)
    rate = sum(runtime.step(x).sent == SENT_PORTS for x in experience_u8) / (len(experience_u8) * tick)
    derived, _ = derive.alarm_for_deployment(AlarmParams(), rate, deployment)
    return replace(parts, alarms=tuple(replace(derived, shift=a.shift, levels=a.levels) for a in parts.alarms))


def reader_parts(deployment, output_name, nodes, sender_id, *, step):
    """`nodes`: the parts of the nodes it hears, each a group of its own in this order; `step`: in 1/256 of the error
    a correction removes, the project's. NotStated when nothing corrects the output; natural, where its device keeps
    bytes for it, is not built yet."""
    output = deployment.output(output_name)
    if derive.reader_learning(deployment, output_name) == "natural":
        raise NotImplementedError(f"{output_name}'s device keeps bytes for the natural reader, which is not built yet")
    if not any(fb.output == output_name for fb in deployment.feedback):
        raise NotStated(f"feedback for {output_name}", "its reader's learning")
    learning = Learning(derive.rebase_shift(deployment, output_name), step)
    senders = tuple(SenderTable(n.policy.sender_id, group, *table_of(n.calibration)) for group, n in enumerate(nodes))
    features, classes = sum(len(t.gain) for t in senders), len(output.classes)
    receiver = Receiver(senders, np.zeros((features, classes), np.int8), np.zeros(classes, np.int32))
    task = deployment.outputs.index(output) + 1
    policy = ResolverPolicy(sender_id, task, DEFAULT_HEARTBEAT_TICKS, _period_tenths(derive.tick_s(deployment)))
    return ResolverParts(receiver, policy, learning)


def _period_tenths(tick):
    """The heartbeat period on the card, in tenths of a second."""
    return round(DEFAULT_HEARTBEAT_TICKS * tick * 10)
