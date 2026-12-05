"""The front plug-in `graph`, version 1 (spec/ops.md): a front as a list of n³'s operations (OpsV1), its blob the graph
and its constants. Every runtime offers it; importing this module registers it in this one.

  GRAPH        the plug-in
  Program      a graph as the plug-in holds it: input shape, operations (each with what the rules derive), ports
  Op           one operation and its value
  derive       an operation's code, inputs and attributes -> its value's shape, range, cost and state, per the rules
  storage_of   a range -> the smallest storage that holds it
  place        first fit (spec/ops.md, 2): each value's offset in the scratch
"""
import struct
from dataclasses import dataclass, field, replace

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from n3.front import Declarations, FrontPort, Unsupported, register
from n3.layout import pad
from n3.quant import INT32_MAX, INT32_MIN, mbqm

OPS_VERSION = 1
SCALE, SUB, ABSDIFF, POSITIVE, CONCAT, LEAKY, CONV2D, MAXPOOL2, SUM_SPACE = range(1, 10)
NAMES = {SCALE: "scale", SUB: "sub", ABSDIFF: "absdiff", POSITIVE: "positive", CONCAT: "concat", LEAKY: "leaky",
         CONV2D: "conv2d", MAXPOOL2: "maxpool2", SUM_SPACE: "sum_space"}
STORAGES = (("u8", 0, 255, 1), ("i8", -128, 127, 1), ("u16", 0, 65535, 2), ("i16", -32768, 32767, 2),
            ("i32", INT32_MIN, INT32_MAX, 4))
WIDTH = {name: width for name, _, _, width in STORAGES}
MAX_OPS, MAX_PORTS, MAX_CONCAT, SIDE_MAX, SHIFT_MAX, PORT_UNITS_MAX = 255, 4, 255, 255, 30, 65535
STARTED_BYTES = 4
INPUT_RANGE = (0, 255)
_HEADER, _RECORD = struct.Struct("<HBBBBHB3s"), struct.Struct("<BBHBBBBIIii")
_CONV_HEAD = struct.Struct("<BBBB")


@dataclass(frozen=True)
class Derived:
    shape: tuple
    lo: int
    hi: int
    cost: int
    state: int = 0              # int32 elements kept between steps


@dataclass(frozen=True)
class Op:
    code: int
    inputs: tuple               # value numbers, each below this operation's
    attrs: dict = field(compare=False)
    shape: tuple
    lo: int
    hi: int
    storage: str
    cost: int
    state: int                  # int32 elements of state
    value: int                  # its value's number, 1 to N
    offset: int = 0             # in the scratch
    state_at: int = 0           # in the state; 0 for none

    @property
    def size(self):
        return self.shape[0] * self.shape[1] * self.shape[2]

    @property
    def bytes(self):
        return self.size * WIDTH[self.storage]


@dataclass(frozen=True, eq=False)
class Program:
    input_shape: tuple
    ops: tuple
    ports: tuple                # value numbers

    def blob(self):
        return write(self)


def _size(shape):
    return shape[0] * shape[1] * shape[2]


def storage_of(lo, hi):
    return next(name for name, low, high, _ in STORAGES if low <= lo and hi <= high)


def _fits(what, *bounds):
    if any(b < INT32_MIN or b > INT32_MAX for b in bounds):
        raise ValueError(f"{what} could leave int32 ({min(bounds)} to {max(bounds)})")


def _same_shape(name, a, b):
    if a.shape != b.shape:
        raise ValueError(f"{name} takes values of one shape, not {a.shape} and {b.shape}")


def _scale(ins, attrs):
    (a,), bits = ins, attrs["bits"]
    if not 0 <= bits <= SHIFT_MAX:
        raise ValueError(f"scale by 2^{bits}: bits are 0 to {SHIFT_MAX}")
    lo, hi = a.lo << bits, a.hi << bits
    _fits("scale's value", lo, hi)
    return Derived(a.shape, lo, hi, _size(a.shape))


def _sub(ins, attrs):
    a, b = ins
    _same_shape("sub", a, b)
    lo, hi = a.lo - b.hi, a.hi - b.lo
    _fits("sub's value", lo, hi)
    return Derived(a.shape, lo, hi, _size(a.shape))


def _absdiff(ins, attrs):
    a, b = ins
    _same_shape("absdiff", a, b)
    hi = max(a.hi - b.lo, b.hi - a.lo)
    _fits("absdiff's value", hi, a.lo - b.hi, b.lo - a.hi)
    return Derived(a.shape, 0, hi, _size(a.shape))


def _positive(ins, attrs):
    (a,) = ins
    return Derived(a.shape, max(0, a.lo), max(0, a.hi), _size(a.shape))


def _concat(ins, attrs):
    if not 2 <= len(ins) <= MAX_CONCAT:
        raise ValueError(f"concat takes 2 to {MAX_CONCAT} values, not {len(ins)}")
    total = sum(_size(v.shape) for v in ins)
    if total > SIDE_MAX:
        raise ValueError(f"concat gives {total} elements; a flat value holds at most {SIDE_MAX}")
    return Derived((1, 1, total), min(v.lo for v in ins), max(v.hi for v in ins), total)


def _leaky(ins, attrs):
    (a,), shift, start = ins, attrs["shift"], attrs["start"]
    if not 0 <= shift <= SHIFT_MAX or start not in (0, 1):
        raise ValueError(f"leaky takes a shift of 0 to {SHIFT_MAX} and a start of 0 or 1, not {shift} and {start}")
    lo, hi = (a.lo, a.hi) if start == 0 else (min(0, a.lo), max(0, a.hi))
    _fits("leaky's step", a.lo - hi, a.hi - lo)
    _fits("leaky's carry", lo << shift, (hi << shift) + (1 << shift) - 1)
    return Derived(a.shape, lo, hi, _size(a.shape), state=_size(a.shape))


def _conv2d(ins, attrs):
    (a,) = ins
    weights, bias = attrs["weights"], attrs["bias"]
    multiplier, shift = attrs["multiplier"], attrs["shift"]
    co, kh, kw, ci = weights.shape
    if kh % 2 == 0 or kw % 2 == 0 or co == 0 or ci != a.shape[2] or co > SIDE_MAX or kh > SIDE_MAX or kw > SIDE_MAX:
        raise ValueError(f"conv2d of a {kh} x {kw} kernel, {ci} -> {co} channels on {a.shape[2]}: kernels are odd")
    if any(v.shape != (co,) for v in (bias, multiplier, shift)):
        raise ValueError("conv2d takes a bias, a multiplier and a shift per output channel")
    if (multiplier < 0).any() or (shift < -31).any() or (shift > 30).any():
        raise ValueError("conv2d takes multipliers of 0 or more and shifts of -31 to 30")
    largest = max(abs(a.lo), abs(a.hi))
    acc = np.abs(bias.astype(np.int64)) + np.abs(weights.astype(np.int64)).reshape(co, -1).sum(1) * largest
    _fits("conv2d's accumulator", *(acc << np.maximum(shift.astype(np.int64), 0)).tolist())
    h, w, _ = a.shape
    return Derived((h, w, co), 0, 255, h * w * co * kh * kw * ci)


def _maxpool2(ins, attrs):
    (a,) = ins
    h, w, c = a.shape
    if h < 2 or w < 2:
        raise ValueError(f"maxpool2 of a {h} x {w} map pools it away")
    return Derived((h // 2, w // 2, c), a.lo, a.hi, _size(a.shape))


def _sum_space(ins, attrs):
    (a,) = ins
    h, w, c = a.shape
    lo, hi = h * w * a.lo, h * w * a.hi
    _fits("sum_space's value", lo, hi)
    return Derived((1, 1, c), lo, hi, _size(a.shape))


_RULES = {SCALE: (_scale, 1), SUB: (_sub, 2), ABSDIFF: (_absdiff, 2), POSITIVE: (_positive, 1), CONCAT: (_concat, None),
          LEAKY: (_leaky, 1), CONV2D: (_conv2d, 1), MAXPOOL2: (_maxpool2, 1), SUM_SPACE: (_sum_space, 1)}


def derive(code, inputs, attrs):
    """`inputs`: each with shape, lo and hi. ValueError for what the rules refuse."""
    if code not in _RULES:
        raise ValueError(f"operation code {code} is not in OpsV{OPS_VERSION}")
    rule, arity = _RULES[code]
    if arity is not None and len(inputs) != arity:
        raise ValueError(f"{NAMES[code]} takes {arity} inputs, not {len(inputs)}")
    return rule(inputs, attrs)


# --- the scratch and the state (spec/ops.md, 2) ----------------------------------------------------------------------

def last_reads(ops, ports):
    """Per value number, the last operation that reads it; len(ops) + 1 for a value a port reads."""
    last = {}
    for op in ops:
        for v in op.inputs:
            last[v] = op.value
    for v in ports:
        last[v] = len(ops) + 1
    return last


def _overlaps(a, b):
    return a.offset < b.offset + b.bytes and b.offset < a.offset + a.bytes


def place(ops, ports):
    """First fit: each value, in order, at the lowest multiple of 4 that shares no byte with a value live beside it."""
    last, placed = last_reads(ops, ports), []
    for op in ops:
        beside = [p for p in placed if last.get(p.value, 0) >= op.value]
        for offset in sorted({0} | {p.offset + p.bytes + (-(p.offset + p.bytes) % 4) for p in beside}):
            candidate = replace(op, offset=offset)
            if not any(_overlaps(candidate, p) for p in beside):
                placed.append(candidate)
                break
    return tuple(placed)


def state_offsets(ops):
    at, out = STARTED_BYTES, []
    for op in ops:
        out.append(replace(op, state_at=at if op.state else 0))
        at += 4 * op.state
    return tuple(out)


def scratch_bytes(ops):
    return max((op.offset + op.bytes for op in ops), default=0)


def state_bytes(ops):
    held = sum(op.state for op in ops)
    return STARTED_BYTES + 4 * held if held else 0


# --- the blob (spec/ops.md, 4 and 5) ---------------------------------------------------------------------------------

def _attr_bytes(op):
    if op.code == SCALE:
        return bytes([op.attrs["bits"], 0, 0, 0])
    if op.code == LEAKY:
        return bytes([op.attrs["shift"], op.attrs["start"], 0, 0])
    if op.code == CONV2D:
        a = op.attrs
        co, kh, kw, _ = a["weights"].shape
        return (_CONV_HEAD.pack(kh, kw, co, 0) + pad(a["multiplier"].astype("<i4").tobytes())
                + pad(a["bias"].astype("<i4").tobytes()) + pad(a["shift"].astype("i1").tobytes())
                + pad(a["weights"].astype("i1").tobytes()))
    return b""


def write(program):
    out = _HEADER.pack(OPS_VERSION, *program.input_shape, 0, len(program.ops), len(program.ports), bytes(3))
    for op in program.ops:
        attrs = _attr_bytes(op)
        storage = [name for name, *_ in STORAGES].index(op.storage)
        out += _RECORD.pack(op.code, len(op.inputs), len(attrs), *op.shape, storage, op.offset, op.state_at, op.lo,
                            op.hi)
        out += pad(bytes(op.inputs)) + attrs
    return out + pad(bytes(program.ports))


class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, n):
        """n bytes, then their padding to 4, which must be zero."""
        padded = n + (-n % 4)
        if self.at + padded > len(self.data):
            raise ValueError("the blob ends early")
        out, tail = self.data[self.at:self.at + n], self.data[self.at + n:self.at + padded]
        if any(tail):
            raise ValueError("padding bytes set")
        self.at += padded
        return out


def _read_conv(r, size, ci):
    kh, kw, co, reserved = _CONV_HEAD.unpack(r.take(4))
    if reserved or co == 0:
        raise ValueError("conv2d with no output channels, or its reserved byte set")
    attrs = {"multiplier": np.frombuffer(r.take(4 * co), "<i4").astype(np.int32),
             "bias": np.frombuffer(r.take(4 * co), "<i4").astype(np.int32),
             "shift": np.frombuffer(r.take(co), "i1").astype(np.int8),
             "weights": np.frombuffer(r.take(co * kh * kw * ci), "i1").astype(np.int8).reshape(co, kh, kw, ci)}
    expected = 4 + 8 * co + _padded(co) + _padded(co * kh * kw * ci)
    if size != expected:
        raise ValueError(f"conv2d's attributes are {expected} bytes, not {size}")
    return attrs


def _padded(n):
    return n + (-n % 4)


def _read_attrs(code, data, inputs):
    if code in (SCALE, LEAKY):
        if len(data) != 4 or any(data[(1 if code == SCALE else 2):]):
            raise ValueError(f"{NAMES[code]} takes 4 attribute bytes, its reserved ones 0")
        return {"bits": data[0]} if code == SCALE else {"shift": data[0], "start": data[1]}
    if code == CONV2D:
        return _read_conv(_Reader(data), len(data), inputs[0].shape[2])
    if data:
        raise ValueError(f"{NAMES.get(code, code)} takes no attributes")
    return {}


class NeedsLaterOps(Unsupported):
    """A graph that needs a later operation set than this runtime's."""


@dataclass(frozen=True)
class _Input:
    shape: tuple
    lo: int
    hi: int


def read(blob):
    r = _Reader(bytes(blob))
    version, h, w, c, reserved, n_ops, n_ports, more = _HEADER.unpack(r.take(_HEADER.size))
    if version > OPS_VERSION:
        raise NeedsLaterOps(f"the graph needs OpsV{version}; this runtime runs up to OpsV{OPS_VERSION}")
    if version < 1 or reserved or any(more) or not 1 <= n_ops <= MAX_OPS or not 1 <= n_ports <= MAX_PORTS:
        raise ValueError("a header outside spec/ops.md, 4")
    if 0 in (h, w, c):
        raise ValueError("an input side of 0")
    values, ops = [_Input((h, w, c), *INPUT_RANGE)], []
    for number in range(1, n_ops + 1):
        code, n_in, n_attr, oh, ow, oc, storage, offset, state_at, lo, hi = _RECORD.unpack(r.take(_RECORD.size))
        inputs = tuple(r.take(n_in))
        if any(v >= number for v in inputs) or n_attr % 4 or (code == CONV2D and n_in != 1):
            raise ValueError(f"operation {number} reads a value not before it, or states uneven attributes")
        attrs = _read_attrs(code, r.take(n_attr), [values[v] for v in inputs])
        d = derive(code, [values[v] for v in inputs], attrs)
        if storage >= len(STORAGES) or (d.shape, d.lo, d.hi, storage_of(d.lo, d.hi)) != (
                (oh, ow, oc), lo, hi, STORAGES[storage][0]):
            raise ValueError(f"operation {number} states a shape, range or storage its rule does not give")
        if offset % 4:
            raise ValueError(f"operation {number} sits at an offset that is not a multiple of 4")
        op = Op(code, inputs, attrs, d.shape, d.lo, d.hi, STORAGES[storage][0], d.cost, d.state, number, offset,
                state_at)
        values.append(op)
        ops.append(op)
    ports = tuple(r.take(n_ports))
    if r.at != len(r.data):
        raise ValueError("bytes after the ports")
    program = Program((h, w, c), tuple(ops), ports)
    check(program)
    return program


def check(program):
    """What spec/ops.md, 5 asks beyond each record: ports, state offsets, no live values sharing a byte, the cost."""
    ops, last = program.ops, last_reads(program.ops, program.ports)
    for v in program.ports:
        if not 1 <= v <= len(ops):
            raise ValueError(f"a port reads value {v}, not an operation's")
        op = ops[v - 1]
        if op.lo < 0 or op.hi < 1 or op.size > PORT_UNITS_MAX:
            raise ValueError(f"a port reads value {v}, of range {op.lo} to {op.hi} and {op.size} elements")
    if [op.state_at for op in ops] != [op.state_at for op in state_offsets(ops)]:
        raise ValueError("a state offset other than the rule's")
    for k, op in enumerate(ops):
        for earlier in ops[:k]:
            if last.get(earlier.value, 0) >= op.value and _overlaps(op, earlier):
                raise ValueError(f"values {earlier.value} and {op.value}, live at once, share bytes of the scratch")
    if sum(op.cost for op in ops) > 0xFFFFFFFF:
        raise ValueError("a cost beyond a uint32")


# --- a step (spec/ops.md, 6 and 7) -----------------------------------------------------------------------------------

def _windows(x, kh, kw):
    """(n, h, w, c) -> (n, h, w, kh, kw, c): each position's SAME-padded neighbourhood; outside is 0."""
    ph, pw = (kh - 1) // 2, (kw - 1) // 2
    padded = np.pad(x, ((0, 0), (ph, kh - 1 - ph), (pw, kw - 1 - pw), (0, 0)))
    return sliding_window_view(padded, (kh, kw), axis=(1, 2)).transpose(0, 1, 2, 4, 5, 3)


def _conv2d_run(x, a):
    weights = a["weights"].transpose(1, 2, 3, 0).astype(np.float64)
    # Products and sums stay within int32 (checked at open), far below 2^53: the float64 product is exact.
    acc = np.tensordot(_windows(x, *weights.shape[:2]).astype(np.float64), weights, axes=3).astype(np.int64)
    return np.clip(mbqm(acc + a["bias"], a["multiplier"], a["shift"]), 0, 255)


def _maxpool2_run(x):
    n, h, w, c = x.shape
    return x[:, :h - h % 2, :w - w % 2].reshape(n, h // 2, 2, w // 2, 2, c).max((2, 4))


def _run(op, ins, held, started):
    """One operation on a batch (n, h, w, c) of int64; `held`, a stateful operation's state, is updated in place."""
    a = ins[0]
    if op.code == SCALE:
        return a << op.attrs["bits"]
    if op.code == SUB:
        return a - ins[1]
    if op.code == ABSDIFF:
        return np.abs(a - ins[1])
    if op.code == POSITIVE:
        return np.maximum(a, 0)
    if op.code == CONCAT:
        return np.concatenate([v.reshape(len(v), -1) for v in ins], 1).reshape(len(a), 1, 1, -1)
    if op.code == LEAKY:
        m = held if started else (a[0] if op.attrs["start"] == 0 else np.zeros_like(a[0]))
        m = m + ((a[0] - m) >> op.attrs["shift"])
        held[...] = m
        return m[None]
    if op.code == CONV2D:
        return _conv2d_run(a, op.attrs)
    if op.code == MAXPOOL2:
        return _maxpool2_run(a)
    return a.sum((1, 2), keepdims=True)


def _forward(program, x, held, started):
    values = [x]
    for op in program.ops:
        values.append(_run(op, [values[v] for v in op.inputs], held.get(op.value), started))
    return tuple(values[v].reshape(len(x), -1).astype(np.int32) for v in program.ports)


def _unpack_state(program, state):
    words = np.frombuffer(state, "<i4").astype(np.int64)
    return bool(words[0]), {op.value: words[op.state_at // 4:op.state_at // 4 + op.state].reshape(op.shape).copy()
                            for op in program.ops if op.state}


def _pack_state(program, held):
    words = [1] + [int(v) for op in program.ops if op.state for v in held[op.value].ravel()]
    return struct.pack(f"<{len(words)}i", *words)


class _Graph:
    name, version = "graph", 1

    def read(self, blob):
        return read(blob)

    def write(self, program):
        return program.blob()

    def declare(self, program):
        ports = tuple(FrontPort(k + 1, program.ops[v - 1].size, program.ops[v - 1].hi)
                      for k, v in enumerate(program.ports))
        return Declarations(program.input_shape, ports, scratch_bytes(program.ops),
                            sum(op.cost for op in program.ops), state_bytes(program.ops))

    def start(self, program):
        return bytes(state_bytes(program.ops))

    def step(self, program, x_u8, state=b""):
        x = np.asarray(x_u8).astype(np.int64).reshape((len(x_u8),) + program.input_shape)
        if not state_bytes(program.ops):
            return _forward(program, x, {}, False)
        if not len(x):
            return tuple(np.zeros((0, program.ops[v - 1].size), np.int32) for v in program.ports), bytes(state)
        started, held = _unpack_state(program, state)
        rows = []
        for one in x:                   # a stateful graph runs its inputs one by one, in order
            rows.append(_forward(program, one[None], held, started))
            started = True
        return tuple(np.vstack(port) for port in zip(*rows)), _pack_state(program, held)


GRAPH = _Graph()
register(GRAPH)
