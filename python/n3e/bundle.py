"""The bundle (spec/bundle.md): a node, a receiver or a reader as bytes."""
import hashlib
import struct
from dataclasses import dataclass, fields
from typing import NamedTuple

import numpy as np

from n3e.critics import outcome
from n3e.alarm import AlarmParams
from n3e.calibration import Published
from n3e.front import Declarations, Front, FrontPort, check_name, open_front
from n3e.layout import Cursor, array_bytes, pad
from n3e.message import PORT_IDS, PortCode, Segment
from n3e.monitor import Novelty, Projection
from n3e.policy import Policy, ResolverPolicy
from n3e.reader import ACT_FEATURES, ACTS, Act, Learning
from n3e.receiver import Receiver, SenderTable

MAGIC, FORMAT_VERSION = b"N3B\0", 1
_CONTAINER, _SECTION = struct.Struct("<4sHH"), struct.Struct("<HHI")
_FRONT, _FRONT_PORT = struct.Struct("<HBB24s32sHHHBBIIII"), struct.Struct("<BBHI")
_PORTS, _PORT, _SEGMENT = struct.Struct("<B3x"), struct.Struct("<BBH"), struct.Struct("<HHB3x")
_LISTENER, _SENDER = struct.Struct("<BBBx"), struct.Struct("<BBH")
_POLICY, _SELF = struct.Struct("<BBBBIH2xHBB"), struct.Struct("<H2x")
_NOVELTY, _COUNT, _PROJECTION = struct.Struct("<BxH"), struct.Struct("<B3x"), struct.Struct("<BbHi")
_ALARM, _LEVEL = struct.Struct("<BBBBHBx"), struct.Struct("<II")
_RESOLVER, _LEARNING, _ACT = struct.Struct("<BBBB"), struct.Struct("<BBHHBB"), struct.Struct("<iiiII")


@dataclass(frozen=True)
class Bundle:
    front: Front = None
    ports: tuple = None
    receiver: Receiver = None
    policy: Policy = None
    calibration: Published = None
    novelty: Novelty = None
    projections: tuple = None
    peers: Receiver = None
    alarms: tuple = None
    resolver: ResolverPolicy = None
    learning: Learning = None
    sampler: "Sampler" = None
    act: Act = None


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
    d, name = front.declared, front.runs.name.encode("ascii")
    out = _FRONT.pack(front.runs.version, len(name), 0, name, front.digest, *d.input_shape, len(d.ports), 0,
                      d.scratch_bytes, d.cost, d.state_bytes, len(front.blob))
    return out + b"".join(_FRONT_PORT.pack(p.port_id, 0, p.units, p.largest) for p in d.ports) + front.blob


def _read_front(r):
    """bundle.md, 2; front.md, 4: a well-formed header, the blob's digest, what it runs here and opening the blob,
    and declarations equal to the header's."""
    (version, name_length, reserved, name, digest, h, w, c, n_ports, reserved2, scratch, cost, state,
     blob_length) = r.take(_FRONT)
    ports = [r.take(_FRONT_PORT) for _ in range(n_ports)]
    blob = r.rest()
    if not 1 <= name_length <= len(name) or reserved or reserved2 or not 1 <= n_ports <= 4 or not (h and w and c) \
            or any(name[name_length:]) or any(p[1] for p in ports):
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
    """arithmetic.md, section 7: an int32 sum of `terms` products of at most `largest_term`, started at a
    bias, must not leave int32. Only a damaged or forged bundle breaks this."""
    if np.abs(np.asarray(bias, np.int64)).max(initial=0) + terms * largest_term > _INT32_MAX:
        raise ValueError("bundle: a bias lets an accumulator leave int32")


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

def _write_policy(p):
    return _POLICY.pack(p.sender_id, p.node_type, p.heartbeat_ticks, p.period_tenths, p.change_threshold,
                        p.front_version, p.stuck_ticks, p.rest_low, p.rest_high)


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


def _write_resolver(p):
    return _RESOLVER.pack(p.sender_id, p.task, p.heartbeat_ticks, p.period_tenths)


def _read_resolver(r):
    return ResolverPolicy(*r.take(_RESOLVER))


def _write_learning(learning):
    return _LEARNING.pack(learning.rebase_shift, learning.kind, learning.step, learning.confirm, learning.moments, 0)


def _read_learning(r):
    shift, kind, step, confirm, moments, reserved = r.take(_LEARNING)
    if reserved:
        raise ValueError(f"LEARNING's reserved byte is 0, not {reserved}")
    return Learning(shift, step, kind, confirm, moments)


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


def _write_act(act):
    return _ACT.pack(act.low, act.high, act.safe, act.slew, act.side_step)


def _read_act(r):
    return Act(*r.take(_ACT))


# name -> (tag, write, read), in tag order
_SECTIONS = {"front": (1, _write_front, _read_front), "ports": (2, _write_ports, _read_ports),
             "receiver": (3, _write_listener, _read_listener),
             "policy": (5, _write_policy, _read_policy), "calibration": (6, _write_calibration, _read_calibration),
             "novelty": (7, _write_novelty, _read_novelty), "projections": (8, _write_projections, _read_projections),
             "peers": (9, _write_listener, _read_listener), "alarms": (10, _write_alarms, _read_alarms),
             "resolver": (13, _write_resolver, _read_resolver), "learning": (14, _write_learning, _read_learning),
             "sampler": (15, _write_sampler, _read_sampler), "act": (17, _write_act, _read_act)}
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
    import n3e.graph  # noqa: F401  (registers n³'s operations, which a bundle's front may run on)
    parts = {}
    for tag, payload in sorted(_payloads(data).items()):
        if tag in _BY_TAG:
            name, read = _BY_TAG[tag]
            parts[name] = read(_Reader(payload, parts.get("front")))
    if parts.get("sampler") is not None and parts.get("front") is not None \
            and tuple(parts["front"].declared.input_shape) != (1, 1, 1):
        raise ValueError("bundle: a SAMPLER needs a front that reads 1 x 1 x 1 bytes (bundle.md, 16)")
    _check_acting(parts)
    return Bundle(**parts)


def _check_acting(parts):
    """bundle.md, 15 and 18: a reader that acts has an ACT section, one class and at most ACT_FEATURES features; an ACT
    section belongs to no other bundle."""
    learning, act = parts.get("learning"), parts.get("act")
    acts = learning is not None and learning.kind == ACTS
    if acts != (act is not None):
        raise ValueError("bundle: a reader that acts has an ACT section, and only it (bundle.md, 18)")
    if acts:
        receiver = parts.get("receiver")
        if receiver is None or len(receiver.bias) != 1 or receiver.weights.shape[0] > ACT_FEATURES:
            raise ValueError(f"bundle: a reader that acts reads one class from at most {ACT_FEATURES} features")
        if np.any(receiver.weights) or np.any(receiver.bias):
            raise ValueError("bundle: a reader that acts starts from an empty readout (arithmetic.md, 16l)")


# --- a device bundle (bundle.md, 17) ---------------------------------------------------------------------------------

DEVICE_TAG, REWARDS_TAG, PART_TAG = 16, 18, 32
NAME_BYTES, MAX_PARTS, MAX_NAMES = 32, 253, 255
DEVICE = 16
_DEVICE, _PART, _FEEDBACK = struct.Struct("<BBBBBBBBII"), struct.Struct("<BBBx"), struct.Struct("<BBBB")
_REWARDS, _REWARD = struct.Struct("<B3x"), struct.Struct("<HBBB3xI")      # the count; what follows a reward's two names
_INPUT = struct.Struct("<BBHHH")                       # an input's kind, reserved, its height, width, channels (bundle.md, 17)
FEEDBACK_KINDS = ("press", "target", "side")            # bundle.md, 17: what a feedback source gives
_KINDS = {"node": 1, "reader": 2}
READING, FRAME_INPUT = 0, 1


@dataclass(frozen=True)
class DevicePart:
    kind: str                       # "node" or "reader"
    sender_id: int
    index: int                      # a node's input, a reader's output, in the DEVICE section's order
    bundle: bytes


class DeviceFeedback(NamedTuple):
    """A feedback source of a device (bundle.md, 17)."""
    name: str
    output: int                     # the output it corrects, as an index into the device's
    names: int = None               # the class a press names; None: it says "wrong", or gives a target or a side
    kind: str = "press"
    late: int = 0                   # the most ticks a press comes after what it is about


@dataclass(frozen=True)
class DeviceBundle:
    device_id: int
    tick_us: int
    day_ticks: int
    commissioning_nights: int       # 0: no health
    parts: tuple                    # DevicePart, in ascending sender id
    inputs: tuple                   # names
    outputs: tuple
    feedback: tuple                 # DeviceFeedback
    mute: int = 0                   # 0 none, 1 at night, 2 within the day too (bundle.md, 17)
    inputs_kinds: tuple = ()        # per input: 0 a reading, 1 a frame (empty: every input a reading)
    inputs_shapes: tuple = ()       # per input: (height, width, channels), 1, 1, 1 for a reading
    rewards: tuple = ()             # DeviceReward
    inputs_every: tuple = ()        # per input: the ticks from one look at it to the next, 1 to 256 (empty: every tick)


@dataclass(frozen=True)
class DeviceReward:
    """One reward of a device, and the critic that judges it (bundle.md, 19)."""
    name: str
    output: int                     # the output it judges, as an index into the device's
    reads: tuple                    # the readings its critic is told, as indices into the device's inputs
    acts: tuple                     # names
    critic: str                     # n³'s own (critics/reward.md), "reward", or a project's
    version: int
    settings: bytes                 # the critic's


def _name(text):
    data = text.encode()
    if len(data) > NAME_BYTES:
        raise ValueError(f"a name is at most 31 bytes, not {text!r}")
    return data + bytes(NAME_BYTES - len(data))


def write_device_bundle(device):
    """Laid out as given: read_device_bundle is what refuses a device that cannot run."""
    head = _DEVICE.pack(device.device_id, len(device.parts), len(device.inputs), len(device.outputs),
                        len(device.feedback), device.commissioning_nights, device.mute, 0, device.tick_us,
                        device.day_ticks)
    kinds = tuple(device.inputs_kinds) or (0,) * len(device.inputs)
    shapes = tuple(device.inputs_shapes) or ((1, 1, 1),) * len(device.inputs)
    every = tuple(device.inputs_every) or (1,) * len(device.inputs)
    payload = (head + b"".join(_PART.pack(_KINDS[p.kind], p.sender_id, p.index) for p in device.parts)
               + b"".join(_name(n) for n in device.inputs)
               + b"".join(_INPUT.pack(kind, k - 1, *shape) for kind, k, shape in zip(kinds, every, shapes))
               + b"".join(_name(n) for n in device.outputs)
               + b"".join(_name(f.name) + _FEEDBACK.pack(f.output, 0 if f.names is None else f.names + 1,
                                                         FEEDBACK_KINDS.index(f.kind), f.late)
                          for f in device.feedback))
    sections = [(DEVICE_TAG, payload)] + ([(REWARDS_TAG, _write_rewards(device.rewards))] if device.rewards else [])
    sections += [(PART_TAG + k, p.bundle) for k, p in enumerate(device.parts)]
    out = _CONTAINER.pack(MAGIC, FORMAT_VERSION, len(sections))
    for tag, data in sections:
        out += _SECTION.pack(tag, 0, len(data)) + pad(data)
    return out


def _write_rewards(rewards):
    return _REWARDS.pack(len(rewards)) + b"".join(
        _name(r.name) + _name(r.critic) + _REWARD.pack(r.version, r.output, len(r.reads), len(r.acts), len(r.settings))
        + pad(bytes(r.reads)) + b"".join(_name(act) for act in r.acts) + r.settings for r in rewards)


def _read_rewards(data):
    r = Cursor(data)
    rewards = tuple(_read_reward(r) for _ in range(*r.take(_REWARDS)))
    if not rewards or r.at != len(r.data):
        raise ValueError("device bundle: a REWARDS section of another length than its count, or of none")
    return rewards


def _read_reward(r):
    name, critic = _read_name(r), _read_name(r)
    version, output, n_reads, n_acts, length = r.take(_REWARD)
    reads = bytes(r.take(struct.Struct(f"{len(pad(bytes(n_reads)))}s"))[0])[:n_reads]
    acts = tuple(_read_name(r) for _ in range(n_acts))
    return DeviceReward(name, output, tuple(reads), acts, critic, version, bytes(r.take(struct.Struct(f"{length}s"))[0]))


def _check_rewards(rewards, inputs_kinds, side_steps):
    """`side_steps`: per output that acts, by its index, how far a side moves it."""
    _distinct([r.name for r in rewards], "reward")
    _distinct([act for r in rewards for act in r.acts], "act")
    judged = [r.output for r in rewards]
    for r in rewards:
        if judged.count(r.output) > 1:
            raise ValueError(f"device bundle: reward {r.name!r} judges output {r.output}, which has another")
        if r.critic == outcome.NAME:
            continue
        if r.output not in side_steps:
            raise ValueError(f"device bundle: reward {r.name!r} judges output {r.output} by {r.critic!r}: a critic is for an output "
                             "that acts")
        if side_steps[r.output] == 0:
            raise ValueError(f"device bundle: reward {r.name!r} for an output whose ACT section has no side step")
        if len(set(r.reads)) != len(r.reads) or any(k >= len(inputs_kinds) or inputs_kinds[k] != READING for k in r.reads):
            raise ValueError(f"device bundle: reward {r.name!r} reads inputs {list(r.reads)}: inputs of readings, each once")
        if not r.acts:
            raise ValueError(f"device bundle: reward {r.name!r} has no act to judge")


def _check_outcome(reward, reader, sources):
    """An output that decides, by a reader 16n can teach."""
    if reader is None or reader.act is not None or reader.learning is None:
        raise ValueError(f"device bundle: reward {reward.name!r} is for an output that decides and learns, not output {reward.output}")
    learning, features = reader.learning, reader.receiver.weights.shape[0]
    if (learning.kind, learning.rebase_shift, learning.confirm) != (0, 0, 0) or features > outcome.FEATURES or len(reader.receiver.bias) < 2:
        raise ValueError(f"device bundle: reward {reward.name!r} is for a reader of corrections, not rebased and with no confirm step, of "
                         f"two classes or more and at most {outcome.FEATURES} features")
    if reward.reads or reward.acts:
        raise ValueError(f"device bundle: reward {reward.name!r} is told no readings and no acts")
    outcome.Settings.read(reward.settings).check(sources)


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
    device_id, n_parts, n_inputs, n_outputs, n_feedback, nights, mute, reserved, tick_us, day = r.take(_DEVICE)
    if not 1 <= n_parts <= MAX_PARTS or not 1 <= n_inputs <= MAX_NAMES or n_outputs > MAX_NAMES \
            or n_feedback > MAX_NAMES:
        raise ValueError(f"device bundle: 1 to {MAX_PARTS} parts, 1 to {MAX_NAMES} inputs, "
                         f"at most {MAX_NAMES} outputs and feedback sources")
    if reserved or mute > 2 or (mute and nights == 0):
        raise ValueError(f"device bundle: a mute of 0 to 2 (a mute needs health) and a reserved byte of 0, "
                         f"not {mute}, {reserved}")
    if tick_us < 1 or day < 2:
        raise ValueError(f"device bundle: a tick of at least 1 us and a day of at least 2 ticks, not {tick_us}, {day}")
    rows = [r.take(_PART) for _ in range(n_parts)]
    inputs = tuple(_read_name(r) for _ in range(n_inputs))
    names = tuple(r.take(_INPUT) for _ in range(n_inputs))
    inputs_kinds, inputs_shapes, inputs_every = _input_table(names)
    outputs = tuple(_read_name(r) for _ in range(n_outputs))
    feedback = tuple(_feedback(_read_name(r), *r.take(_FEEDBACK)) for _ in range(n_feedback))
    if r.at != len(r.data):
        raise ValueError("device bundle: a DEVICE section of another length than its counts")
    _distinct(list(inputs), "input")
    _distinct(list(outputs), "output")
    _distinct([name for name, *_ in feedback], "feedback source")
    for name, output, *_ in feedback:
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
        _check_part(part, inputs_kinds, inputs_shapes, inputs)
        parts.append(part)
    for o, name in enumerate(outputs):
        deciding = [p for p in parts if p.kind == "reader" and p.index == o]
        if len(deciding) != 1:
            raise ValueError(f"device bundle: output {name!r} is decided by {len(deciding)} readers, not 1")
    readers = {p.index: read_bundle(p.bundle) for p in parts if p.kind == "reader"}
    classes = {o: len(b.receiver.bias) for o, b in readers.items()}
    acting = {o: b.act for o, b in readers.items() if b.act is not None}
    moments = {o: b.learning.moments if b.learning else 0 for o, b in readers.items()}
    rewards = _read_rewards(payloads[REWARDS_TAG]) if REWARDS_TAG in payloads else ()
    weighed = {r.output for r in rewards if r.critic == outcome.NAME}
    for name, output, named, kind, late in feedback:
        if late > moments[output]:
            raise ValueError(f"device bundle: feedback {name!r} comes up to {late} ticks late, and its output's reader "
                             f"keeps {moments[output]}")
        if (kind == "press") == (output in acting) or (kind != "press" and named is not None):
            raise ValueError(f"device bundle: feedback {name!r} gives a {kind}: a press corrects an output that "
                             "decides, a target or a side one that acts, and only a press names a class")
        if kind == "side" and acting[output].side_step == 0:
            raise ValueError(f"device bundle: side {name!r} for an output whose ACT section has no side step")
        if kind == "side" and sum(f.output == output and f.kind == "side" for f in feedback) > 1:
            raise ValueError(f"device bundle: output {output} has more than one side source")
        if kind != "press":
            continue
        if named is None and classes[output] != 2 and output not in weighed:
            raise ValueError(f"device bundle: feedback {name!r} says \"wrong\" to output {output}, of "
                             f"{classes[output]} classes")
        if named is not None and named >= classes[output]:
            raise ValueError(f"device bundle: feedback {name!r} names class {named}, of {classes[output]}")
    _check_rewards(rewards, inputs_kinds, {o: act.side_step for o, act in acting.items()})
    for r in rewards:
        if r.critic == outcome.NAME:
            _check_outcome(r, readers.get(r.output), sum(f.output == r.output for f in feedback))
    return DeviceBundle(device_id, tick_us, day, nights, tuple(parts), inputs, outputs, feedback, mute,
                        inputs_kinds, inputs_shapes, rewards, inputs_every)


def _input_table(names):
    """The inputs' kinds and shapes, and the ticks from one look to the next, from their table (bundle.md, 17): an input's kind
    above 1, a reading of another shape than 1 x 1 x 1, a frame with a side or its channels 0, all refused."""
    inputs_kinds, inputs_shapes, inputs_every = [], [], []
    for kind, between, height, width, channels in names:
        if kind > 1:
            raise ValueError(f"device bundle: an input's kind is 0 a reading or 1 a frame, not {kind}")
        shape = (height, width, channels)
        if kind == READING and shape != (1, 1, 1):
            raise ValueError(f"device bundle: a reading's shape is 1 x 1 x 1, not {shape}")
        if kind == FRAME_INPUT and not all(shape):
            raise ValueError(f"device bundle: a frame's sides and channels are 1 or more, not {shape}")
        inputs_kinds.append(kind)
        inputs_shapes.append(shape)
        inputs_every.append(between + 1)
    return tuple(inputs_kinds), tuple(inputs_shapes), tuple(inputs_every)


def _feedback(name, output, named, kind, late):
    """`named`: 0 for "wrong", c + 1 for class c."""
    if kind >= len(FEEDBACK_KINDS):
        raise ValueError(f"device bundle: a feedback source's kind is 0 to 2, not {kind}")
    return DeviceFeedback(name, output, None if named == 0 else named - 1, FEEDBACK_KINDS[kind], late)


def _check_part(part, inputs_kinds, inputs_shapes, inputs):
    bundle = read_bundle(part.bundle)
    if part.kind == "node":
        if bundle.policy is None or bundle.front is None:
            raise ValueError(f"device bundle: part {part.sender_id} is not a node bundle")
        kind, shape = inputs_kinds[part.index], inputs_shapes[part.index]
        if kind == READING:
            if bundle.sampler is None:
                raise ValueError(f"device bundle: node {part.sender_id} has no SAMPLER section")
        else:
            if bundle.sampler is not None:
                raise ValueError(f"device bundle: node {part.sender_id} of a frame has a SAMPLER section")
            if tuple(bundle.front.declared.input_shape) != shape:
                raise ValueError(
                    f"device bundle: node {part.sender_id}'s front reads {tuple(bundle.front.declared.input_shape)}, "
                    f"not its frame {shape} of input {inputs[part.index]!r}")
        sender = bundle.policy.sender_id
    else:
        if bundle.resolver is None or bundle.receiver is None:
            raise ValueError(f"device bundle: part {part.sender_id} is not a reader bundle")
        sender = bundle.resolver.sender_id
    if sender != part.sender_id:
        raise ValueError(f"device bundle: part {part.sender_id}'s bundle is sender {sender}'s")
