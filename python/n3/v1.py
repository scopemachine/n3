"""The contract a project's node and reader types and n³'s plug-ins are written against, version 1 (spec/deployment.md,
"Intakes" and "Reader types"; docs/architecture.md, 14). Until v1 is frozen (decision 19), V1 is the contract as it
stands.

    Intake       how a project takes in what a sensor says: what it takes, what it computes of it (n³'s operations, or a
                 core in C), what it grows up on
    Reading      what an intake takes: a kind and a range of readings
    Frame        what an intake takes: a kind and a shape, frames as they are
    Build        what an intake may depend on while it is built
    NodeV1       an intake as it was written before Intake: reads, and a front
    FrontV1      a front: build composes n³'s operations (ops, OpsV1) on its input, traced into a graph
    ReaderV1     a reader type: the nodes it hears, how it learns, its readout before any feedback
    Natural      a reader that learns from every tick's statistics (decision 36)
    Corrections  a reader that learns from its mistakes alone, by a step
    ReaderBuild  what a reader type may depend on while it is built
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from n3 import ops


@dataclass(frozen=True)
class Reading:
    kind: str
    range: tuple                    # (low, high), whole numbers, as the deployment file states an input's

    def __post_init__(self):
        object.__setattr__(self, "range", tuple(self.range))


@dataclass(frozen=True)
class Frame:
    kind: str
    shape: tuple                    # (height, width, channels), as the deployment file states an input's

    def __post_init__(self):
        object.__setattr__(self, "shape", tuple(self.shape))


class Build:
    """What an intake sees while it is built."""

    def __init__(self, tick_s, input_name, recording, reaction_s=None):
        self.tick_s, self.input = tick_s, input_name
        self.reaction_s = reaction_s
        self._recording = recording

    def recording(self):
        """The readings recorded on the instance's input (inputs.recording, or those the build was handed)."""
        return self._recording()


class FrontV1:
    """A front and its parameters. A front class gives `build`, which composes n³'s operations (`n3.v1.ops`, OpsV1) on
    its input of `shape`; n³ traces it into a graph front (spec/ops.md). A front class may instead give `make`, for a
    front plug-in of its own (spec/front.md), the escape hatch for a computation outside the operations."""
    shape = (1, 1, 1)               # the input's height, width and channels

    def build(self, x):
        """{port name: value}, in port order, from the input value x."""
        raise NotImplementedError(f"{type(self).__name__} gives build (or make)")

    def make(self):
        """(the front, its port segments), as n3.node.build_node takes them."""
        from n3.front import make_front
        from n3.graph import GRAPH
        traced = ops.trace(self.build, self.shape)
        return make_front(GRAPH, traced.graph), traced.segments

    def made_on(self, experience):
        """`make`, for a front that finds its scales on what the node grows up on (the front's input, n x shape)."""
        return self.make()


class _Perceives:
    """What an intake and a NodeV1 have in common: a sample of a reading, and what it grows up on."""

    @staticmethod
    def has_sample(instance):
        """Whether the instance's type gives a sample of its own (a Reading needs one, a Frame takes none)."""
        return type(instance).sample is not _Perceives.sample

    def sample(self, reading):
        """The byte it computes on, 0 to 255, for one reading within its range (a Reading only)."""
        raise NotImplementedError(f"{type(self).__name__} gives no sample of a reading")

    def experience(self, build):
        """The readings, or frames, it is fitted on; by default its input's recording."""
        return build.recording()


class Intake(_Perceives):
    """How a project takes in what a sensor says. A subclass states what it `takes` (Reading or Frame), with `sample` for a
    Reading, and computes in one of two ways:

      with n³'s operations: a method runs(self, x, build) -> {name: value}, composing n3.v1.ops on its input
      in C of its own:      core = "<name>.c", the file beside the class (n3_core.h), and by the names in its struct:
                              gives     {name: how many units}; the units of a name share a scale
                              settings  {name: a number or an array}: what it is told once
                              keeps     {name: how many}, from 0, or {name: an array}, from its values: what it keeps from
                                        one tick to the next

    Each is an attribute, of the class or set by __init__; gives, settings and keeps may be methods of the build."""
    takes = None
    runs = None
    core = None
    gives = settings = keeps = None

    def front(self, build):
        """Its computation, a FrontV1."""
        who = type(self).__name__
        if (self.runs is None) == (self.core is None):
            raise ValueError(f"{who} computes with n³'s operations (runs) or in C (core): one of the two, not "
                             f"{'neither' if self.runs is None else 'both'}")
        if not isinstance(self.takes, (Reading, Frame)):
            raise ValueError(f"{who} states what it takes: takes = Reading(kind, range) or Frame(kind, shape)")
        if self.runs is not None:
            stated = [part for part in ("gives", "settings", "keeps") if getattr(self, part) is not None]
            if stated:
                raise ValueError(f"{who} states {' and '.join(stated)}, which only a core in C reads; what runs returns says the rest")
            return _Composed(self, build)
        return _InC(self, build)

    def try_on(self, inputs, tick_s):
        """{name: (n, units)}: what it gives for readings, or frames, run in order from the start, on a tick of `tick_s`
        seconds. For a project's tests."""
        import numpy as np
        from n3.front import run_front
        front = self.front(Build(tick_s, None, None))
        made, _ = front.make()
        x = inputs if isinstance(self.takes, Frame) else [[[self.sample(reading)]] for reading in inputs]
        units = np.hstack(run_front(made, np.asarray(x, np.uint8)))
        names, counts = zip(*front.told())
        return dict(zip(names, np.split(units, np.cumsum(counts)[:-1], axis=1)))


class _Composed(FrontV1):
    """An intake's `runs`, traced."""

    def __init__(self, intake, context):
        self._intake, self._context = intake, context
        self.shape = _shape(intake.takes)

    def build(self, x):
        return self._intake.runs(x, self._context)

    def told(self):
        """[(name, units)], in order."""
        named = []

        def build(x):
            ports = self.build(x)
            named.extend(ports)
            return ports
        return list(zip(named, (sum(s[0] for s in port) for port in ops.trace(build, self.shape).segments)))


class _InC(FrontV1):
    """An intake's core (n3.core), told what the intake states."""

    def __init__(self, intake, context):
        from n3.core import Stated
        who, core = type(intake).__name__, intake.core
        if not isinstance(core, str):
            raise ValueError(f'{who}: core is the name of the C file beside it, core = "<name>.c", not {core!r}')
        self.shape, self._path = _shape(intake.takes), _folder(intake) / core
        self._stated = Stated(who, self.shape, *(self._part(getattr(intake, part), context)
                                                 for part in ("gives", "keeps", "settings")))

    @staticmethod
    def _part(value, context):
        return (value(context) if callable(value) else value) or {}

    def told(self):
        from n3.core import core_at
        return [(member.name, self._stated.gives[member.name]) for member in core_at(self._path).gives]

    def make(self):
        from n3.core import opened
        front = opened(self._path, self._stated)
        return front, tuple([(port.units, 1.0, port.largest)] for port in front.declared.ports)

    def made_on(self, experience):
        from n3.core import fitted
        return fitted(self._path, self._stated, experience)


def _shape(takes):
    return takes.shape if isinstance(takes, Frame) else FrontV1.shape


def _folder(intake):
    """Where the class that states the core stands."""
    import sys
    stating = next((c for c in type(intake).__mro__ if "core" in vars(c) and c is not Intake), type(intake))
    return Path(sys.modules[stating.__module__].__file__).resolve().parent


class NodeV1(_Perceives, ABC):
    """An intake as it was written before Intake. A subclass states `reads` (Reading or Frame) and gives `front`, and
    `sample` for a Reading; n³ derives the rest of the node."""
    reads: Reading
    takes = property(lambda self: self.reads)

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        abstract = getattr(getattr(cls, "front", None), "__isabstractmethod__", False)
        if not abstract and not isinstance(getattr(cls, "reads", None), (Reading, Frame)):
            raise TypeError(f"node type {cls.__name__} states what it reads: reads = Reading(kind, range) or Frame(kind, shape)")

    @abstractmethod
    def front(self, build):
        """A FrontV1."""


@dataclass(frozen=True)
class Natural:
    rebase_s: float = 0             # the time constant of its running statistics; 0: not rebased

    def __post_init__(self):
        if not self.rebase_s >= 0:
            raise ValueError(f"a reader's rebase_s is 0 or more seconds, not {self.rebase_s!r}")


@dataclass(frozen=True)
class Corrections:
    step: float                     # the share of the error a correction removes, 0 < step <= 1
    rebase_s: float = 0
    confirm_step: float = 0         # the share a press on a right decision removes (decision 64); 0: none

    def __post_init__(self):
        if not 0 < self.step <= 1:
            raise ValueError(f"a reader of corrections takes a step of 0 < step <= 1, not {self.step!r}")
        if not 0 <= self.confirm_step <= 1:
            raise ValueError(f"a reader of corrections takes a confirm step of 0 to 1, not {self.confirm_step!r}")
        Natural(self.rebase_s)


class ReaderBuild:
    """What a reader type sees while the reader of one output is built; an output that acts has no classes."""

    def __init__(self, tick_s, name, classes, units, standard_learning, other_units=None, features=None):
        self.tick_s, self.name, self.classes = tick_s, name, tuple(classes or ())
        self.nodes, self.other_nodes = tuple(units), tuple(other_units or ())  # its device's; the project's others
        self.units = {**units, **(other_units or {})}
        self._standard_learning, self._features = standard_learning, features

    def standard_learning(self):
        """n³'s choice (decision 36): Natural with kept bytes, Corrections by outputs.step without."""
        return self._standard_learning()

    def features(self, node, readings):
        """(n, units): what a reader hears of `node`, by name, over n readings (or frames) of the node's input run in
        order from a fresh state: how far each unit lies from its usual value, in 1/64 of its usual spread, before any
        rebasing (arithmetic.md, 7b). What a born readout is worked out from."""
        return self._features(node, readings)


class ReaderV1:
    """A reader type. Every member is optional: ReaderV1 itself is n³'s standard reader."""

    def hears(self, build):
        """The names of the nodes it reads, each once, at least one: its device's (build.nodes), and, experimental,
        those of the project's other devices (build.other_nodes), heard by message (arithmetic.md, 16h)."""
        return build.nodes

    def learning(self, build):
        """Natural or Corrections."""
        return build.standard_learning()

    def readout(self, build):
        """(weights, bias), int8 features x classes and int32 per class; None: empty."""
        return None
