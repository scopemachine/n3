"""A project's deployment file (spec/deployment.md): what the project states, from which n³'s tools derive its
settings. n³ reads only its own keys and leaves the project's alone; a value the project has not stated is None, and
`require` refuses to go on without it rather than fall back on a default."""
import tomllib
from dataclasses import dataclass

from n3.front import check_name

FORMAT = 0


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
    target: str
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
    range: tuple
    rest: tuple = None
    stuck_after_s: float = None

    @property
    def _prefix(self):
        return f"inputs.{self.name}."


@dataclass(frozen=True)
class Output(Stated):
    name: str
    classes: tuple
    rebase_s: float = None

    @property
    def _prefix(self):
        return f"outputs.{self.name}."


@dataclass(frozen=True)
class Feedback(Stated):
    output: str
    source: str
    per_day: float = None

    @property
    def _prefix(self):
        return f"feedback.{self.source}."


@dataclass(frozen=True)
class Health(Stated):
    report: str = None
    commissioning_s: float = None
    _prefix = "health."


@dataclass(frozen=True)
class Device(Stated):
    name: str
    inputs: tuple = ()
    outputs: tuple = ()
    bytes: int = None
    tick_share: float = None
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
    plugins: tuple = None

    def input(self, name):
        return self._find(self.inputs, name, "input")

    def output(self, name):
        return self._find(self.outputs, name, "output")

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
    if doc.get("format") != FORMAT:
        raise ValueError(f"format must be {FORMAT} (draft), not {doc.get('format')!r}")
    board = doc.get("board", {})
    deployment = Deployment(
        project=_text(doc, "project", ""),
        board=Board(target=_text(board, "target", "board."), tick_ms=_positive(board, "tick_ms", "board."),
                    worst_tick_ms=_positive(board, "worst_tick_ms", "board.")),
        needs=Needs(reaction_s=_positive(doc.get("needs", {}), "reaction_s", "needs.")),
        inputs=tuple(_input(table) for table in doc.get("inputs", [])),
        outputs=tuple(_output(table) for table in doc.get("outputs", [])),
        feedback=tuple(_feedback(table) for table in doc.get("feedback", [])),
        health=_health(doc.get("health", {})),
        devices=None if "devices" not in doc else tuple(_device(table) for table in doc["devices"]),
        plugins=_plugins(doc))
    tick, worst = deployment.board.tick_ms, deployment.board.worst_tick_ms
    if tick is not None and worst is not None and worst > tick:
        raise ValueError(f"board.worst_tick_ms ({worst}) does not fit board.tick_ms ({tick})")
    _check_boundary(deployment)
    return deployment


def _check_boundary(d):
    """The refusals of spec/deployment.md, "Keys", that span tables: names resolve, each thing in one place."""
    for what, items in (("input", d.inputs), ("output", d.outputs), ("device", d.devices or ())):
        _unique([i.name for i in items], what)
    if d.outputs and not d.inputs:
        raise ValueError(f"output {d.outputs[0].name!r} has no input that could serve it")
    outputs = {o.name for o in d.outputs}
    for fb in d.feedback:
        if fb.output not in outputs:
            raise ValueError(f"feedback from {fb.source!r} corrects output {fb.output!r}, which is not stated")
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


def _unique(names, what):
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"{what} {name!r} is stated twice")


def _input(table):
    name = _text(table, "name", "inputs.")
    where = f"inputs.{name}."
    low_high = _range(table, "range", where, required=True)
    rest = _range(table, "rest", where)
    if rest is not None and not low_high[0] <= rest[0] <= rest[1] <= low_high[1]:
        raise ValueError(f"{where}rest {list(rest)} must be a [low, high] within range {list(low_high)}")
    return Input(name=name, kind=_text(table, "kind", where), range=low_high, rest=rest,
                 stuck_after_s=_positive(table, "stuck_after_s", where))


def _output(table):
    name = _text(table, "name", "outputs.")
    where = f"outputs.{name}."
    return Output(name=name, classes=_texts(table, "classes", where, at_least=2, at_most=255, required=True),
                  rebase_s=_number(table, "rebase_s", where, zero=True))


def _feedback(table):
    source = _text(table, "from", "feedback.")
    where = f"feedback.{source}."
    return Feedback(output=_text(table, "output", where), source=source,
                    per_day=_positive(table, "per_day", where))


def _health(table):
    report = table.get("report")
    if report is not None:
        report = _text(table, "report", "health.")
    return Health(report=report, commissioning_s=_positive(table, "commissioning_s", "health."))


def _device(table):
    name = _text(table, "name", "devices.")
    where = f"devices.{name}."
    share = _positive(table, "tick_share", where)
    if share is not None and share > 1:
        raise ValueError(f"{where}tick_share must be at most 1, not {share!r}")
    return Device(name=name, inputs=_texts(table, "inputs", where) or (), outputs=_texts(table, "outputs", where) or (),
                  bytes=_whole(table, "bytes", where, least=1), tick_share=share,
                  kept_bytes=_whole(table, "kept_bytes", where, least=0))


def _plugins(doc):
    names = _texts(doc, "plugins", "")
    for name in names or ():
        check_name(name)
    return names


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


def _range(table, key, where, required=False):
    value = table.get(key)
    if value is None and not required:
        return None
    if (not isinstance(value, list) or len(value) != 2 or not all(isinstance(v, int) and not isinstance(v, bool)
                                                                  for v in value) or value[0] > value[1]):
        raise ValueError(f"{where}{key} must be [low, high], two whole numbers with low <= high, not {value!r}")
    return tuple(value)
