"""A project built from its files (spec/deployment.md, "Intakes", "Critics" and "Derived settings"; decision 47): the view
instances its deployment file lists, each built from its intake, a reader per output over the views its reader type
hears, the critic of each reward, and the device's health; ids, wiring and each view's send threshold derived by n³.

    assign_ids      every device, view and reader's id, from the file's order
    instance        a type a project names by its file, made with its arguments
    learning_of     how one output's reader learns, before any view is fitted
    sample_table    an intake's sample over its input's range, as bytes
    build_project   the deployment file -> one DeviceBuild per device
"""
import importlib
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from n3e import build, derive, limits
from n3e.bundle import DeviceBundle, DeviceFeedback, DevicePart, DeviceReward, Sampler, write_device_bundle
from n3e.calibration import publish, table_of
from n3e.critics import outcome
from n3e.critics import reward as n3s_critic
from n3e.deployment import NotStated, load
from n3e.view import build_view, view_codes
from n3e.quant import whole_numbers
from n3e.parts import reader_to_bundle as reader_bundle
from n3e.parts import view_to_bundle as view_bundle
from n3e.reader import Learning
from n3e.receiver import SenderTable, standardise
from n3e.v1 import Critic, CriticBuild, Examples, Frame, Intake, IntakeBuild, Reader, ReaderBuild, Reading, Steps

ID_MAX = 254
STEP_ONE = 256                      # a reader's step, in 1/256 of the error a correction removes (arithmetic.md, 16e)
ACTED = ("value",)                  # what an output that acts decides, in the place of classes
SAMPLES_MAX = 1 << 16               # the readings a scalar input's table covers


@dataclass(frozen=True)
class Part:
    name: str
    sender_id: int
    parts: object                   # ViewParts or ReaderParts
    input: str = None               # a view's: the input it reads
    gives: tuple = ()               # a view's: (name, units) of what its intake gives, in order
    experience: object = None       # a view's: the front's input it was fitted on
    hears: tuple = ()               # a reader's: the views it hears, its device's and others', as Parts
    columns: tuple = ()             # a reader's: its output's classes, or ACTED


@dataclass(frozen=True)
class _Calibrated:
    """A view's front calibrated on its experience, before what follows from its send threshold."""
    name: str
    sender_id: int
    input: str
    view: object                    # n3e.view.View
    experience: object
    to_input: object                # one reading -> the front's input byte
    units: int
    gives: tuple                    # (name, units) of what its intake gives, in order
    sampler: Sampler = None         # a view that reads a scalar input's

    def features(self, frames):
        """What a reader hears of it over the front's input `frames`, before any rebasing."""
        return standardise(build.reader_table(publish(self.view.calibrations)), view_codes(self.view, frames))

    @classmethod
    def of(cls, view, sender_id, found, built, experience, to_input, gives, sampler=None):
        units = int(publish(built.calibrations).mean.size)
        return cls(view.name, sender_id, found.name, built, experience, to_input, units, tuple(gives), sampler)


@dataclass(frozen=True)
class _Choice:
    """An output's reader type, what it saw while choosing, and the names of the views it hears."""
    output: object
    reader: Reader
    context: ReaderBuild
    hears: tuple


@dataclass(frozen=True)
class DeviceBuild:
    name: str
    device_id: int
    views: tuple                    # Part, in ascending sender id
    readers: tuple                  # Part, one per output, in the order of `outputs`
    health: object                  # HealthSettings, or None when health.commissioning_s is not stated
    tick_us: int
    day_ticks: int
    inputs: tuple                   # the device's inputs, outputs and feedback sources (DeviceFeedback)
    outputs: tuple
    feedback: tuple
    bytes: int = None               # devices.bytes: the memory for n³ on it, when stated
    kept_bytes: int = None          # devices.kept_bytes: what the firmware keeps for n³ across restarts, when stated
    inputs_kinds: tuple = ()        # per input: 0 a reading, 1 a frame
    inputs_shapes: tuple = ()       # per input: (height, width, channels), 1, 1, 1 for a reading
    rewards: tuple = ()             # DeviceReward
    critics: tuple = ()             # what judges them, those of the project's own (n3e.core.Critic)
    inputs_every: tuple = ()        # per input: the ticks from one look at it to the next (empty: every tick)

    def bundles(self):
        """Each part's bundle, by its name: the views', then the readers'."""
        return {**{p.name: view_bundle(p.parts) for p in self.views},
                **{p.name: reader_bundle(p.parts) for p in self.readers}}

    def device_bundle(self):
        """Everything the device runs, as one bundle (bundle.md, 17); ValueError when its local snapshot does not fit
        the bytes the device keeps (deployment.md)."""
        bundles = self.bundles()
        parts = [DevicePart("view", p.sender_id, self.inputs.index(p.input), bundles[p.name]) for p in self.views]
        parts += [DevicePart("reader", p.sender_id, self.outputs.index(p.name), bundles[p.name]) for p in self.readers]
        data = write_device_bundle(DeviceBundle(
            self.device_id, self.tick_us, self.day_ticks, 0 if self.health is None else self.health.commissioning_nights,
            tuple(sorted(parts, key=lambda p: p.sender_id)), self.inputs, self.outputs, self.feedback,
            0 if self.health is None else self.health.mute,
            tuple(self.inputs_kinds) or (0,) * len(self.inputs),
            tuple(self.inputs_shapes) or ((1, 1, 1),) * len(self.inputs), self.rewards, tuple(self.inputs_every)))
        limits.check_kept(data, self.name, self.kept_bytes)
        return data


def assign_ids(deployment):
    """From 1, for each device: the device, its views in the order of [[views]], a reader per output it decides in the
    order of [[outputs]]."""
    if deployment.devices is None:
        raise NotStated("devices", "the parts' ids")
    order = [name for device in deployment.devices
             for name in (device.name, *(n.name for n in deployment.views if n.input in device.inputs),
                          *(o.name for o in deployment.outputs if o.name in device.outputs))]
    if len(order) > ID_MAX:
        raise ValueError(f"{len(order)} devices, views and readers; ids go up to {ID_MAX}")
    return {name: k for k, name in enumerate(order, 1)}


def sample_table(view, reading_range):
    """view.sample of every reading in `reading_range`, each a whole number 0 to 255."""
    low, high = reading_range
    if high - low + 1 > SAMPLES_MAX:
        raise ValueError(f"a scalar input's range holds at most {SAMPLES_MAX:,} readings, not {high - low + 1:,}")
    table = np.zeros(high - low + 1, np.uint8)
    for k, reading in enumerate(range(low, high + 1)):
        value = view.sample(reading)
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)) or not 0 <= value <= 255:
            raise ValueError(f"{type(view).__name__}.sample({reading}) gave {value!r}; a sample is a whole number 0 to "
                             f"255")
        table[k] = value
    return table


def _forget_if_elsewhere(top, folder):
    """`folder`'s module `top` cached from elsewhere, another project's: dropped, with its submodules."""
    module = sys.modules.get(top)
    loaded = getattr(module, "__file__", None) or next(iter(getattr(module, "__path__", ())), None)    # a plain folder has no file
    ours = (folder / f"{top}.py").is_file() or (folder / top).is_dir()
    if ours and loaded is not None and not Path(loaded).resolve().is_relative_to(folder):
        for name in [n for n in sys.modules if n == top or n.startswith(top + ".")]:
            del sys.modules[name]


def _load_type(folder, reference, base, where):
    """The class `reference` names by its place, a file of the project's folder without its .py: the one there that inherits
    `base`, or the one it says after a colon. A place in n3/ is n³'s own, whatever the project's folder holds."""
    place, _, class_name = reference.partition(":")
    module = _shipped(place, reference, where) if place.startswith("n3/") else _projects(folder, place, reference, where)
    if not class_name:
        return _the_one(module, reference, base, where)
    found = getattr(module, class_name, None)
    if not (isinstance(found, type) and issubclass(found, base)):
        raise ValueError(f"{where} {reference!r} is not {_a_class(base)}")
    return found


def _projects(folder, place, reference, where):
    file = Path(folder) / f"{place}.py"
    if not file.is_file():
        raise ValueError(f"{where} {reference!r}: {file} is not there")
    _forget_if_elsewhere(place.split("/")[0], Path(folder).resolve())
    sys.path.insert(0, str(folder))
    try:
        return importlib.import_module(place.replace("/", "."))
    finally:
        sys.path.remove(str(folder))


def _shipped(place, reference, where):
    shelf, _, name = place.rpartition("/")
    own = Path(__file__).resolve().parent.joinpath(*shelf.split("/")[1:])
    if not (own / f"{name}.py").is_file():
        there = ", ".join(sorted(f"{shelf}/{file.stem}" for file in own.glob("[!_]*.py")))
        raise ValueError(f"{where} {reference!r}: n³ ships none of that name{f'; it has {there}' if there else ''}")
    return importlib.import_module(".".join([__package__, *place.split("/")[1:]]))


def _the_one(module, reference, base, where):
    held = [name for name, found in vars(module).items() if isinstance(found, type) and issubclass(found, base)
            and found.__module__ == module.__name__ and not name.startswith("_")]
    if not held:
        raise ValueError(f"{where} {reference!r}: the file holds no {_a_class(base).removeprefix('a ')}")
    if len(held) > 1:
        raise ValueError(f"{where} {reference!r}: the file holds {', '.join(held)}; say which, as {reference + ':' + held[0]!r}")
    return getattr(module, held[0])


def _a_class(base):
    return f"a class inheriting n3e.v1.{base.__name__}"


def instance(folder, reference, args, base, where):
    found = base if reference is None else _load_type(folder, reference, base, where)
    try:
        return found(**args)
    except TypeError as refused:
        raise ValueError(f"{where}: {refused}") from refused


def _readings(values, found, where):
    readings = whole_numbers(list(values), np.int64, *found.range, where)
    if readings.ndim != 1 or not len(readings):
        raise ValueError(f"{where}: readings are one whole number each, at least one, not {readings.shape}")
    return readings


def _frames(values, found, where):
    frames = whole_numbers(values, np.uint8, 0, 255, where)
    if frames.ndim != 4 or tuple(frames.shape[1:]) != tuple(found.shape) or not len(frames):
        raise ValueError(f"{where}: frames are whole frames of shape {list(found.shape)}, at least one frame, "
                         f"not {frames.shape}")
    return frames


def _front_input(values, found, sampler, where):
    """The front's input for readings of `found`, each sampled, or for its frames as they are."""
    if sampler is None:
        return _frames(values, found, where)
    return sampler.table[_readings(values, found, where) - sampler.low].reshape(-1, 1, 1)


def _recording(folder, found, recordings):
    if recordings is not None and found.name in recordings:
        given = recordings[found.name]
        if found.is_frame:
            return _frames(given, found, f"the recording handed for {found.name}")
        return _readings(given, found, f"the recording handed for {found.name}")
    path = folder / found.require("recording", f"fitting the views that read {found.name}")
    if found.is_frame:
        data = path.read_bytes()
        size = found.shape[0] * found.shape[1] * found.shape[2]
        if len(data) % size:
            raise ValueError(f"{path}: a whole number of frames of {size} bytes, not {len(data)} bytes")
        return np.frombuffer(data, np.uint8).reshape(-1, *found.shape)
    return _readings(_written(path), found, str(path))


def _written(path):
    """The whole numbers of a recording in text, one a line, without its empty lines and its remarks."""
    for number, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            reading = int(line)
        except ValueError:
            raise ValueError(f"{path}, line {number}: a recording holds one whole number a line, not {line!r}") from None
        yield reading


def _calibrate(deployment, folder, view, sender_id, recordings):
    found = deployment.input(view.input)
    intake = instance(folder, view.intake, view.intake_args, Intake, f"views.{view.name}.intake")
    reaction_s = None if deployment.needs is None else getattr(deployment.needs, "reaction_s", None)
    context = IntakeBuild(derive.look_s(deployment, found.name), found.name, lambda: _recording(folder, found, recordings),
                    reaction_s, folder)
    _set_takes(intake, found)
    _check_takes(view, intake, found)
    sampler = None if found.is_frame else Sampler(found.range[0], sample_table(intake, found.range))
    experience = _front_input(intake.experience(context), found, sampler, f"view {view.name}'s experience")
    front = intake.front(context)
    built = build_view(*front.made_on(experience), experience)
    to_input = int if sampler is None else (lambda r: int(sampler.table[int(r) - sampler.low]))
    return _Calibrated.of(view, sender_id, found, built, experience, to_input, front.told(), sampler)


def _set_takes(instance, found):
    """An intake that takes any reading, or any frame, takes its input's."""
    given = Frame(found.kind, found.shape) if found.is_frame else Reading(found.kind, found.range)
    if instance.takes is type(given):
        instance.takes = given


def _check_takes(view, instance, found):
    takes = instance.takes
    if takes in (Reading, Frame):
        raise ValueError(f"view {view.name}: {type(instance).__name__} takes any {takes.__name__.lower()}, but input {found.name} "
                         f"gives {'frames' if found.is_frame else 'readings'}")
    if not isinstance(takes, (Reading, Frame)):
        raise ValueError(f"view {view.name}: {type(instance).__name__} states what it takes: takes = Reading(kind, range) or "
                         f"Frame(kind, shape)")
    if not found.is_frame:
        if takes != Reading(found.kind, found.range):
            raise ValueError(f"view {view.name}: its intake reads {takes.kind} {_extent(takes)}, but input {found.name} is "
                             f"{found.kind} {list(found.range)}")
        if not instance.has_sample():
            raise ValueError(f"view {view.name}: {type(instance).__name__} takes readings and has no sample(reading), the byte "
                             f"it computes on for one (deployment.md, \"Intakes\")")
        return
    if not isinstance(takes, Frame):
        raise ValueError(f"view {view.name}: its intake reads {takes.kind}, but input {found.name} gives frames of shape "
                         f"{list(found.shape)}")
    if takes != Frame(found.kind, found.shape):
        raise ValueError(f"view {view.name}: its intake reads {takes.kind} shape {_extent(takes)}, but input {found.name} is "
                         f"{found.kind} shape {list(found.shape)}")
    if instance.has_sample():
        raise ValueError(f"view {view.name}: its intake reads a frame and takes no sample (deployment.md, \"Intakes\")")


def _extent(takes):
    return list(takes.shape if isinstance(takes, Frame) else takes.range)


def _assemble(deployment, calibrated, heard_elsewhere):
    parts = build.view_parts(deployment, calibrated.input, calibrated.view, calibrated.experience, calibrated.to_input,
                             calibrated.sender_id, heard_elsewhere=heard_elsewhere)
    build.warn_at_ceiling(calibrated.name, SenderTable(calibrated.sender_id, 0, *table_of(parts.calibration)),
                          view_codes(calibrated.view, calibrated.experience))
    if calibrated.sampler is not None:
        parts = replace(parts, sampler=calibrated.sampler)
    return Part(calibrated.name, calibrated.sender_id, parts, calibrated.input, calibrated.gives, calibrated.experience)


def _standard_learning(deployment, output):
    if deployment.reward_of(output.name) is not None:
        return Steps(0)
    if derive.reader_learning(deployment, output.name) == "examples":
        if output.confirm_step:
            raise ValueError(f"outputs.{output.name}.confirm_step: a reader of examples takes no confirm step "
                             "(decision 64); state it with learns = \"steps\"")
        return Examples(output.require("rebase_s", f"the rebasing of {output.name}'s reader"))
    return Steps(output.require("rebase_s", f"the rebasing of {output.name}'s reader"), output.confirm_step or 0)


def _learning(chosen, output, tick_s, where):
    if not isinstance(chosen, (Examples, Steps)):
        raise ValueError(f"{where}.learning gave a {type(chosen).__name__}, not Examples or Steps")
    kind = "examples" if isinstance(chosen, Examples) else "steps"
    for key, stated, choice in (("learns", output.learns, kind), ("rebase_s", output.rebase_s, chosen.rebase_s),
                                ("confirm_step", output.confirm_step, getattr(chosen, "confirm_step", 0))):
        if stated not in (None, choice):
            raise ValueError(f"outputs.{output.name}.{key} states {stated!r} and its reader type chose {choice!r}: "
                             "leave one of them out")
    shift = derive.rebase_shift_for(chosen.rebase_s, tick_s, f"{where}'s rebase_s")
    if isinstance(chosen, Examples):
        return Learning.examples(shift)
    confirm = max(1, round(chosen.confirm_step * STEP_ONE)) if chosen.confirm_step else 0
    return Learning(shift, confirm=confirm)


class OnlyWhenBuilt(Exception):
    """A reader type asked for what only fitting its views gives."""


class _Unfitted:
    """In the place of the views' units before they are fitted: whatever is asked of it, the answer is not there yet."""
    def _ask(self, *_):
        raise OnlyWhenBuilt

    __getattr__ = __getitem__ = __iter__ = __len__ = __contains__ = _ask


def learning_of(deployment, folder, output):
    """The Learning `output`'s reader is built with, from the deployment file and its reader type alone; OnlyWhenBuilt when
    the type looks at its views to choose."""
    if output.acts:
        return build.acting_learning(deployment, output)
    reader, where = _reader_type(folder, output)
    device = deployment.device_of(output.name)
    if device is None:
        raise NotStated("devices", f"how the reader of {output.name} learns")
    own = [n.name for n in deployment.views if n.input in device.inputs]
    others = [n.name for n in deployment.views if n.input not in device.inputs]
    unfitted = _Unfitted()
    context = ReaderBuild(derive.tick_s(device), output.name, output.classes, dict.fromkeys(own),
                          lambda: _standard_learning(deployment, output), dict.fromkeys(others), unfitted._ask)
    context.units = unfitted
    return _learning(reader.learning(context), output, context.tick_s, where)


def _heard(names, views, where):
    names, offered = tuple(names), {p.name for p in views}
    if not names:
        raise ValueError(f"{where} hears no view; a reader hears at least one")
    if len(set(names)) != len(names):
        raise ValueError(f"{where} hears {list(names)}; a reader hears each view once")
    unknown = [n for n in names if n not in offered]
    if unknown:
        raise ValueError(f"{where} hears {unknown}, not views of the project's devices ({sorted(offered)})")
    return names


def _units(views):
    return {p.name: p.units for p in views}


def _features(deployment, views, tick_s, where):
    """ReaderBuild.features over `views`, by name: a reading a tick, of which a view takes those of its input's looks; between two,
    the reader hears again what the view last gave (arithmetic.md, 16j). `tick_s`: of the reader's device."""
    by_name = {p.name: p for p in views}

    def features(name, readings):
        if name not in by_name:
            raise ValueError(f"{where} asks for the features of {name!r}, not a view of the project's devices "
                             f"({sorted(by_name)})")
        view = by_name[name]
        its_tick_s = derive.tick_s_of(deployment, view.input)
        if its_tick_s != tick_s:
            raise ValueError(f"{where} asks for the features of {name!r}, whose device has a tick of {its_tick_s * 1000:g} ms, and "
                             f"its own one of {tick_s * 1000:g} ms: which of them it hears at a tick is known only as they run")
        taken = _front_input(readings, deployment.input(view.input), view.sampler, f"{where}, the features of {name}")
        every = derive.look_ticks(deployment, view.input)
        return np.repeat(view.features(taken[::every]), every, axis=0)[:len(taken)]
    return features


def _reader_type(folder, output):
    where = f"outputs.{output.name}.reader"
    return instance(folder, output.reader, output.reader_args or {}, Reader, where), where


def _choose(deployment, folder, output, views, others):
    """`views`: those of the output's device; `others`: the other devices', heard only when the reader type names
    them. The type is asked once, before any view's send threshold is set."""
    reader, where = _reader_type(folder, output)
    tick_s = derive.tick_s_of(deployment, output.name)
    context = ReaderBuild(tick_s, output.name, output.classes, _units(views),
                          lambda: _standard_learning(deployment, output), _units(others),
                          _features(deployment, (*views, *others), tick_s, where))
    return _Choice(output, reader, context, _heard(reader.hears(context), (*views, *others), where))


def _others(calibrated, k):
    """The views of every device but the k-th."""
    return tuple(p for j, theirs in enumerate(calibrated) if j != k for p in theirs)


def _heard_elsewhere(calibrated, choices):
    """The names of the views a reader of another device hears: `calibrated` and `choices` per device."""
    heard = set()
    for own, chosen in zip(calibrated, choices):
        mine = {p.name for p in own}
        heard.update(name for choice in chosen for name in choice.hears if name not in mine)
    return heard


def _reader(deployment, choice, views, sender_id):
    """`views`: every view of the project, assembled, by name."""
    output, where = choice.output, f"outputs.{choice.output.name}.reader"
    heard = [views[name].parts for name in choice.hears]
    if not build.learns_from_anything(deployment, output.name):
        raise NotStated(f"feedback for {output.name}", "its reader's learning")
    if output.acts:     # the standard reader that acts (decision 65): a reader type chooses only what it hears
        return build.reader_parts(deployment, output.name, heard, sender_id)
    learning = _learning(choice.reader.learning(choice.context), output, choice.context.tick_s, where)
    return build.reader_parts(deployment, output.name, heard, sender_id, learning=learning,
                              readout=choice.reader.readout(choice.context))


def _reward(deployment, folder, reward, inputs, outputs, tick_s):
    """(the reward as its device's bundle holds it, its critic when it is the project's own)."""
    where = f"rewards.{reward.name}"
    if not deployment.output(reward.output).acts:
        return _outcome(deployment, reward, outputs, tick_s, where), ()
    if reward.critic is None:
        delay_s = reward.require("delay_s", "n³'s critic: the longest a reward is felt after the act")
        try:
            settings = n3s_critic.Settings.stated(reward.reads, reward.acts, delay_s, tick_s, reward.changes)
        except ValueError as refused:
            raise ValueError(f"{where}: {refused}") from refused
        own, name, version, held = (), n3s_critic.NAME, n3s_critic.VERSION, settings.blob()
    else:
        critic = instance(folder, reward.critic, reward.critic_args, Critic, f"{where}.critic")
        made, held = critic.judging(CriticBuild(tick_s, {name: deployment.input(name).range for name in reward.reads},
                                                reward.acts, reward.delay_s, reward.changes))
        own, name, version = (made,), made.name, made.version
    return DeviceReward(reward.name, outputs.index(reward.output), tuple(inputs.index(name) for name in reward.reads),
                        reward.acts, name, version, held), own


def _outcome(deployment, reward, outputs, tick_s, where):
    try:
        window = outcome.window(reward.delay_s, tick_s)
    except ValueError as refused:
        raise ValueError(f"{where}: {refused}") from refused
    weights = tuple(fb.weight for fb in deployment.feedback if fb.output == reward.output)
    return DeviceReward(reward.name, outputs.index(reward.output), (), (), outcome.NAME, outcome.VERSION,
                        outcome.Settings(window, weights).blob())


def _device(deployment, folder, device, device_id, views, readers, day_ticks):
    day, health = day_ticks or derive.day_ticks(device), None
    if deployment.health.commissioning_s is not None and views:
        health = build.health_settings(deployment, [(p.sender_id, p.input) for p in views], day_ticks=day)
    outputs = tuple(p.name for p in readers)
    tick_s = derive.tick_s(device)
    feedback = tuple(DeviceFeedback(fb.source, outputs.index(fb.output),
                                    None if fb.class_ is None else deployment.output(fb.output).classes.index(fb.class_),
                                    fb.kind, derive.late_ticks(fb.delay_s, tick_s))
                     for fb in deployment.feedback if fb.output in outputs)
    rewards = [_reward(deployment, folder, r, device.inputs, outputs, tick_s) for r in deployment.rewards if r.output in outputs]
    kinds, shapes = [], []
    for name in device.inputs:
        found = deployment.input(name)
        kinds.append(1 if found.is_frame else 0)
        shapes.append(found.shape or (1, 1, 1))
    return DeviceBuild(device.name, device_id, views, readers, health, round(tick_s * 1_000_000),
                       day, tuple(device.inputs), outputs, feedback, device.bytes, device.kept_bytes, tuple(kinds),
                       tuple(shapes), tuple(reward for reward, _ in rewards), tuple(c for _, own in rewards for c in own),
                       tuple(derive.look_ticks(deployment, name) for name in device.inputs))


def build_project(path, recordings=None, day_ticks=None):
    """The deployment file at `path` -> a DeviceBuild per device, in the file's order. `recordings` (input name ->
    readings) stands in for inputs.recording, and `day_ticks` shortens the day, both for a simulation. The views are
    calibrated, the reader types say what they hear, and only then is each view's send threshold set (decision 88)."""
    deployment, folder = load(path), Path(path).resolve().parent
    ids, devices = assign_ids(deployment), []
    calibrated = [tuple(_calibrate(deployment, folder, n, ids[n.name], recordings)
                        for n in deployment.views if n.input in device.inputs) for device in deployment.devices]
    choices = [tuple(_choose(deployment, folder, o, own, _others(calibrated, k))
                     for o in deployment.outputs if o.name in device.outputs)
               for k, (device, own) in enumerate(zip(deployment.devices, calibrated))]
    elsewhere = _heard_elsewhere(calibrated, choices)
    for heard in (c for own in calibrated for c in own if c.name in elsewhere):
        build.check_heard_by_radio(heard.name, heard.view.ports)
    built = [tuple(_assemble(deployment, c, c.name in elsewhere) for c in own) for own in calibrated]
    every = {p.name: p for own in built for p in own}
    for device, views, chosen in zip(deployment.devices, built, choices):
        readers = tuple(Part(c.output.name, ids[c.output.name], _reader(deployment, c, every, ids[c.output.name]),
                             hears=tuple(every[name] for name in c.hears),
                             columns=ACTED if c.output.acts else tuple(c.output.classes)) for c in chosen)
        devices.append(_device(deployment, folder, device, ids[device.name], views, readers, day_ticks))
    return tuple(devices)
