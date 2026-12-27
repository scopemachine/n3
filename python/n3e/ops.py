"""n³'s operations, OpsV1 and OpsV2 (spec/ops.md, 7), as an intake composes them: each call adds an operation to
the graph of its inputs and gives its value. Nothing is computed while tracing; ranges, shapes and storage are
derived as the graph grows, so an operation the rules refuse is refused where it is written.

  Graph      a graph being traced, from its input value
  trace      build(x) -> the traced graph and its ports' segments
  front      the same, as a front
  scale, sub, absdiff, positive, concat, leaky, conv2d, maxpool2, sum_space, avgpool2, delay, resample    the ops
"""
from dataclasses import dataclass

import numpy as np

from n3e import graph as g
from n3e.front import make_front


class Value:
    """A value of a graph being traced: its number, shape, range, storage and, on the host, the real value of one
    unit and its segments (spec/ops.md, 9)."""

    def __init__(self, owner, index, shape, lo, hi, unit, segments=None):
        self.graph, self.index, self.shape, self.range = owner, index, tuple(shape), (lo, hi)
        self.storage, self.unit = g.storage_of(lo, hi), unit
        self.segments = segments or ((self.size, unit, hi),)

    @property
    def size(self):
        return self.shape[0] * self.shape[1] * self.shape[2]

    @property
    def lo(self):
        return self.range[0]

    @property
    def hi(self):
        return self.range[1]

    def __repr__(self):
        return f"Value({self.index}, {self.shape}, {self.range}, {self.storage})"


class Graph:
    """A graph being traced. `input` is value 0, the front's input bytes."""

    def __init__(self, shape):
        shape = tuple(shape)
        if len(shape) != 3 or not all(1 <= s <= g.SIDE_MAX for s in shape):
            raise ValueError(f"an input shape is three sides of 1 to {g.SIDE_MAX}, not {shape}")
        self.input_shape, self._ops, self._ports = shape, [], ()
        self.input = Value(self, 0, shape, *g.INPUT_RANGE, unit=1.0)

    def add(self, code, inputs, attrs, unit, segments=None):
        if any(v.graph is not self for v in inputs):
            raise ValueError(f"{g.NAMES[code]} takes values of its own graph")
        if len(self._ops) == g.MAX_OPS:
            raise ValueError(f"a graph holds at most {g.MAX_OPS} operations")
        d = g.derive(code, inputs, attrs)
        number = len(self._ops) + 1
        self._ops.append(g.Op(code, tuple(v.index for v in inputs), attrs, d.shape, d.lo, d.hi,
                              g.storage_of(d.lo, d.hi), d.cost, d.state, number))
        return Value(self, number, d.shape, d.lo, d.hi, unit, segments)

    def ports(self, **named):
        """The ports, by name, in order: port k + 1 is the k-th."""
        values = list(named.values())
        if not 1 <= len(values) <= g.MAX_PORTS or any(v.graph is not self or v.index == 0 for v in values):
            raise ValueError(f"a graph has 1 to {g.MAX_PORTS} ports, each an operation's value of its own graph")
        self._ports = tuple(v.index for v in values)
        return self

    def layout(self):
        """The operations with their state offsets and their places in the scratch (first fit)."""
        return g.place(g.state_offsets(self._ops), self._ports)

    def program(self):
        if not self._ports:
            raise ValueError("a graph names its ports before it is written")
        program = g.Program(self.input_shape, self.layout(), self._ports)
        g.check(program)
        return program

    def blob(self):
        return self.program().blob()


@dataclass(frozen=True)
class Traced:
    graph: Graph
    segments: tuple             # per port, [(units, real value of one unit, largest unit value)]


def trace(build, shape):
    """`build(x)` -> {port name: value}; the graph it traced and each port's segments."""
    owner = Graph(shape)
    ports = build(owner.input)
    if not isinstance(ports, dict):
        raise ValueError(f"a front gives its ports by name, not a {type(ports).__name__}")
    owner.ports(**ports)
    return Traced(owner, tuple(tuple(v.segments) for v in ports.values()))


def front(build, shape=(1, 1, 1)):
    """(the front that computes `build`, its ports' segments), as n3e.node.build_node takes them."""
    traced = trace(build, shape)
    return make_front(g.GRAPH, traced.graph), traced.segments


def _same_unit(name, a, b):
    if a.unit != b.unit:
        raise ValueError(f"{name} takes values with the same real unit, not {a.unit:g} and {b.unit:g}")


def scale(x, bits):
    """x × 2^bits."""
    return x.graph.add(g.SCALE, [x], {"bits": int(bits)}, x.unit / (1 << int(bits)))


def sub(a, b):
    _same_unit("sub", a, b)
    return a.graph.add(g.SUB, [a, b], {}, a.unit)


def absdiff(a, b):
    _same_unit("absdiff", a, b)
    return a.graph.add(g.ABSDIFF, [a, b], {}, a.unit)


def positive(x):
    """max(0, x)."""
    return x.graph.add(g.POSITIVE, [x], {}, x.unit)


def concat(*values):
    """The values' elements, one after another, as one flat value; their segments kept, neighbours alike merged."""
    values = list(values[0]) if len(values) == 1 and isinstance(values[0], (list, tuple)) else list(values)
    if not values:
        raise ValueError("concat takes 2 or more values")
    joined = []
    for units, unit, largest in (s for v in values for s in v.segments):
        if joined and joined[-1][1:] == (unit, largest):
            joined[-1] = (joined[-1][0] + units, unit, largest)
        else:
            joined.append((units, unit, largest))
    return values[0].graph.add(g.CONCAT, values, {}, values[0].unit, tuple(joined))


def leaky(x, shift, start="input"):
    """A leaky integrator per element that carries its remainder (spec/ops.md, 7.6): time constant 2^shift steps,
    both ways, starting at the first input or at zero."""
    if start not in ("input", "zero"):
        raise ValueError(f"leaky starts at 'input' or 'zero', not {start!r}")
    return x.graph.add(g.LEAKY, [x], {"shift": int(shift), "start": 0 if start == "input" else 1}, x.unit)


def conv2d(x, weights, bias, multiplier, shift, unit=1.0):
    """Conv's convolution with fused ReLU (spec/ops.md, 7.7): weights int8 (co, kh, kw, ci), bias, multiplier and
    shift per output channel; `unit`, the real value of one unit of what it gives."""
    attrs = {"weights": np.asarray(weights, np.int8), "bias": np.asarray(bias, np.int32),
             "multiplier": np.asarray(multiplier, np.int32), "shift": np.asarray(shift, np.int8)}
    if attrs["weights"].ndim != 4:
        raise ValueError(f"conv2d's weights are (co, kh, kw, ci), not {attrs['weights'].shape}")
    return x.graph.add(g.CONV2D, [x], attrs, unit)


def maxpool2(x):
    return x.graph.add(g.MAXPOOL2, [x], {}, x.unit)


def sum_space(x):
    return x.graph.add(g.SUM_SPACE, [x], {}, x.unit)


def avgpool2(x):
    """The mean of each 2 x 2 window, rounded half up (spec/ops.md, 7.10)."""
    return x.graph.add(g.AVGPOOL2, [x], {}, x.unit)


def delay(x):
    """The input one step before (spec/ops.md, 7.11): a frame difference with sub."""
    return x.graph.add(g.DELAY, [x], {}, x.unit)


def resample(x, shape, index, weight, shift):
    """Each element a fixed weighted sum of the input (spec/ops.md, 7.12): index and weight are (E, K)."""
    index, weight = np.asarray(index), np.asarray(weight)
    if index.ndim != 2 or weight.shape != index.shape:
        raise ValueError("resample takes index and weight as arrays of shape (E, K)")
    if not np.issubdtype(index.dtype, np.integer) or not np.issubdtype(weight.dtype, np.integer):
        raise ValueError("resample takes index and weight as integer arrays of shape (E, K)")
    attrs = {"shape": tuple(int(s) for s in shape), "index": index.astype(np.uint32),
             "weight": weight.astype(np.int16), "shift": int(shift)}
    return x.graph.add(g.RESAMPLE, [x], attrs, x.unit)
