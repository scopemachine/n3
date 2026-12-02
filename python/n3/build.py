"""Bundles from a project's deployment file (spec/deployment.md, "Derived settings"): the project gives its fronts,
their experience, its encoding of a reading and the step its readers take; n³ derives the rest. A node has no head
(bundle.md, 5): the readers of its codes decide.

  node_parts     a node's parts for one stated input: codes and calibration on its experience, the stuck rule and
                 rhythm from the file, the alarm from the reaction time (or one the builder chose knowingly)
  reader_parts   a reader's parts for one stated output: an empty readout over the nodes it hears, learning from
                 corrections on its mistakes (natural where its device keeps bytes for it), rebased as the file says
  natural_bytes  what a natural reader keeps (arithmetic.md, 16f)
  health_settings  a device's health: the input each of its nodes reads, its day and its nights of commissioning (16g)
"""
from dataclasses import replace

import numpy as np

from n3 import derive
from n3.alarm import AlarmParams
from n3.calibration import table_of
from n3.deployment import NotStated
from n3.health import HealthSettings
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
    a correction removes, the project's, for a reader of corrections. NotStated when nothing corrects the output.
    Where its device keeps bytes the reader is natural (decision 36): refused when its statistics do not fit them."""
    output = deployment.output(output_name)
    if not any(fb.output == output_name for fb in deployment.feedback):
        raise NotStated(f"feedback for {output_name}", "its reader's learning")
    senders = tuple(SenderTable(n.policy.sender_id, group, *table_of(n.calibration)) for group, n in enumerate(nodes))
    features, classes = sum(len(t.gain) for t in senders), len(output.classes)
    shift = derive.rebase_shift(deployment, output_name)
    if derive.reader_learning(deployment, output_name) == "natural":
        kept, needed = deployment.device_of(output_name).kept_bytes, natural_bytes(features, classes)
        if kept < needed:
            raise ValueError(f"{output_name}'s natural reader keeps {needed:,} bytes ({features} features, {classes} "
                             f"classes); its device's kept_bytes is {kept:,}")
        learning = Learning.natural(shift)
    else:
        learning = Learning(shift, step)
    receiver = Receiver(senders, np.zeros((features, classes), np.int8), np.zeros(classes, np.int32))
    task = deployment.outputs.index(output) + 1
    policy = ResolverPolicy(sender_id, task, DEFAULT_HEARTBEAT_TICKS, _period_tenths(derive.tick_s(deployment)))
    return ResolverParts(receiver, policy, learning)


def health_settings(deployment, nodes, *, day_ticks=None):
    """`nodes`: (sender id, stated input) for each node a device hosts. The day is a day of the device's ticks unless
    `day_ticks` sets a shorter one (a simulation's); commissioning covers the nights within health.commissioning_s."""
    for _, name in nodes:
        deployment.input(name)
    if len({id(deployment.device_of(name)) for _, name in nodes}) > 1:
        raise ValueError(f"a device's health scores the nodes of one device: {sorted({n for _, n in nodes})}")
    day = derive.day_ticks(deployment) if day_ticks is None else day_ticks
    return HealthSettings({sender: name for sender, name in nodes}, day, derive.commissioning_nights(deployment))


def natural_bytes(features, classes):
    """A natural reader's kept statistics: per class a count (uint32), and the sum and the gram's upper triangle of
    [X_BIAS, x] (int64)."""
    d = features + 1
    return classes * (4 + 8 * (d + d * (d + 1) // 2))


def _period_tenths(tick):
    """The heartbeat period on the card, in tenths of a second."""
    return round(DEFAULT_HEARTBEAT_TICKS * tick * 10)
