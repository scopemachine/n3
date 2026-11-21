"""A project's deployment file (spec/deployment.md): what the project states, from which n³'s tools derive its
settings. n³ reads only its own keys and leaves the project's alone; a value the project has not stated is None, and
`require` refuses to go on without it rather than fall back on a default."""
import tomllib
from dataclasses import dataclass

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
class Deployment:
    project: str
    board: Board
    needs: Needs
    inputs: tuple

    def input(self, name):
        for found in self.inputs:
            if found.name == name:
                return found
        raise KeyError(f"no input {name!r} in the deployment of {self.project}")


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
        inputs=tuple(_input(table) for table in doc.get("inputs", [])))
    tick, worst = deployment.board.tick_ms, deployment.board.worst_tick_ms
    if tick is not None and worst is not None and worst > tick:
        raise ValueError(f"board.worst_tick_ms ({worst}) does not fit board.tick_ms ({tick})")
    names = [i.name for i in deployment.inputs]
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"input {name!r} is stated twice")
    return deployment


def _input(table):
    name = _text(table, "name", "inputs.")
    where = f"inputs.{name}."
    low_high = _range(table, "range", where, required=True)
    rest = _range(table, "rest", where)
    if rest is not None and not low_high[0] <= rest[0] <= rest[1] <= low_high[1]:
        raise ValueError(f"{where}rest {list(rest)} must be a [low, high] within range {list(low_high)}")
    return Input(name=name, kind=_text(table, "kind", where), range=low_high, rest=rest,
                 stuck_after_s=_positive(table, "stuck_after_s", where))


def _text(table, key, where):
    value = table.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}{key} must be stated, as text")
    return value


def _positive(table, key, where):
    value = table.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"{where}{key} must be a positive number, not {value!r}")
    return value


def _range(table, key, where, required=False):
    value = table.get(key)
    if value is None and not required:
        return None
    if (not isinstance(value, list) or len(value) != 2 or not all(isinstance(v, int) and not isinstance(v, bool)
                                                                  for v in value) or value[0] > value[1]):
        raise ValueError(f"{where}{key} must be [low, high], two whole numbers with low <= high, not {value!r}")
    return tuple(value)
