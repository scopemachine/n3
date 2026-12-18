"""The contract a project's node and reader types and n³'s plug-ins are written against, version 1 (spec/deployment.md,
"Node types" and "Reader types"; docs/architecture.md, 14). Until v1 is frozen (decision 19), V1 is the contract as it
stands.

    NodeV1       a node type: what it reads, its sample of a reading, its front, what it is fitted on
    FrontV1      a front: build composes n³'s operations (ops, OpsV1) on its input, traced into a graph
    Reading      the input a node type accepts: a kind and a range of readings
    Frame        the input a node type accepts: a kind and a shape, frames as they are
    Build        what a node type may depend on while it is built
    ReaderV1     a reader type: the nodes it hears, how it learns, its readout before any feedback
    Natural      a reader that learns from every tick's statistics (decision 36)
    Corrections  a reader that learns from its mistakes alone, by a step
    ReaderBuild  what a reader type may depend on while it is built
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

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
    """What a node type sees while one of its instances is built."""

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


class NodeV1(ABC):
    """A node type. A subclass states `reads` (Reading or Frame) and gives `front`, and `sample` for a Reading;
    n³ derives the rest of the node."""
    reads: Reading

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        abstract = getattr(getattr(cls, "front", None), "__isabstractmethod__", False)
        if not abstract and not isinstance(getattr(cls, "reads", None), (Reading, Frame)):
            raise TypeError(f"node type {cls.__name__} states what it reads: reads = Reading(kind, range) or Frame(kind, shape)")

    @staticmethod
    def has_sample(instance):
        """Whether the instance's type gives a sample of its own (a Reading needs one, a Frame takes none)."""
        given = getattr(type(instance), "sample", None)
        return callable(given) and getattr(NodeV1, "sample", None) is not given

    def sample(self, reading):
        """The front's input byte, 0 to 255, for one reading within `reads.range` (a Reading only)."""
        raise NotImplementedError(f"{type(self).__name__} gives no sample of a reading")

    @abstractmethod
    def front(self, build):
        """A FrontV1."""

    def experience(self, build):
        """The readings the node is fitted on; by default its input's recording."""
        return build.recording()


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

    def __init__(self, tick_s, name, classes, units, standard_learning, other_units=None):
        self.tick_s, self.name, self.classes = tick_s, name, tuple(classes or ())
        self.nodes, self.other_nodes = tuple(units), tuple(other_units or ())  # its device's; the project's others
        self.units = {**units, **(other_units or {})}
        self._standard_learning = standard_learning

    def standard_learning(self):
        """n³'s choice (decision 36): Natural with kept bytes, Corrections by outputs.step without."""
        return self._standard_learning()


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
