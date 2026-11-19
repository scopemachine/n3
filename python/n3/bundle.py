"""The bundle (spec/bundle.md): a node, a receiver or a resolver as bytes."""
import struct
from dataclasses import dataclass, fields

import numpy as np

from n3.alarm import AlarmParams
from n3.calibration import Published
from n3.core import ConvLayer, Core
from n3.head import Head
from n3.maintain import Canaries
from n3.message import PortCode, Segment
from n3.monitor import Novelty, Projection
from n3.policy import Policy, ResolverPolicy
from n3.receiver import Receiver, SenderTable

MAGIC, FORMAT_VERSION = b"N3B\0", 1
_CONTAINER, _SECTION = struct.Struct("<4sHH"), struct.Struct("<HHI")
_CORE, _LAYER = struct.Struct("<BBBBBbH"), struct.Struct("<BBBBBbH")
_PORTS, _PORT, _SEGMENT = struct.Struct("<B3x"), struct.Struct("<BBH"), struct.Struct("<HHB3x")
_LISTENER, _SENDER = struct.Struct("<BBBx"), struct.Struct("<BBH")
_HEAD, _POLICY, _SELF = struct.Struct("<BBHH2x"), struct.Struct("<BBBBIHH"), struct.Struct("<H2x")
_NOVELTY, _COUNT, _PROJECTION = struct.Struct("<BxH"), struct.Struct("<B3x"), struct.Struct("<BbHi")
_ALARM, _LEVEL, _CANARIES = struct.Struct("<BBBBHBx"), struct.Struct("<II"), struct.Struct("<BBBx")
_RESOLVER = struct.Struct("<BBBB")


@dataclass(frozen=True)
class Bundle:
    core: Core = None
    ports: tuple = None
    receiver: Receiver = None
    head: Head = None
    policy: Policy = None
    calibration: Published = None
    novelty: Novelty = None
    projections: tuple = None
    peers: Receiver = None
    alarms: tuple = None
    canaries: Canaries = None
    shadow: Core = None
    resolver: ResolverPolicy = None


def _pad(data, align=4):
    return data + bytes(-len(data) % align)


def _array(a, dtype, align=4):
    return _pad(np.ascontiguousarray(a, np.dtype(dtype).newbyteorder("<")).tobytes(), align)


class _Reader:
    def __init__(self, data, core=None):
        self.data, self.at, self.core = data, 0, core

    def take(self, layout):
        if self.at + layout.size > len(self.data):
            raise ValueError("bundle section cut short")
        values = layout.unpack_from(self.data, self.at)
        self.at += layout.size
        return values

    def array(self, dtype, count, shape=None, align=4):
        dtype = np.dtype(dtype).newbyteorder("<")
        size = count * dtype.itemsize
        if self.at + size > len(self.data):
            raise ValueError("bundle section cut short")
        values = np.frombuffer(self.data, dtype, count, self.at).astype(dtype.newbyteorder("="))
        self.at += size
        self.at += -self.at % align
        return values.reshape(shape) if shape else values


# --- core, ports -------------------------------------------------------------------------------------------

def _write_core(core):
    h, w, c = core.input_shape
    out = _CORE.pack(core.template, len(core.layers), h, w, c, core.input_zero_point, 0)
    for layer in core.layers:
        co, kh, kw, ci = layer.weights.shape
        out += _LAYER.pack(kh, kw, ci, co, int(layer.pool), layer.out_zero_point, 0)
        out += _array(layer.multiplier, "i4") + _array(layer.bias, "i4") + _array(layer.shift, "i1") + _array(layer.weights, "i1")
    return out


_INT32_MAX = 2 ** 31 - 1


def _check_accumulator(bias, terms, largest_term):
    """arithmetic.md, sections 3, 7 and 10: an int32 sum of `terms` products of at most `largest_term`, started at a
    bias, must not leave int32. Only a damaged or forged bundle breaks this."""
    if np.abs(np.asarray(bias, np.int64)).max(initial=0) + terms * largest_term > _INT32_MAX:
        raise ValueError("bundle: a bias lets an accumulator leave int32")


def _read_core(r):
    template, n_layers, h, w, c, zero_point, _ = r.take(_CORE)
    layers = []
    for _ in range(n_layers):
        kh, kw, ci, co, pool, out_zp, _ = r.take(_LAYER)
        multiplier, bias, shift = r.array("i4", co), r.array("i4", co), r.array("i1", co)
        _check_accumulator(bias, kh * kw * ci, 255 * 128)
        layers.append(ConvLayer(weights=r.array("i1", co * kh * kw * ci, (co, kh, kw, ci)), bias=bias,
                                multiplier=multiplier, shift=shift, pool=bool(pool), out_zero_point=out_zp))
    return Core(input_shape=(h, w, c), input_zero_point=zero_point, layers=tuple(layers), template=template)


def _write_ports(ports):
    out = _PORTS.pack(len(ports))
    for port in sorted(ports, key=lambda p: p.port_id):
        out += _PORT.pack(port.port_id, len(port.segments), 0)
        out += b"".join(_SEGMENT.pack(s.count, s.mult, s.shift) for s in port.segments)
    return out


def _read_ports(r):
    ports = []
    for _ in range(r.take(_PORTS)[0]):
        port_id, n_segments, _ = r.take(_PORT)
        ports.append(PortCode(port_id, tuple(Segment(*r.take(_SEGMENT)) for _ in range(n_segments))))
    return tuple(ports)


# --- listeners: a receiver, or the peers a node listens to ---------------------------------------------------

def _write_table(table):
    """Gain then offset; together they are a multiple of 4 bytes, and both callers put 4 bytes before them."""
    return _array(table.gain, "u2", 2) + _array(table.offset, "i2", 2)


def _read_table(r, sender_id, group, units):
    return SenderTable(sender_id, group, r.array("u2", units, align=2), r.array("i2", units))


def _write_listener(listener):
    out = _LISTENER.pack(len(listener.senders), len(listener.group_sizes), len(listener.bias))
    for s in listener.senders:
        out += _SENDER.pack(s.sender_id, s.group, len(s.gain)) + _write_table(s)
    return out + _array(listener.bias, "i4") + _array(listener.weights, "i1")


def _read_listener(r):
    n_senders, _, n_classes = r.take(_LISTENER)
    senders = tuple(_read_table(r, *r.take(_SENDER)) for _ in range(n_senders))
    features = sum({s.group: len(s.gain) for s in senders}.values())
    bias = r.array("i4", n_classes)
    _check_accumulator(bias, features, 511 * 128)
    return Receiver(senders, r.array("i1", features * n_classes).reshape(features, n_classes), bias)


# --- the node's own parts --------------------------------------------------------------------------------------

def _write_head(head):
    units, classes = head.weights.shape
    return _HEAD.pack(classes, head.prob_shift, units, head.prob_mult) + _array(head.bias, "i4") + _array(head.weights, "i1")


def _read_head(r):
    classes, prob_shift, units, prob_mult = r.take(_HEAD)
    bias = r.array("i4", classes)
    _check_accumulator(bias, units, 255 * 128)
    return Head(r.array("i1", units * classes, (units, classes)), bias, prob_mult, prob_shift)


def _write_policy(p):
    return _POLICY.pack(p.sender_id, p.node_type, p.heartbeat_ticks, p.period_tenths, p.change_threshold,
                        p.core_version, p.shadow_version)


def _read_policy(r):
    sender_id, node_type, ticks, period, threshold, core_version, shadow_version = r.take(_POLICY)
    return Policy(sender_id, node_type, ticks, period, threshold, core_version, shadow_version)


def _write_calibration(published):
    return _SELF.pack(len(published.mean)) + _array(published.mean, "u1", 1) + _array(published.spread, "u1")


def _read_calibration(r):
    units = r.take(_SELF)[0]
    return Published(r.array("u1", units, align=1), r.array("u1", units))


def _write_novelty(n):
    return _NOVELTY.pack(*n.basis.shape) + _array(n.mean, "i2") + _array(n.basis, "i1")


def _read_novelty(r):
    k, units = r.take(_NOVELTY)
    mean = r.array("i2", units)
    return Novelty(mean, r.array("i1", k * units, (k, units)))


def _write_projections(projections):
    out = _COUNT.pack(len(projections))
    for p in projections:
        units, k = p.matrix.shape
        out += _PROJECTION.pack(k, p.shift, units, p.mult) + _array(p.mean, "i2") + _array(p.matrix, "i1")
    return out


def _read_projections(r):
    out = []
    for _ in range(r.take(_COUNT)[0]):
        k, shift, units, mult = r.take(_PROJECTION)
        mean = r.array("i2", units)
        out.append(Projection(mean, r.array("i1", units * k, (units, k)), mult, shift))
    return tuple(out)


def _write_alarms(alarms):
    out = _COUNT.pack(len(alarms))
    for a in alarms:
        out += _ALARM.pack(a.shift, a.window, a.hold, a.k_sd, a.calibrate, len(a.levels))
        out += b"".join(_LEVEL.pack(*level) for level in a.levels)
    return out


def _read_alarms(r):
    out = []
    for _ in range(r.take(_COUNT)[0]):
        shift, window, hold, k_sd, calibrate, n_levels = r.take(_ALARM)
        out.append(AlarmParams(shift, window, hold, k_sd, calibrate, tuple(r.take(_LEVEL) for _ in range(n_levels))))
    return tuple(out)


def _write_canaries(c):
    n, classes = c.recorded.shape
    return _CANARIES.pack(n, classes, c.threshold) + _array(c.inputs, "u1") + _array(c.recorded, "u1")


def _read_canaries(r):
    if r.core is None:
        raise ValueError("canaries need the core they are inputs of")
    n, classes, threshold = r.take(_CANARIES)
    h, w, c = r.core.input_shape
    inputs = r.array("u1", n * h * w * c, (n, h, w))
    return Canaries(inputs, r.array("u1", n * classes, (n, classes)), threshold)


def _write_resolver(p):
    return _RESOLVER.pack(p.sender_id, p.task, p.heartbeat_ticks, p.period_tenths)


def _read_resolver(r):
    return ResolverPolicy(*r.take(_RESOLVER))


# name -> (tag, write, read), in tag order
_SECTIONS = {"core": (1, _write_core, _read_core), "ports": (2, _write_ports, _read_ports),
             "receiver": (3, _write_listener, _read_listener), "head": (4, _write_head, _read_head),
             "policy": (5, _write_policy, _read_policy), "calibration": (6, _write_calibration, _read_calibration),
             "novelty": (7, _write_novelty, _read_novelty), "projections": (8, _write_projections, _read_projections),
             "peers": (9, _write_listener, _read_listener), "alarms": (10, _write_alarms, _read_alarms),
             "canaries": (11, _write_canaries, _read_canaries), "shadow": (12, _write_core, _read_core),
             "resolver": (13, _write_resolver, _read_resolver)}
_BY_TAG = {tag: (name, read) for name, (tag, _, read) in _SECTIONS.items()}
assert set(_SECTIONS) == {f.name for f in fields(Bundle)}


def write_bundle(**parts):
    """The parts that are given (and not None), as one bundle; names as in Bundle."""
    unknown = set(parts) - set(_SECTIONS)
    if unknown:
        raise ValueError(f"unknown bundle parts: {sorted(unknown)}")
    sections = [(tag, write(parts[name])) for name, (tag, write, _) in _SECTIONS.items() if parts.get(name) is not None]
    out = _CONTAINER.pack(MAGIC, FORMAT_VERSION, len(sections))
    for tag, payload in sections:
        out += _SECTION.pack(tag, 0, len(payload)) + _pad(payload)
    return out


def _payloads(data):
    if len(data) < _CONTAINER.size:
        raise ValueError("not a bundle: too short")
    magic, version, n_sections = _CONTAINER.unpack_from(data)
    if magic != MAGIC or version != FORMAT_VERSION:
        raise ValueError(f"not an n3 bundle of format {FORMAT_VERSION}")
    payloads, at = {}, _CONTAINER.size
    for _ in range(n_sections):
        if at + _SECTION.size > len(data):
            raise ValueError("bundle cut short")
        tag, _, length = _SECTION.unpack_from(data, at)
        at += _SECTION.size
        if at + length > len(data):
            raise ValueError("a section runs past the end of the bundle")
        if tag in payloads:
            raise ValueError(f"section {tag} appears twice")
        payloads[tag] = data[at:at + length]
        at += length + (-length % 4)
    return payloads


def read_bundle(data):
    """bytes -> Bundle. Raises ValueError for a damaged bundle; sections with unknown tags are skipped."""
    parts = {}
    for tag, payload in sorted(_payloads(data).items()):
        if tag in _BY_TAG:
            name, read = _BY_TAG[tag]
            parts[name] = read(_Reader(payload, parts.get("core")))
    return Bundle(**parts)
