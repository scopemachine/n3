"""The bundle (spec/bundle.md): a node, a receiver or a resolver as bytes."""
import hashlib
import struct
from dataclasses import dataclass, fields

import numpy as np

from n3.alarm import AlarmParams
from n3.calibration import Published
from n3.front import Declarations, Front, FrontPort, check_name, open_front
from n3.head import Head
from n3.layout import Cursor, array_bytes, pad
from n3.maintain import Canaries
from n3.message import PORT_IDS, PortCode, Segment
from n3.monitor import Novelty, Projection
from n3.policy import Policy, ResolverPolicy
from n3.reader import Learning
from n3.receiver import Receiver, SenderTable

MAGIC, FORMAT_VERSION = b"N3B\0", 1
_CONTAINER, _SECTION = struct.Struct("<4sHH"), struct.Struct("<HHI")
_FRONT, _FRONT_PORT = struct.Struct("<HBB24s32sBBBBIIII"), struct.Struct("<BBHI")
_PORTS, _PORT, _SEGMENT = struct.Struct("<B3x"), struct.Struct("<BBH"), struct.Struct("<HHB3x")
_LISTENER, _SENDER = struct.Struct("<BBBx"), struct.Struct("<BBH")
_HEAD, _POLICY, _SELF = struct.Struct("<BBHHBx"), struct.Struct("<BBBBIHHHBB"), struct.Struct("<H2x")
_NOVELTY, _COUNT, _PROJECTION = struct.Struct("<BxH"), struct.Struct("<B3x"), struct.Struct("<BbHi")
_ALARM, _LEVEL, _CANARIES = struct.Struct("<BBBBHBx"), struct.Struct("<II"), struct.Struct("<BBBB")
_RESOLVER, _LEARNING = struct.Struct("<BBBB"), struct.Struct("<BBH")


@dataclass(frozen=True)
class Bundle:
    front: Front = None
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
    shadow: Front = None
    resolver: ResolverPolicy = None
    learning: Learning = None
    sampler: "Sampler" = None


SAMPLES_MAX = 1 << 16


@dataclass(frozen=True, eq=False)
class Sampler:
    """A node's sampler for a scalar input (bundle.md, 16): the front's input byte per reading, from `low` on."""
    low: int
    table: np.ndarray

    def __post_init__(self):
        table = np.asarray(self.table, np.uint8)
        if table.ndim != 1 or not 1 <= len(table) <= SAMPLES_MAX:
            raise ValueError(f"a sampler's table covers 1 to {SAMPLES_MAX:,} readings, not {table.size:,}")
        object.__setattr__(self, "table", table)

    def sample(self, reading):
        """arithmetic.md, 16h: the reading clamped to the table's range."""
        return int(self.table[min(max(int(reading), self.low), self.low + len(self.table) - 1) - self.low])

    def __eq__(self, other):
        return (isinstance(other, Sampler) and self.low == other.low
                and np.array_equal(self.table, other.table))

    __hash__ = None


class _Reader(Cursor):
    """A section's payload, with the bundle's front for the sections that depend on it."""

    def __init__(self, data, front=None):
        super().__init__(data)
        self.front = front


# --- front, ports ---------------------------------------------------------------------------------------------

def _write_front(front):
    d, name = front.declared, front.plugin.name.encode("ascii")
    out = _FRONT.pack(front.plugin.version, len(name), 0, name, front.digest, *d.input_shape, len(d.ports),
                      d.scratch_bytes, d.cost, d.state_bytes, len(front.blob))
    return out + b"".join(_FRONT_PORT.pack(p.port_id, 0, p.units, p.largest) for p in d.ports) + front.blob


def _read_front(r):
    """bundle.md, 2; front.md, 4: a well-formed header, the blob's digest, a registered plug-in that opens the blob,
    and declarations equal to the header's."""
    version, name_length, reserved, name, digest, h, w, c, n_ports, scratch, cost, state, blob_length = r.take(_FRONT)
    ports = [r.take(_FRONT_PORT) for _ in range(n_ports)]
    blob = r.rest()
    if not 1 <= name_length <= len(name) or reserved or any(name[name_length:]) or any(p[1] for p in ports):
        raise ValueError("bundle: a malformed FRONT header")
    name = name[:name_length].decode("latin-1")
    check_name(name)
    if len(blob) != blob_length or hashlib.sha256(blob).digest() != digest:
        raise ValueError("bundle: the front's blob is damaged (its length or digest)")
    front = open_front(name, version, blob)
    header = Declarations((h, w, c), tuple(FrontPort(i, units, top) for i, _, units, top in ports), scratch, cost,
                          state)
    if header != front.declared:
        raise ValueError(f"bundle: the FRONT header differs from what {name} {version} declares for its blob")
    return front


_INT32_MAX = 2 ** 31 - 1


def _check_accumulator(bias, terms, largest_term):
    """arithmetic.md, sections 7 and 10: an int32 sum of `terms` products of at most `largest_term`, started at a
    bias, must not leave int32. Only a damaged or forged bundle breaks this."""
    if np.abs(np.asarray(bias, np.int64)).max(initial=0) + terms * largest_term > _INT32_MAX:
        raise ValueError("bundle: a bias lets an accumulator leave int32")


def _check_shadow(front, shadow):
    """bundle.md, 13: the shadow is the same plug-in with the same input and ports."""
    same = (front.plugin is shadow.plugin and front.declared.input_shape == shadow.declared.input_shape
            and front.declared.ports == shadow.declared.ports)
    if not same:
        raise ValueError("bundle: the shadow front differs from the front in plug-in, input or ports")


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
        if port_id not in PORT_IDS:
            raise ValueError(f"bundle: port id {port_id} is outside 1-254 (protocol.md, section 2)")
        ports.append(PortCode(port_id, tuple(Segment(*r.take(_SEGMENT)) for _ in range(n_segments))))
    return tuple(ports)


# --- listeners: a receiver, or the peers a node listens to ---------------------------------------------------

def _write_table(table):
    """Gain then offset; together they are a multiple of 4 bytes, and both callers put 4 bytes before them."""
    return array_bytes(table.gain, "u2", 2) + array_bytes(table.offset, "i2", 2)


def _read_table(r, sender_id, group, units):
    return SenderTable(sender_id, group, r.array("u2", units, align=2), r.array("i2", units))


def _write_listener(listener):
    out = _LISTENER.pack(len(listener.senders), len(listener.group_sizes), len(listener.bias))
    for s in listener.senders:
        out += _SENDER.pack(s.sender_id, s.group, len(s.gain)) + _write_table(s)
    return out + array_bytes(listener.bias, "i4") + array_bytes(listener.weights, "i1")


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
    return (_HEAD.pack(classes, head.prob_shift, units, head.prob_mult, head.port) + array_bytes(head.bias, "i4")
            + array_bytes(head.weights, "i1"))


def _head_port(front, port_id, units):
    """The front's port a head reads, checked: it exists and has the head's units. Without a front, a port of bytes."""
    if front is None:
        return 255
    ports = front.declared.ports
    port = ports[0] if port_id == 0 else next((p for p in ports if p.port_id == port_id), None)
    if port is None:
        raise ValueError(f"bundle: the head reads port {port_id}, which the front does not declare")
    if port.units != units:
        raise ValueError(f"bundle: the head has {units} units, its port {port.port_id} has {port.units}")
    return port.largest


def _read_head(r):
    classes, prob_shift, units, prob_mult, port = r.take(_HEAD)
    largest = _head_port(r.front, port, units)
    bias = r.array("i4", classes)
    _check_accumulator(bias, units, largest * 128)
    return Head(r.array("i1", units * classes, (units, classes)), bias, prob_mult, prob_shift, port)


def _write_policy(p):
    return _POLICY.pack(p.sender_id, p.node_type, p.heartbeat_ticks, p.period_tenths, p.change_threshold,
                        p.front_version, p.shadow_version, p.stuck_ticks, p.rest_low, p.rest_high)


def _read_policy(r):
    return Policy(*r.take(_POLICY))


def _write_calibration(published):
    return _SELF.pack(len(published.mean)) + array_bytes(published.mean, "u1", 1) + array_bytes(published.spread, "u1")


def _read_calibration(r):
    units = r.take(_SELF)[0]
    return Published(r.array("u1", units, align=1), r.array("u1", units))


def _write_novelty(n):
    return _NOVELTY.pack(*n.basis.shape) + array_bytes(n.mean, "i2") + array_bytes(n.basis, "i1")


def _read_novelty(r):
    k, units = r.take(_NOVELTY)
    mean = r.array("i2", units)
    return Novelty(mean, r.array("i1", k * units, (k, units)))


def _write_projections(projections):
    out = _COUNT.pack(len(projections))
    for p in projections:
        units, k = p.matrix.shape
        out += _PROJECTION.pack(k, p.shift, units, p.mult) + array_bytes(p.mean, "i2") + array_bytes(p.matrix, "i1")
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
    return (_CANARIES.pack(n, classes, c.threshold, c.steps - 1) + array_bytes(c.inputs, "u1")
            + array_bytes(c.recorded, "u1"))


def _read_canaries(r):
    if r.front is None:
        raise ValueError("canaries need the front they are inputs of")
    n, classes, threshold, steps = r.take(_CANARIES)
    steps += 1
    if steps > 1 and not r.front.declared.state_bytes:
        raise ValueError("bundle: canaries of several steps, but the front keeps no state (bundle.md, 12)")
    h, w, c = r.front.declared.input_shape
    inputs = r.array("u1", n * steps * h * w * c, (n * steps, h, w) if c == 1 else (n * steps, h, w, c))
    return Canaries(inputs, r.array("u1", n * classes, (n, classes)), threshold, steps)


def _write_resolver(p):
    return _RESOLVER.pack(p.sender_id, p.task, p.heartbeat_ticks, p.period_tenths)


def _read_resolver(r):
    return ResolverPolicy(*r.take(_RESOLVER))


def _write_learning(learning):
    return _LEARNING.pack(learning.rebase_shift, learning.kind, learning.step)


def _read_learning(r):
    shift, kind, step = r.take(_LEARNING)
    return Learning(shift, step, kind)


_SAMPLER = struct.Struct("<iI")


def _write_sampler(sampler):
    return _SAMPLER.pack(sampler.low, len(sampler.table)) + array_bytes(sampler.table, "u1")


def _read_sampler(r):
    low, n = r.take(_SAMPLER)
    if not 1 <= n <= SAMPLES_MAX:
        raise ValueError(f"bundle: a SAMPLER covers 1 to {SAMPLES_MAX:,} readings, not {n:,}")
    table = r.array("u1", n)
    if r.at != len(r.data):
        raise ValueError("bundle: a SAMPLER of another length than its readings")
    return Sampler(low, table)


# name -> (tag, write, read), in tag order
_SECTIONS = {"front": (1, _write_front, _read_front), "ports": (2, _write_ports, _read_ports),
             "receiver": (3, _write_listener, _read_listener), "head": (4, _write_head, _read_head),
             "policy": (5, _write_policy, _read_policy), "calibration": (6, _write_calibration, _read_calibration),
             "novelty": (7, _write_novelty, _read_novelty), "projections": (8, _write_projections, _read_projections),
             "peers": (9, _write_listener, _read_listener), "alarms": (10, _write_alarms, _read_alarms),
             "canaries": (11, _write_canaries, _read_canaries), "shadow": (12, _write_front, _read_front),
             "resolver": (13, _write_resolver, _read_resolver), "learning": (14, _write_learning, _read_learning),
             "sampler": (15, _write_sampler, _read_sampler)}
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
        out += _SECTION.pack(tag, 0, len(payload)) + pad(payload)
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
            parts[name] = read(_Reader(payload, parts.get("front")))
    if parts.get("front") is not None and parts.get("shadow") is not None:
        _check_shadow(parts["front"], parts["shadow"])
    if parts.get("canaries") is not None and parts.get("head") is None:
        raise ValueError("bundle: canaries are read through a head, and this node has none (bundle.md, 5)")
    if parts.get("sampler") is not None and parts.get("front") is not None \
            and tuple(parts["front"].declared.input_shape) != (1, 1, 1):
        raise ValueError("bundle: a SAMPLER needs a front that reads 1 x 1 x 1 bytes (bundle.md, 16)")
    return Bundle(**parts)


# --- a device bundle (bundle.md, 17) ---------------------------------------------------------------------------------

DEVICE_TAG, PART_TAG = 16, 32
NAME_BYTES, MAX_PARTS, MAX_NAMES = 32, 13, 16
_DEVICE, _PART, _FEEDBACK = struct.Struct("<BBBBBB2xII"), struct.Struct("<BBBx"), struct.Struct("<B3x")
_KINDS = {"node": 1, "reader": 2}


@dataclass(frozen=True)
class DevicePart:
    kind: str                       # "node" or "reader"
    sender_id: int
    index: int                      # a node's input, a reader's output, in the DEVICE section's order
    bundle: bytes


@dataclass(frozen=True)
class DeviceBundle:
    device_id: int
    tick_us: int
    day_ticks: int
    commissioning_nights: int       # 0: no health
    parts: tuple                    # DevicePart, in ascending sender id
    inputs: tuple                   # names
    outputs: tuple
    feedback: tuple                 # (name, the index of the output it corrects)


def _name(text):
    data = text.encode()
    if len(data) > NAME_BYTES:
        raise ValueError(f"a name is at most 31 bytes, not {text!r}")
    return data + bytes(NAME_BYTES - len(data))


def write_device_bundle(device):
    """Laid out as given: read_device_bundle is what refuses a device that cannot run."""
    head = _DEVICE.pack(device.device_id, len(device.parts), len(device.inputs), len(device.outputs),
                        len(device.feedback), device.commissioning_nights, device.tick_us, device.day_ticks)
    payload = (head + b"".join(_PART.pack(_KINDS[p.kind], p.sender_id, p.index) for p in device.parts)
               + b"".join(_name(n) for n in (*device.inputs, *device.outputs))
               + b"".join(_name(n) + _FEEDBACK.pack(output) for n, output in device.feedback))
    sections = [(DEVICE_TAG, payload)] + [(PART_TAG + k, p.bundle) for k, p in enumerate(device.parts)]
    out = _CONTAINER.pack(MAGIC, FORMAT_VERSION, len(sections))
    for tag, data in sections:
        out += _SECTION.pack(tag, 0, len(data)) + pad(data)
    return out


def _read_name(r):
    data = bytes(r.take(struct.Struct(f"{NAME_BYTES}s"))[0])
    text = data.rstrip(b"\0")
    if not 1 <= len(text) <= NAME_BYTES - 1 or any(data[len(text):]) or b"\0" in text:
        raise ValueError(f"device bundle: a name is 1 to 31 bytes, then zeros to 32, not {data!r}")
    return text.decode()


def _distinct(names, what):
    for name in names:
        if names.count(name) > 1:
            raise ValueError(f"device bundle: {what} {name!r} is named twice")


def is_device_bundle(data):
    """True for a bundle with a DEVICE section, which read_device_bundle then checks whole."""
    return DEVICE_TAG in _payloads(data)


def read_device_bundle(data):
    """bytes -> DeviceBundle. Raises ValueError for a device bundle that cannot run (bundle.md, 17)."""
    payloads = _payloads(data)
    if DEVICE_TAG not in payloads:
        raise ValueError("not a device bundle: no DEVICE section")
    r = Cursor(payloads[DEVICE_TAG])
    device_id, n_parts, n_inputs, n_outputs, n_feedback, nights, tick_us, day = r.take(_DEVICE)
    if not 1 <= n_parts <= MAX_PARTS or not 1 <= n_inputs <= MAX_NAMES or n_outputs > MAX_NAMES \
            or n_feedback > MAX_NAMES:
        raise ValueError("device bundle: 1 to 13 parts, 1 to 16 inputs, at most 16 outputs and feedback sources")
    if tick_us < 1 or day < 2:
        raise ValueError(f"device bundle: a tick of at least 1 us and a day of at least 2 ticks, not {tick_us}, {day}")
    rows = [r.take(_PART) for _ in range(n_parts)]
    inputs = tuple(_read_name(r) for _ in range(n_inputs))
    outputs = tuple(_read_name(r) for _ in range(n_outputs))
    feedback = tuple((_read_name(r), r.take(_FEEDBACK)[0]) for _ in range(n_feedback))
    if r.at != len(r.data):
        raise ValueError("device bundle: a DEVICE section of another length than its counts")
    _distinct(list(inputs), "input")
    _distinct(list(outputs), "output")
    _distinct([name for name, _ in feedback], "feedback source")
    for name, output in feedback:
        if output >= n_outputs:
            raise ValueError(f"device bundle: feedback {name!r} corrects output {output}, of {n_outputs} outputs")
    parts, kinds = [], {v: k for k, v in _KINDS.items()}
    for k, (kind, sender, index) in enumerate(rows):
        if kind not in kinds or index >= (n_inputs if kind == 1 else n_outputs):
            raise ValueError(f"device bundle: part {k} has kind {kind} and index {index}")
        if (parts and sender <= parts[-1].sender_id) or sender == device_id:
            raise ValueError("device bundle: parts in ascending sender id, none the device's")
        if PART_TAG + k not in payloads:
            raise ValueError(f"device bundle: PART {k} is missing")
        part = DevicePart(kinds[kind], sender, index, bytes(payloads[PART_TAG + k]))
        _check_part(part)
        parts.append(part)
    for o, name in enumerate(outputs):
        deciding = [p for p in parts if p.kind == "reader" and p.index == o]
        if len(deciding) != 1:
            raise ValueError(f"device bundle: output {name!r} is decided by {len(deciding)} readers, not 1")
    return DeviceBundle(device_id, tick_us, day, nights, tuple(parts), inputs, outputs, feedback)


def _check_part(part):
    bundle = read_bundle(part.bundle)
    if part.kind == "node":
        if bundle.policy is None or bundle.front is None:
            raise ValueError(f"device bundle: part {part.sender_id} is not a node bundle")
        if bundle.sampler is None:
            raise ValueError(f"device bundle: node {part.sender_id} has no SAMPLER section")
        sender = bundle.policy.sender_id
    else:
        if bundle.resolver is None or bundle.receiver is None:
            raise ValueError(f"device bundle: part {part.sender_id} is not a resolver bundle")
        sender = bundle.resolver.sender_id
    if sender != part.sender_id:
        raise ValueError(f"device bundle: part {part.sender_id}'s bundle is sender {sender}'s")
