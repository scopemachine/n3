"""A project's deployment file (spec/deployment.md): what the project states, from which n³'s tools derive its
settings. n³ reads only its own keys and leaves the project's alone; a value the project has not stated is None, and
`require` refuses to go on without it rather than fall back on a default."""
import tomllib
import warnings
from dataclasses import dataclass

FORMAT = 0                          # the file's version (decision 74): 0 while pre-alpha, changed in place

MOVED = {                           # keys n³ no longer reads, and where each belongs (decision 74)
    ("board", "target"): "the firmware's build chooses the chip (ESP-IDF set-target, a CMake toolchain, "
                         "a Cargo target)",
    ("health", "report"): "the firmware chooses where the report goes",
    ("feedback", "per_day"): "the firmware passes it to n3_device_reset as the day",
    ("devices", "tick_share"): "nothing uses it; a tick budget comes back with the candidates fitted to it",
}


class MovedKey(UserWarning):
    """The file states a key n³ no longer reads; n³ leaves it to the project."""


class NotStated(LookupError):
    """A setting depends on a value the project has not stated."""

    def __init__(self, key, needed_for):
        super().__init__(f"{key} is not stated in the deployment; it is needed for {needed_for}")
        self.key, self.needed_for = key, needed_for


@dataclass(frozen=True)
class Stated:
    """A table of the deployment, whose values may be None (not stated)."""
    _prefix = ""

    def require(self, name, needed_for):
        value = getattr(self, name)
        if value is None:
            raise NotStated(f"{self._prefix}{name}", needed_for)
        return value


@dataclass(frozen=True)
class Board(Stated):
    tick_ms: float = None
    worst_tick_ms: float = None
    _prefix = "board."


@dataclass(frozen=True)
class Needs(Stated):
    reaction_s: float = None
    _prefix = "needs."


@dataclass(frozen=True)
class Input(Stated):
    name: str
    kind: str
    range: tuple = None             # readings: their range; a frame input gives bytes instead
    rest: tuple = None
    stuck_after_s: float = None
    recording: str = None           # a path, from the deployment file's folder
    shape: tuple = None             # a frame input: (height, width, channels); None: a reading
    every_ms: float = None          # how often it has something new; None: every tick

    @property
    def is_frame(self):
        return self.shape is not None

    @property
    def _prefix(self):
        return f"inputs.{self.name}."


@dataclass(frozen=True)
class Output(Stated):
    name: str
    classes: tuple = None           # an output that decides; None for one that acts
    rebase_s: float = None
    learns: str = None              # an output that decides: one of LEARNS; None: by its device's kept bytes
    step: float = None              # an output that acts: the share of its error a target removes
    confirm_step: float = 0         # decision 64; 0: a press on a right decision changes nothing
    reader: str = None              # a reader type: its file, or module:Class; None: n³'s standard reader
    reader_args: dict = None
    acts: bool = False              # decision 65: its action changes what its own nodes sense next
    range: tuple = None             # an output that acts: [low, high], whole numbers within ±VALUE_MAX
    safe: int = None
    slew_per_s: float = None        # None: no limit

    @property
    def _prefix(self):
        return f"outputs.{self.name}."


@dataclass(frozen=True)
class Feedback(Stated):
    output: str
    source: str
    class_: str = None              # the class a press names; None: a press says "wrong"
    kind: str = "press"             # press, target or side (bundle.md, 17)
    side_step: float = None         # a side: how far it moves the output, in the output's unit
    delay_s: float = 0              # a press: the longest it comes after what it is about
    worth: int = None               # a press of an output with a reward: what it counts beside what is felt, in its units

    @property
    def _prefix(self):
        return f"feedback.{self.source}."


@dataclass(frozen=True)
class Reward(Stated):
    """What the device feels about an output, and what judges it: of one that decides, a name and a delay alone (16n)."""
    name: str
    output: str
    side_step: float = None         # how far one verdict moves the output, in the output's unit
    acts: tuple = ()                # names: what the device does that it may come to feel
    reads: tuple = ()               # the inputs its critic is told
    delay_s: float = None           # the longest it is felt after the act
    changes: dict = None            # per act, the readings it changes itself; None: learned
    critic: str = None              # a critic: its file, or module:Class; None: n³'s own
    critic_args: dict = None

    @property
    def _prefix(self):
        return f"rewards.{self.name}."


@dataclass(frozen=True)
class Node:
    """A node instance: an intake (its file, or module:Class), the input it reads, its arguments."""
    name: str
    type: str
    input: str
    args: dict


@dataclass(frozen=True)
class Health(Stated):
    commissioning_s: float = None
    mute: str = None
    _prefix = "health."


@dataclass(frozen=True)
class Device(Stated):
    name: str
    inputs: tuple = ()
    outputs: tuple = ()
    bytes: int = None
    kept_bytes: int = None

    @property
    def _prefix(self):
        return f"devices.{self.name}."


@dataclass(frozen=True)
class Deployment:
    project: str
    board: Board
    needs: Needs
    inputs: tuple
    outputs: tuple = ()
    feedback: tuple = ()
    health: Health = Health()
    devices: tuple = None
    nodes: tuple = ()
    rewards: tuple = ()

    def input(self, name):
        return self._find(self.inputs, name, "input")

    def output(self, name):
        return self._find(self.outputs, name, "output")

    def reward_of(self, output):
        """The reward stated for `output`; None without one."""
        return next((reward for reward in self.rewards if reward.output == output), None)

    def device_of(self, name):
        """The device that senses or decides `name`; None when the project states no devices."""
        if self.devices is None:
            return None
        return next(d for d in self.devices if name in d.inputs or name in d.outputs)

    def _find(self, items, name, what):
        for found in items:
            if found.name == name:
                return found
        raise KeyError(f"no {what} {name!r} in the deployment of {self.project}")


def load(path):
    with open(path, "rb") as f:
        return _deployment(tomllib.load(f))


def parse(text):
    return _deployment(tomllib.loads(text))


def _deployment(doc):
    _check_format(doc.get("format"))
    _warn_moved(doc)
    board = doc.get("board", {})
    outputs = tuple(_output(table) for table in doc.get("outputs", []))
    deciding = {output.name for output in outputs if not output.acts}
    deployment = Deployment(
        project=_text(doc, "project", ""),
        board=Board(tick_ms=_positive(board, "tick_ms", "board."),
                    worst_tick_ms=_positive(board, "worst_tick_ms", "board.")),
        needs=Needs(reaction_s=_positive(doc.get("needs", {}), "reaction_s", "needs.")),
        inputs=tuple(_input(table) for table in doc.get("inputs", [])),
        outputs=outputs,
        feedback=tuple(_feedback(table) for table in doc.get("feedback", [])),
        health=_health(doc.get("health", {})),
        devices=None if "devices" not in doc else tuple(_device(table) for table in doc["devices"]),
        nodes=tuple(_node(table) for table in doc.get("nodes", [])),
        rewards=tuple((_outcome if table.get("output") in deciding else _reward)(table) for table in doc.get("rewards", [])))
    tick, worst = deployment.board.tick_ms, deployment.board.worst_tick_ms
    if tick is not None and worst is not None and worst > tick:
        raise ValueError(f"board.worst_tick_ms ({worst}) does not fit board.tick_ms ({tick})")
    _check_boundary(deployment)
    return deployment


def _check_format(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"format must be stated, the file's version as a whole number (this n³ reads {FORMAT}), "
                         f"not {value!r}")
    if value > FORMAT:
        raise ValueError(f"format {value} is newer than this n³ reads ({FORMAT}): build it with a newer n³")


def _warn_moved(doc):
    for (table, key), home in MOVED.items():
        stated = doc.get(table, {})
        if any(key in t for t in (stated if isinstance(stated, list) else [stated]) if isinstance(t, dict)):
            warnings.warn(f"{table}.{key} is no longer n³'s (decision 74): {home}. n³ leaves it alone", MovedKey,
                          stacklevel=4)


def _check_boundary(d):
    """The refusals of spec/deployment.md, "Keys", that span tables: names resolve, each thing in one place."""
    for what, items in (("input", d.inputs), ("output", d.outputs), ("device", d.devices or ())):
        _unique([i.name for i in items], what)
    _unique([n.name for n in (*d.nodes, *d.outputs, *(d.devices or ()))], "node, output or device")
    inputs = {i.name for i in d.inputs}
    for node in d.nodes:
        if node.input not in inputs:
            raise ValueError(f"node {node.name!r} reads input {node.input!r}, which is not stated")
    if d.outputs and not d.inputs:
        raise ValueError(f"output {d.outputs[0].name!r} has no input that could serve it")
    outputs = {o.name: o for o in d.outputs}
    for fb in d.feedback:
        if fb.output not in outputs:
            raise ValueError(f"feedback from {fb.source!r} corrects output {fb.output!r}, which is not stated")
        if outputs[fb.output].acts != (fb.kind != "press"):
            raise ValueError(f"feedback from {fb.source!r} gives a {fb.kind} to {fb.output}: a press corrects an output "
                             "that decides, a target or a side one that acts")
        if fb.kind == "side" and sum(f.kind == "side" and f.output == fb.output for f in d.feedback) > 1:
            raise ValueError(f"{fb.output} has more than one side source")
        if fb.kind != "press":
            continue
        rewarded = d.reward_of(fb.output) is not None
        if rewarded != (fb.worth is not None):
            raise ValueError(f"feedback.{fb.source}.worth " + (
                f"must be stated: how much a word from {fb.source!r} counts beside what is felt about {fb.output}, in units of "
                "its reward" if rewarded else f"is for a press on an output with a reward, which {fb.output} has not"))
        classes = outputs[fb.output].classes
        if fb.class_ is not None and fb.class_ not in classes:
            raise ValueError(f"feedback from {fb.source!r} names class {fb.class_!r}, not one of {fb.output}'s "
                             f"{list(classes)}")
        if fb.class_ is None and len(classes) != 2 and not rewarded:
            raise ValueError(f"feedback from {fb.source!r} says \"wrong\", which names a class only for an output of "
                             f"two; {fb.output} has {len(classes)}: state the class its press names")
    _check_rewards(d, outputs)
    if d.devices is None:
        return
    for what, stated, placed in (("input", d.inputs, [n for dev in d.devices for n in dev.inputs]),
                                 ("output", d.outputs, [n for dev in d.devices for n in dev.outputs])):
        names = {i.name for i in stated}
        for name in placed:
            if name not in names:
                raise ValueError(f"a device names {what} {name!r}, which is not stated")
            if placed.count(name) > 1:
                raise ValueError(f"{what} {name!r} is on two devices")
        unplaced = sorted(names - set(placed))
        if unplaced:
            raise ValueError(f"{what} {unplaced[0]!r} is on no device")
    for device in d.devices:
        acting = [o for o in device.outputs if outputs[o].acts]
        if acting and device.kept_bytes == 0:
            raise ValueError(f"{acting[0]} acts on {device.name}, which keeps no bytes for its rows (kept_bytes is 0; "
                             "decision 65)")


READING_MAX = 2 ** 21 - 1           # a reading a critic is told (critics/reward.md, 4)


def _check_rewards(d, outputs):
    _unique([r.name for r in d.rewards], "reward")
    inputs = {i.name: i for i in d.inputs}
    for reward in d.rewards:
        who, output = f"reward {reward.name!r}", outputs.get(reward.output)
        if output is None:
            raise ValueError(f"{who} judges output {reward.output!r}, which is not stated")
        if sum(r.output == reward.output for r in d.rewards) > 1:
            raise ValueError(f"{reward.output} has more than one reward")
        if not output.acts:
            _check_learns_worth(output, who)
            continue
        for fb in d.feedback:
            if fb.output == reward.output and fb.kind == "side" and fb.side_step != reward.side_step:
                raise ValueError(f"{who} moves {reward.output} by a side_step of {reward.side_step} and {fb.source!r} by "
                                 f"{fb.side_step}: an output has one")
        for name in reward.reads:
            if name not in inputs or inputs[name].is_frame:
                raise ValueError(f"{who} reads {name!r}, which is not an input of readings")
            if max(abs(end) for end in inputs[name].range) > READING_MAX:
                raise ValueError(f"{who} reads {name!r}, of range {list(inputs[name].range)}; a critic is told readings within "
                                 f"±{READING_MAX}")
        _check_acts(d, reward, who)


def _check_learns_worth(output, who):
    """An output that decides and has a reward learns what each class is worth (arithmetic.md, 16n), and in no other way."""
    for key, stated, unless in (("rebase_s", output.rebase_s, "leave it out, or 0"), ("confirm_step", output.confirm_step, "leave it out"),
                                ("learns", output.learns == "natural", 'leave it out, or "corrections": it does not learn as "natural"')):
        if stated:
            raise ValueError(f"outputs.{output.name}.{key} is not for an output with a reward ({who}): {unless}")


def _check_acts(d, reward, who):
    """Its acts are its device's, each of one reward; and what they change are readings it reads."""
    device = d.device_of(reward.output) if d.devices and any(reward.output in dev.outputs for dev in d.devices) else None
    beside = [r for r in d.rewards if device is None or r.output in device.outputs]
    _unique([act for r in beside for act in r.acts], "act")
    for name in reward.reads:
        if device is not None and name not in device.inputs:
            raise ValueError(f"{who} reads {name!r}, which is not an input of {device.name}, the device of {reward.output}")
    for act, changed in (reward.changes or {}).items():
        if act not in reward.acts:
            raise ValueError(f"{who} says what {act!r} changes, which is none of its acts {list(reward.acts)}")
        for name in changed:
            if name not in reward.reads:
                raise ValueError(f"{who}: {act!r} changes {name!r}, which it does not read")
    left_out = [act for act in reward.acts if reward.changes is not None and act not in reward.changes]
    if left_out:
        raise ValueError(f"{who} says what some acts change and not {left_out[0]!r}: state it, [] when it changes nothing")


def _unique(names, what):
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{what} {name!r} is stated twice")


def _input(table):
    name = _text(table, "name", "inputs.")
    where = f"inputs.{name}."
    shape = _shape(table, where)
    if shape is not None:
        if table.get("range") is not None:
            raise ValueError(f"{where}range is for an input of readings; this one gives frames of shape {list(shape)}")
        rest = _range(table, "rest", where)
        if rest is not None and not 0 <= rest[0] <= rest[1] <= 255:
            raise ValueError(f"{where}rest {list(rest)} must be a [low, high] within 0 to 255 for a frame input")
    else:
        low_high = _range(table, "range", where, required=True)
        rest = _range(table, "rest", where)
        if rest is not None and not low_high[0] <= rest[0] <= rest[1] <= low_high[1]:
            raise ValueError(f"{where}rest {list(rest)} must be a [low, high] within range {list(low_high)}")
    recording = table.get("recording")
    if recording is not None:
        recording = _text(table, "recording", where)
    return Input(name=name, kind=_text(table, "kind", where), range=low_high if shape is None else None, rest=rest,
                 stuck_after_s=_positive(table, "stuck_after_s", where), recording=recording, shape=shape,
                 every_ms=_positive(table, "every_ms", where))


LEARNS = ("natural", "corrections")  # how an output that decides learns (arithmetic.md, 16f and 16e)
VALUE_MAX = 32767                   # an acting output's values (bundle.md, 18)


def _output(table):
    name = _text(table, "name", "outputs.")
    where = f"outputs.{name}."
    step = _share(table, "step", where, zero=False)
    confirm_step = _share(table, "confirm_step", where, zero=True)
    reader = None if table.get("reader") is None else _type_reference(table, "reader", where)
    acts = table.get("acts", False)
    if not isinstance(acts, bool):
        raise ValueError(f"{where}acts must be true or false, not {acts!r}")
    common = dict(name=name, rebase_s=_number(table, "rebase_s", where, zero=True), step=step,
                  confirm_step=0 if confirm_step is None else confirm_step, reader=reader,
                  reader_args=_arguments(table, "reader_args", where))
    if not acts:
        for key in ("range", "safe", "slew_per_s"):
            if key in table:
                raise ValueError(f"{where}{key} is for an output that acts (acts = true)")
        if step is not None:
            raise ValueError(f"{where}step is for an output that acts; the reader of one that decides sizes its own steps "
                             "(arithmetic.md, 16e): leave it out")
        learns = table.get("learns")
        if learns not in (None, *LEARNS):
            raise ValueError(f"{where}learns must be one of {', '.join(map(repr, LEARNS))}, not {learns!r}")
        return Output(learns=learns, classes=_texts(table, "classes", where, at_least=2, at_most=255, required=True), **common)
    for key in ("classes", "confirm_step", "learns"):
        if key in table:
            raise ValueError(f"{where}{key} is for an output that decides; this one acts")
    low_high = _range(table, "range", where, required=True)
    if not -VALUE_MAX <= low_high[0] < low_high[1] <= VALUE_MAX:
        raise ValueError(f"{where}range must lie within ±{VALUE_MAX}, low below high, not {list(low_high)}")
    safe = table.get("safe")
    if isinstance(safe, bool) or not isinstance(safe, int) or not low_high[0] <= safe <= low_high[1]:
        raise ValueError(f"{where}safe must be stated, a whole number within range {list(low_high)}, not {safe!r}")
    if not common["rebase_s"]:
        raise ValueError(f"{where}rebase_s must be stated above 0 for an output that acts: its gate's window")
    return Output(acts=True, range=low_high, safe=safe, slew_per_s=_positive(table, "slew_per_s", where), **common)


def _node(table):
    name = _text(table, "name", "nodes.")
    where = f"nodes.{name}."
    return Node(name=name, type=_type_reference(table, "type", where), input=_text(table, "input", where),
                args=_arguments(table, "args", where))


def _type_reference(table, key, where):
    reference = _text(table, key, where)
    place, colon, cls = reference.partition(":")
    dotted = "." in place                                                # module:Class, as before a file could be named alone
    names = place.split("." if dotted else "/")
    if (place.endswith(".py") or not all(name.isidentifier() for name in names)
            or (colon and not cls.isidentifier()) or (dotted and not colon)):
        raise ValueError(f"{where}{key} is the path of a Python file from this one, without .py (\"intakes/light\", or "
                         f"\"intakes/light:Quick\" when it holds several), or module:Class, not {reference!r}")
    return reference


def _arguments(table, key, where):
    args = table.get(key, {})
    if not isinstance(args, dict):
        raise ValueError(f"{where}{key} must be a table of the type's arguments, not {args!r}")
    return dict(args)


FEEDBACK_KINDS = ("press", "target", "side")
WORTH_MAX = 1023                    # what a word counts, in units of reward (arithmetic.md, 16n)


def _feedback(table):
    source = _text(table, "from", "feedback.")
    where = f"feedback.{source}."
    named = None if table.get("class") is None else _text(table, "class", where)
    kind = table.get("kind", "press")
    if kind not in FEEDBACK_KINDS:
        raise ValueError(f"{where}kind must be one of {list(FEEDBACK_KINDS)}, not {kind!r}")
    side_step = _positive(table, "side_step", where)
    if kind == "side" and side_step is None:
        raise ValueError(f"{where}side_step must be stated for a side: how far it moves the output")
    if kind != "side" and side_step is not None:
        raise ValueError(f"{where}side_step is for a side source")
    if kind != "press" and "class" in table:
        raise ValueError(f"{where}class is for a press; a {kind} names no class")
    if kind != "press" and "delay_s" in table:
        raise ValueError(f"{where}delay_s is for a press; a {kind} is about the last tick")
    if kind != "press" and "worth" in table:
        raise ValueError(f"{where}worth is for a press on an output with a reward")
    worth = table.get("worth")
    if worth is not None and (isinstance(worth, bool) or not isinstance(worth, int) or not 1 <= worth <= WORTH_MAX):
        raise ValueError(f"{where}worth must be a whole number from 1 to {WORTH_MAX}, in units of the output's reward, not {worth!r}")
    return Feedback(output=_text(table, "output", where), source=source, class_=named, kind=kind,
                    side_step=side_step, delay_s=_number(table, "delay_s", where, zero=True) or 0, worth=worth)


def _outcome(table):
    """The reward of an output that decides."""
    name = _text(table, "name", "rewards.")
    where = f"rewards.{name}."
    for key in table:
        if key not in ("name", "output", "delay_s"):
            raise ValueError(f"{where}{key} is for the reward of an output that acts; {table['output']} decides, and learns what each "
                             "of its classes is worth from name, output and delay_s alone (arithmetic.md, 16n)")
    delay_s = _positive(table, "delay_s", where)
    if delay_s is None:
        raise ValueError(f"{where}delay_s must be stated above 0: for how long what is felt after a choice is taken as its own")
    return Reward(name=name, output=table["output"], delay_s=delay_s)


def _reward(table):
    name = _text(table, "name", "rewards.")
    where = f"rewards.{name}."
    side_step = _positive(table, "side_step", where)
    if side_step is None:
        raise ValueError(f"{where}side_step must be stated: how far one verdict moves the output")
    critic = None if table.get("critic") is None else _type_reference(table, "critic", where)
    if critic is None and "critic_args" in table:
        raise ValueError(f"{where}critic_args is for a critic of the project's own (critic)")
    return Reward(name=name, output=_text(table, "output", where), side_step=side_step,
                  acts=_texts(table, "acts", where, at_most=255, required=True),
                  reads=() if table.get("reads") == [] else _texts(table, "reads", where) or (),
                  delay_s=_number(table, "delay_s", where, zero=True), changes=_changes(table, where), critic=critic,
                  critic_args=_arguments(table, "critic_args", where))


def _changes(table, where):
    value = table.get("changes")
    if value is None:
        return None
    if not isinstance(value, dict) or not all(isinstance(names, list) and all(isinstance(n, str) for n in names)
                                              for names in value.values()):
        raise ValueError(f"{where}changes must name, for each act, the readings it changes itself, {{ act = [\"reading\"] }}, not "
                         f"{value!r}")
    return {act: tuple(names) for act, names in value.items()}


HEALTH_MUTES = ("night", "day")


def _health(table):
    mute = table.get("mute")
    if mute is not None:
        if mute not in HEALTH_MUTES:
            raise ValueError(f'health.mute must be "night" or "day", not {mute!r}')
        if table.get("commissioning_s") is None:
            raise ValueError("health.mute is a mute without health: health.commissioning_s is not stated")
    return Health(commissioning_s=_positive(table, "commissioning_s", "health."), mute=mute)


def _device(table):
    name = _text(table, "name", "devices.")
    where = f"devices.{name}."
    return Device(name=name, inputs=_texts(table, "inputs", where) or (), outputs=_texts(table, "outputs", where) or (),
                  bytes=_whole(table, "bytes", where, least=1),
                  kept_bytes=_whole(table, "kept_bytes", where, least=0))


def _texts(table, key, where, at_least=1, at_most=None, required=False):
    value = table.get(key)
    if value is None and not required:
        return None
    limit = f"{at_least} to {at_most}" if at_most else f"at least {at_least}"
    if (not isinstance(value, list) or not at_least <= len(value) <= (at_most or len(value))
            or not all(isinstance(v, str) and v for v in value) or len(set(value)) != len(value)):
        raise ValueError(f"{where}{key} must be a list of {limit} different texts, not {value!r}")
    return tuple(value)


def _whole(table, key, where, least):
    value = table.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise ValueError(f"{where}{key} must be a whole number of at least {least}, not {value!r}")
    return value


def _text(table, key, where):
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}{key} must be stated, as text")
    return value


def _share(table, key, where, zero):
    """A share of the error, at most 1."""
    value = _number(table, key, where, zero)
    if value is not None and value > 1:
        raise ValueError(f"{where}{key} must be at most 1 (the whole error), not {value!r}")
    return value


def _positive(table, key, where):
    return _number(table, key, where, zero=False)


def _number(table, key, where, zero):
    value = table.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0 or (value == 0 and not zero):
        raise ValueError(f"{where}{key} must be a {'number of at least 0' if zero else 'positive number'}, "
                         f"not {value!r}")
    return value


SHAPE_MAX = 65535


def _shape(table, where):
    value = table.get("shape")
    if value is None:
        return None
    if (not isinstance(value, list) or len(value) != 3 or not all(
            isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= SHAPE_MAX for v in value)):
        raise ValueError(f"{where}shape must be [height, width, channels], three whole numbers 1 to {SHAPE_MAX}, "
                         f"not {value!r}")
    return tuple(value)


def _range(table, key, where, required=False):
    value = table.get(key)
    if value is None and not required:
        return None
    if (not isinstance(value, list) or len(value) != 2 or not all(isinstance(v, int) and not isinstance(v, bool)
                                                                  for v in value) or value[0] > value[1]):
        raise ValueError(f"{where}{key} must be [low, high], two whole numbers with low <= high, not {value!r}")
    return tuple(value)
