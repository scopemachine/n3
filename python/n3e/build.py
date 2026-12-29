"""Bundles from a project's deployment file (spec/deployment.md, "Derived settings"): the project gives its fronts,
their experience, its encoding of a reading and the step its readers take; n³ derives the rest. The readers of a
view's codes decide.

  view_parts     a view's parts for one stated input: codes and calibration on its experience, the stuck rule and
                 rhythm from the file, the alarm from the reaction time (or one the builder chose knowingly)
  reader_parts   a reader's parts for one stated output: an empty readout over the views it hears, learning from
                 corrections on its mistakes (from examples where its device keeps bytes for them), rebased as the file says
  health_settings  a device's health: the input each of its views reads, its day and its nights of commissioning (16g)
"""
import math
import warnings
from dataclasses import replace

import numpy as np

from n3e import derive
from n3e.alarm import AlarmParams
from n3e.calibration import read_floored, table_of
from n3e.deployment import NotStated
from n3e.health import HealthSettings
from n3e.message import SENDER_VIEW
from n3e.view import assemble_view
from n3e.policy import DEFAULT_HEARTBEAT_TICKS, ResolverPolicy, squared_change
from n3e.reader import ACTS, EXAMPLES, STEPS, STEP_FULL, Act, Learning
from n3e.receiver import Z_LIMIT, Receiver, SenderTable, standardise
from n3e.parts import ReaderParts
from n3e.parts import view_to_bundle as to_bundle
from n3e.runtime import C


BORN_BIAS_MAX = 256         # W_MAX / 2^14 (arithmetic.md, 16e): a larger one would start cut


def view_parts(deployment, input_name, view, experience_u8, to_input, sender_id, *, alarm=None,
               sender_type=SENDER_VIEW, heard_elsewhere=False):
    """`view`: the front calibrated on `experience_u8` (n3e.view.build_view); `to_input`: the
    project's encoding of one reading of the input into the front's input bytes; `heard_elsewhere`: a reader of another
    device hears the view (its θ, derive.send_theta). With `alarm` None, the alarm's window and hold come from
    needs.reaction_s and the rate its send policy passes at on its experience, sent or not (NotStated when not stated)."""
    deployment.input(input_name)
    look = derive.look_s(deployment, input_name)
    stuck = derive.stuck_for_input(deployment, input_name, to_input)
    parts = assemble_view(view, experience_u8, sender_id, sender_type, heartbeat_ticks=DEFAULT_HEARTBEAT_TICKS,
                          period_tenths=_period_tenths(derive.tick_s_of(deployment, input_name)), alarm=alarm or AlarmParams(),
                          stuck=stuck, theta=derive.send_theta(deployment, heard_elsewhere))
    if alarm is not None:
        return parts
    rate = _changes(parts, experience_u8) / (len(experience_u8) * look)
    derived, _ = derive.alarm_for_deployment(AlarmParams(), rate, deployment)
    return replace(parts, alarms=tuple(replace(derived, shift=a.shift, levels=a.levels) for a in parts.alarms))


def _changes(parts, experience_u8):
    """The ticks of the experience on which the view's send policy passes and its alarm takes a value (arithmetic.md, 11):
    those it sends on, or would if a frame carried its message."""
    from n3e.runtime import View                       # the runtime, on the view's own bundle
    view, z_sent, passed = View(to_bundle(parts)), None, 0
    for x in experience_u8:
        view.step(x)
        z = view.code
        if z_sent is None or squared_change(z, z_sent) > parts.policy.change_threshold:
            z_sent, passed = z, passed + 1
    return passed


class UnitAtCeiling(UserWarning):
    """A view's unit reads at the end of its scale through its own recording, so what it does is hardly heard."""


_CEILING_SHARE = 1 / 32     # a value lies 8 of its spreads from its mean on at most 1 tick in 64 (Chebyshev); twice that


def warn_at_ceiling(name, table, codes):
    """Warns of the units that `table`, the view's own (a SenderTable), reads at the end of their scale on its own
    recording, whose codes are (n, units) (deployment.md, "Derived settings")."""
    share = (np.abs(standardise(table, codes)) == Z_LIMIT).mean(0)
    stuck = np.flatnonzero(share > _CEILING_SHARE)
    if len(stuck):
        warnings.warn(f"view {name}: {len(stuck)} of its {len(share)} units ({', '.join(map(str, stuck))}) read at the end "
                      f"of their scale on up to {share.max():.0%} of its own recording: what they do is hardly heard",
                      UnitAtCeiling, stacklevel=2)


def check_heard_by_radio(name, ports):
    """Refuses a view that a reader of another device hears when no radio frame carries its message (arithmetic.md, 11)."""
    size, largest = C.N3_HEADER_BYTES + sum(2 + (p.count + 1) // 2 for p in ports), max(p.count for p in ports)
    if size > C.N3_RADIO_FRAME_BYTES or largest > C.N3_MAX_PORT_UNITS:
        raise ValueError(f"view {name} is heard by a reader of another device, and its message is {size} bytes with a port "
                         f"of {largest} units; a radio frame carries {C.N3_RADIO_FRAME_BYTES} bytes and a port of "
                         f"{C.N3_MAX_PORT_UNITS}: only its own device's readers read it (arithmetic.md, 11)")


def reader_table(calibration, sender_id=0, group=0):
    """The table a reader hears a view through, from the calibration the view publishes (arithmetic.md, 7b)."""
    return SenderTable(sender_id, group, *table_of(read_floored(calibration)))


def learns_from_anything(deployment, output_name):
    """Someone corrects it, or it decides and feels what follows (arithmetic.md, 16n)."""
    return (any(fb.output == output_name for fb in deployment.feedback)
            or not deployment.output(output_name).acts and deployment.reward_of(output_name) is not None)


def reader_parts(deployment, output_name, views, sender_id, *, learning=None, readout=None):
    """`views`: the parts of the views it hears, each a group of its own in this order. NotStated when nothing corrects the
    output. It learns as `derive.reader_learning` says, and a reader of examples needs bytes its device keeps.
    `learning` (a Learning) and `readout` ((weights, bias)) stand in for the derived ones, for a reader type."""
    output = deployment.output(output_name)
    if not learns_from_anything(deployment, output_name):
        raise NotStated(f"feedback for {output_name}", "its reader's learning")
    senders = tuple(reader_table(n.calibration, n.policy.sender_id, group) for group, n in enumerate(views))
    features = sum(len(t.gain) for t in senders)
    if output.acts:
        _check_features(output_name, features, ACTS)
        return _acting_parts(deployment, output, senders, sender_id)
    classes = len(output.classes)
    if learning is None:
        shift = derive.rebase_shift(deployment, output_name)
        from_examples = derive.reader_learning(deployment, output_name) == "examples"
        learning = Learning.examples(shift) if from_examples else Learning(shift)
    learning = replace(learning, moments=derive.moments(deployment, output_name))
    _check_features(output_name, features, learning.kind)
    if deployment.reward_of(output_name) is not None:
        _check_outcome(output_name, features, learning)
    if learning.kind == EXAMPLES:
        device = deployment.device_of(output_name)
        if device is None or not device.kept_bytes:
            raise ValueError(f"{output_name}'s reader learns from examples, which a snapshot keeps; its device's kept_bytes is "
                             f"{0 if device is None or device.kept_bytes is None else device.kept_bytes}")
        if readout is not None and any(np.any(part) for part in readout):
            raise ValueError(f"{output_name}'s reader learns from examples and starts with a readout: its first refit, at the first press, is "
                             "from the presses alone and would drop it (arithmetic.md, 16f). Learn by steps, which move "
                             "it (outputs.learns), or start empty")
    if readout is None:
        readout = np.zeros((features, classes), np.int8), np.zeros(classes, np.int32)
    weights, bias = (np.asarray(a) for a in readout)
    if weights.shape != (features, classes) or bias.shape != (classes,):
        raise ValueError(f"{output_name}'s readout is {weights.shape} weights and {bias.shape} biases; its reader "
                         f"reads {features} features of {classes} classes")
    if not (np.array_equal(weights, weights.astype(np.int8)) and np.array_equal(bias, bias.astype(np.int32))):
        raise ValueError(f"{output_name}'s readout takes whole weights of -128 to 127 and whole int32 biases")
    if np.abs(bias.astype(np.int64)).max() > BORN_BIAS_MAX:
        raise ValueError(f"{output_name}'s readout has a bias of {max(bias, key=abs)}; its reader starts with -{BORN_BIAS_MAX} "
                         f"to {BORN_BIAS_MAX}, as far as a lesson pushes, and would cut the rest (arithmetic.md, 16e)")
    receiver = Receiver(senders, weights.astype(np.int8), bias.astype(np.int32))
    task = deployment.outputs.index(output) + 1
    policy = ResolverPolicy(sender_id, task, DEFAULT_HEARTBEAT_TICKS, _period_tenths(derive.tick_s_of(deployment, output_name)))
    return ReaderParts(receiver, policy, learning)


_MUTE = {"night": 1, "day": 2}


def health_settings(deployment, views, *, day_ticks=None):
    """`views`: (sender id, stated input) for each view a device hosts. The day is a day of the device's ticks unless
    `day_ticks` sets a shorter one (a simulation's); commissioning covers the nights within health.commissioning_s."""
    inputs = sorted({name for _, name in views})
    if len({id(deployment.device_of(name)) for name in inputs}) > 1:
        raise ValueError(f"a device's health scores the views of one device: {inputs}")
    for name in inputs:
        looks = derive.DAY_S / derive.look_s(deployment, name)
        if looks < derive.HEALTH_LOOKS_MIN:
            raise ValueError(f"health cannot score input {name}: it is looked at {looks:.0f} times a day, and a night's score takes "
                             f"{derive.HEALTH_LOOKS_MIN} (arithmetic.md, 16g)")
    day = derive.day_ticks(deployment.device_of(inputs[0])) if day_ticks is None else day_ticks
    return HealthSettings({sender: name for sender, name in views}, day, derive.commissioning_nights(deployment),
                          _MUTE.get(deployment.health.mute, 0))


def _check_features(output_name, features, kind):
    """The runtime refuses such a bundle with no word of why (bundle.md, 15): said here, with both counts."""
    most = {STEPS: C.N3_STEPS_FEATURES, EXAMPLES: C.N3_EXAMPLES_FEATURES, ACTS: C.N3_ACT_FEATURES}[kind]
    if features > most:
        raise ValueError(f"{output_name}'s reader would read {features} features from the views it hears; a reader of "
                         f"its kind reads at most {most} (arithmetic.md, 16e, 16f and 16l): hear fewer views"
                         + (f', or state learns = "steps" for it (at most {C.N3_STEPS_FEATURES})'
                            if kind == EXAMPLES else ""))


def _check_outcome(output_name, features, learning):
    if learning.kind != STEPS or learning.rebase_shift or learning.confirm:
        raise ValueError(f"{output_name} has a reward, and its reader type says it {learning}, rebase shift {learning.rebase_shift}, "
                         f"confirm step {learning.confirm}: it learns by steps with neither (arithmetic.md, 16n)")
    if features > C.N3_OUTCOME_FEATURES:
        raise ValueError(f"{output_name}'s reader would read {features} features from the views it hears; one with a reward reads at "
                         f"most {C.N3_OUTCOME_FEATURES} (arithmetic.md, 16n): hear fewer views")


def acting_learning(deployment, output):
    step = output.require("step", f"the reader of {output.name}: the share of its error a target removes")
    return Learning.acts(derive.rebase_shift(deployment, output.name), max(1, round(step * STEP_FULL)))


def _acting_parts(deployment, output, senders, sender_id):
    """The standard reader that acts (decision 65): an empty readout of one class, the gate's window from rebase_s, a
    target's step from outputs.step, its ACT section from the range, the safe value, the slew and the side step."""
    tick = derive.tick_s_of(deployment, output.name)
    learning = acting_learning(deployment, output)
    features = sum(len(t.gain) for t in senders)
    sides = [s.side_step for s in (*deployment.feedback, *deployment.rewards) if s.output == output.name and s.side_step]
    low, high = output.range
    slew = 0 if output.slew_per_s is None else max(1, math.floor(output.slew_per_s * tick))
    act = Act(low, high, output.safe, min(slew, high - low),
              max(1, round(sides[0])) if sides else 0)
    task = deployment.outputs.index(output) + 1
    policy = ResolverPolicy(sender_id, task, DEFAULT_HEARTBEAT_TICKS, _period_tenths(tick))
    receiver = Receiver(senders, np.zeros((features, 1), np.int8), np.zeros(1, np.int32))
    return ReaderParts(receiver, policy, learning, act)


def _period_tenths(tick):
    """The heartbeat period on the card, in tenths of a second."""
    return round(DEFAULT_HEARTBEAT_TICKS * tick * 10)
