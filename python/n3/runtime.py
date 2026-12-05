"""The public face of n3's one runtime (the C runtime, reached through n3._native).

    Node, Resolver, Device, DeviceLoop, Health, Liveness, Rhythm, Front, Slice
    offer            offer an outside front plug-in beside n3's
    N3Error          a call the runtime refused; .code is its N3_ERR_*
    NodeReport, ResolverReport, Readout, AlarmState, HealthLine, HealthNight, DeviceTick, Night, LoopTick
    C                the header's N3_* constants as a namespace; each is also a module-level name
    RUNTIME          the runtime as n3.conformance takes it

A runtime object is opened from bundle bytes alone. Builder parts (n3.parts) reach it only through a
`from_parts` classmethod, so passing parts where bytes are meant is a TypeError, never a silent dispatch.
"""
import struct
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from n3._native import (C, DEFINES, N3Error, _Bundle, _Messages, _bytes, _check, _ids, ffi,
                        include_flags, layout_expression, layout_probes, layout_value, lib, offer,
                        offered)
from n3.bundle import read_device_bundle

globals().update(DEFINES)
_NODE_REPORT, _RESOLVER_REPORT = struct.Struct("<BBBBB3xIII16s"), struct.Struct("<BBBB16s")
SENT_NOTHING, SENT_PORTS = 0, N3_KIND_PORTS
SENT_DECISION = N3_KIND_DECISION
NO_DECISION, ROLE_ACTIVE = 255, 1


def _bundle_bytes(bundle, what):
    if not isinstance(bundle, (bytes, bytearray, memoryview)):
        raise TypeError(f"a {what} is opened from bundle bytes, not {type(bundle).__name__}; "
                        f"builder parts go through {what}.from_parts")
    return bytes(bundle)

# --- a node -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class NodeReport:
    cls: int
    confidence: int
    sent: int
    valid: int
    fired: int
    novelty: int
    peer_deviation: int
    cross_distance: int
    card: bytes
    out: bytes

    def pack(self):
        return _NODE_REPORT.pack(self.cls, self.confidence, self.sent, self.valid, self.fired, self.novelty,
                                 self.peer_deviation, self.cross_distance, self.card)


@dataclass(frozen=True)
class AlarmState:
    """An alarm as the reference's n3.alarm.Alarm reads (arithmetic.md, 11): its running level against its levels."""
    calibrated: bool
    armed: bool
    run: int
    usual: int
    threshold: int

    @property
    def active(self):
        return self.calibrated and not self.armed


class Node:
    def __init__(self, bundle, plugins=None):
        self._bundle = _Bundle(_bundle_bytes(bundle, "Node"))
        self._node = ffi.new("n3_node_t *")
        _check(lib.n3_node_open(self._node, self._bundle.data, self._bundle.length, plugins or offered()), "n3_node_open")
        self._state = ffi.new("n3_node_state_t *")
        lib.n3_node_start(self._node, self._state)
        self._scratch = ffi.new("uint8_t[]", max(1, self._node.scratch_bytes))
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)
        declared = self._node.front.declared
        self.frame_bytes = declared.in_h * declared.in_w * declared.in_c
        peers = self._node.peers
        self.listening = [peers.senders[k].id for k in range(peers.n_senders)] if self._node.has_peers else []
        self._tick = None                                   # this tick's report and message, from sense to finish

    @classmethod
    def from_parts(cls, parts, plugins=None):
        from n3.parts import node_to_bundle
        return cls(node_to_bundle(parts), plugins)

    sender_id = property(lambda self: self._node.sender_id)
    node_type = property(lambda self: self._node.node_type)
    heartbeat_ticks = property(lambda self: self._node.heartbeat_ticks)
    period_tenths = property(lambda self: self._node.period_tenths)
    units = property(lambda self: self._node.units)
    muted = property(lambda self: _ids(self.listening, self._state.muted))
    on_shadow = property(lambda self: bool(self._state.on_shadow))
    canary_drift = property(lambda self: self._state.canary_drift)
    canary_alarm = property(lambda self: bool(self._state.canary_alarm))

    @property
    def code(self):
        return np.frombuffer(ffi.buffer(self._state.z, 2 * self.units), np.int16).copy()

    @property
    def alarms(self):
        """Novelty, peer deviation and cross-modal distance, in the order of N3_ALARM_*."""
        return tuple(AlarmState(bool(a.calibrated), bool(a.armed), a.run, a.usual, a.threshold)
                     for a in (self._state.alarms[k] for k in range(3)))

    def frame(self, x):
        """The sensor frame as the tick takes it, refused before anything changes when its size is not the front's."""
        if not isinstance(x, np.ndarray) or x.dtype != np.uint8 or x.size != self.frame_bytes:
            raise ValueError(f"node {self.sender_id} reads frames of {self.frame_bytes} uint8 bytes, not {x!r:.40}")
        return np.ascontiguousarray(x).tobytes()

    def step(self, x, heard=()):
        frame, messages = self.frame(x), _Messages(heard)
        written, report = ffi.new("size_t *"), ffi.new("n3_report_t *")
        _check(lib.n3_node_step(self._node, self._state, frame, messages.pointers, messages.lengths, messages.count,
                                self._scratch, len(self._scratch), self._out, len(self._out), written, report),
               "n3_node_step")
        return self._report(report, _bytes(self._out, written[0]))

    def sense(self, x):
        """Steps 0 to 4: the ports message the node sends this tick (b"" if none)."""
        frame, written, report = self.frame(x), ffi.new("size_t *"), ffi.new("n3_report_t *")
        _check(lib.n3_node_sense(self._node, self._state, frame, self._scratch, len(self._scratch), self._out,
                                 len(self._out), written, report), "n3_node_sense")
        self._tick = (report, _bytes(self._out, written[0]))
        return self._tick[1]

    def listen(self, heard=()):
        messages, report = _Messages(heard), self._tick[0] if self._tick else ffi.new("n3_report_t *")
        _check(lib.n3_node_listen(self._node, self._state, messages.pointers, messages.lengths, messages.count,
                                  report), "n3_node_listen")

    def finish(self):
        report, out = self._tick if self._tick else (ffi.new("n3_report_t *"), b"")
        _check(lib.n3_node_finish(self._node, self._state, report), "n3_node_finish")
        self._tick = None
        return self._report(report, out)

    @staticmethod
    def _report(report, out):
        return NodeReport(report.cls, report.confidence, report.sent, report.valid, report.fired, report.novelty,
                          report.peer_deviation, report.cross_distance, _bytes(report.card, C.N3_CARD_BYTES), out)

    def card(self):
        card = ffi.new("uint8_t[]", C.N3_CARD_BYTES)
        lib.n3_node_card(self._node, self._state, card)
        return _bytes(card, len(card))

    def check_canaries(self):
        return _check(lib.n3_node_check_canaries(self._node, self._state, self._scratch, len(self._scratch)),
                      "n3_node_check_canaries")

    def rollback(self):
        _check(lib.n3_node_rollback(self._node, self._state), "n3_node_rollback")

    def mute(self, sender_id):
        _check(lib.n3_node_mute(self._node, self._state, sender_id), "n3_node_mute")

    def unmute(self, sender_id):
        _check(lib.n3_node_unmute(self._node, self._state, sender_id), "n3_node_unmute")

    def recalibrate(self):
        lib.n3_node_recalibrate(self._node, self._state)

    def publish_calibration(self):
        """The calibration update (protocol.md, section 6): its fragments, one transmission each."""
        written, parts = ffi.new("size_t *"), []
        for k in range(lib.n3_calibration_fragments(ffi.addressof(self._node, "calibration"))):
            _check(lib.n3_node_publish(self._node, self._state, k, self._out, len(self._out), written),
                   "n3_node_publish")
            parts.append(_bytes(self._out, written[0]))
        return parts

    ticks = property(lambda self: self._state.counters.ticks)

    @property
    def front_state(self):
        """The active front's own state (front.md, 6)."""
        front = self._node.shadow if self._state.on_shadow else self._node.front
        return _bytes(self._state.front_state, front.declared.state_bytes)

    @property
    def canary_budget(self):
        return self._state.canary_budget

    @canary_budget.setter
    def canary_budget(self, budget):
        _check(lib.n3_node_canary_budget(self._node, self._state, budget), "n3_node_canary_budget")

    def measure_canaries(self, first, count, shadow=False):
        """D over canaries first to first + count - 1, through the shadow front or the live one (section 14)."""
        distance = ffi.new("uint32_t *")
        _check(lib.n3_canary_measure(self._node, int(shadow), first, count, self._scratch, len(self._scratch),
                                     distance), "n3_canary_measure")
        return distance[0]

    def decide_canaries(self, distance, shadow):
        """The decision on D over every canary: the drift, or None when the front measured is no longer active."""
        drift = lib.n3_node_decide_canaries(self._node, self._state, int(shadow), distance)
        return None if drift == C.N3_ERR_IGNORED else _check(drift, "n3_node_decide_canaries")


# --- a resolver ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ResolverReport:
    decision: int
    role: int
    used: int
    sent: int
    card: bytes
    out: bytes

    def pack(self):
        return _RESOLVER_REPORT.pack(self.decision, self.role, self.used, self.sent, self.card)


@dataclass(frozen=True)
class Readout:
    weights: np.ndarray             # features x classes
    bias: np.ndarray


class Resolver:
    def __init__(self, bundle):
        self._bundle = _Bundle(_bundle_bytes(bundle, "Resolver"))
        self._resolver = ffi.new("n3_resolver_t *")
        _check(lib.n3_resolver_open(self._resolver, self._bundle.data, self._bundle.length), "n3_resolver_open")
        self._state = ffi.new("n3_resolver_state_t *")
        lib.n3_resolver_start(self._resolver, self._state)
        receiver = self._resolver.receiver
        self.senders = [receiver.senders[k].id for k in range(receiver.n_senders)]
        self.learns_naturally = bool(self._resolver.learns) and self._resolver.kind == C.N3_LEARN_NATURAL
        self._natural = self._work = None
        if self.learns_naturally:
            self._natural, self._work = ffi.new("n3_natural_t *"), ffi.new("n3_natural_work_t *")
            lib.n3_natural_start(self._resolver, self._natural)
        self._out = ffi.new("uint8_t[]", C.N3_DECISION_BYTES)

    @classmethod
    def from_parts(cls, parts):
        from n3.parts import resolver_to_bundle
        return cls(resolver_to_bundle(parts))

    sender_id = property(lambda self: self._resolver.sender_id)
    node_type = property(lambda self: C.N3_SENDER_RESOLVER)
    heartbeat_ticks = property(lambda self: self._resolver.heartbeat_ticks)
    period_tenths = property(lambda self: self._resolver.period_tenths)
    muted = property(lambda self: _ids(self.senders, self._state.muted))
    decision = property(lambda self: self._state.decision)

    def hears(self, sender_id):
        return sender_id in self.senders

    @property
    def readout(self):
        receiver = self._resolver.receiver
        n = receiver.n_features * receiver.n_classes
        weights = np.frombuffer(ffi.buffer(self._state.weights, 4 * n), np.int32).reshape(receiver.n_features, -1)
        bias = np.frombuffer(ffi.buffer(self._state.bias, 4 * receiver.n_classes), np.int32)
        return Readout(weights.copy(), bias.copy())

    def step(self, heard=()):
        messages = _Messages(heard)
        written, report = ffi.new("size_t *"), ffi.new("n3_resolver_report_t *")
        _check(lib.n3_resolver_step(self._resolver, self._state, messages.pointers, messages.lengths, messages.count,
                                    self._out, len(self._out), written, report), "n3_resolver_step")
        return ResolverReport(report.decision, report.role, report.used, report.sent,
                              _bytes(report.card, C.N3_CARD_BYTES), _bytes(self._out, written[0]))

    def mute(self, sender_id):
        _check(lib.n3_resolver_mute(self._resolver, self._state, sender_id), "n3_resolver_mute")

    def unmute(self, sender_id):
        _check(lib.n3_resolver_unmute(self._resolver, self._state, sender_id), "n3_resolver_unmute")

    def correct(self, right):
        if self.learns_naturally:
            return _check(lib.n3_reader_correct(self._resolver, self._state, self._natural, self._work, right),
                          "n3_reader_correct")
        return _check(lib.n3_resolver_correct(self._resolver, self._state, right), "n3_resolver_correct")

    def wrong(self):
        if self.learns_naturally:
            return _check(lib.n3_reader_wrong(self._resolver, self._state, self._natural, self._work), "n3_reader_wrong")
        return _check(lib.n3_resolver_wrong(self._resolver, self._state), "n3_resolver_wrong")

    def reset(self, day):
        """A reset (arithmetic.md, 16e; decisions 45 and 52): the past weighs one day of `day` presses."""
        if self.learns_naturally:
            return _check(lib.n3_reader_reset(self._resolver, self._state, self._natural, self._work, int(day)),
                          "n3_reader_reset")
        return _check(lib.n3_resolver_reset(self._resolver, self._state, int(day)), "n3_resolver_reset")

    def night(self):
        return _check(lib.n3_reader_night(self._resolver, self._state, self._natural or ffi.NULL,
                                          self._work or ffi.NULL), "n3_reader_night")

    @property
    def input(self):
        """The input of its last decision, as a reader learns from it (arithmetic.md, 16e)."""
        n = self._resolver.receiver.n_features
        return np.frombuffer(ffi.buffer(self._state.input, 2 * n), np.int16).copy()

    @property
    def statistics(self):
        """A natural reader's kept statistics (16f): per class its count, and the sum of its rows [X_BIAS, input]."""
        if not self.learns_naturally:
            return None
        k, d = self._natural.n_classes, self._natural.d
        return SimpleNamespace(count=np.array([self._natural.count[c] for c in range(k)], np.int64),
                               sum=np.array([[self._natural.sum[c][j] for j in range(d)] for c in range(k)], np.int64))


# --- a device -----------------------------------------------------------------------------------------------------

class Rhythm:
    """A device's pacemaker (n3_rhythm_*, arithmetic.md, 16c): its tick, a silent count per hosted sender, and one
    heartbeat for all of them. hosted: sender id -> sender type."""

    def __init__(self, device_id, heartbeat_ticks, period_tenths, hosted):
        if not 1 <= len(hosted) <= C.N3_MAX_HOSTED or not 1 <= heartbeat_ticks <= 255:
            raise ValueError(f"a device hosts 1 to {C.N3_MAX_HOSTED} senders and beats every 1 to 255 ticks")
        self.hosted = sorted(hosted)
        self._rhythm = ffi.new("n3_rhythm_t *")
        _check(lib.n3_rhythm_start(self._rhythm, device_id, heartbeat_ticks, period_tenths,
                                   ffi.new("uint8_t[]", self.hosted), ffi.new("uint8_t[]", [hosted[s] for s in self.hosted]),
                                   len(self.hosted)), "n3_rhythm_start")
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)

    device_id = property(lambda self: self._rhythm.device_id)
    ticks = property(lambda self: self._rhythm.ticks)
    missed_ticks = property(lambda self: self._rhythm.missed)

    def tick(self):
        """Starts a device tick; its trace id."""
        return lib.n3_rhythm_tick(self._rhythm)

    def transmitted(self, sender_id):
        _check(lib.n3_rhythm_transmitted(self._rhythm, sender_id), f"n3_rhythm_transmitted ({sender_id})")

    def end_tick(self):
        return lib.n3_rhythm_end_tick(self._rhythm) == 1

    def missed(self, n):
        return _check(lib.n3_rhythm_missed(self._rhythm, n), "n3_rhythm_missed") == 1

    def heartbeat(self, cards):
        """cards: sender id -> its card (N3_CARD_BYTES), one for every hosted sender."""
        if set(cards) != set(self.hosted) or any(len(cards[s]) != C.N3_CARD_BYTES for s in self.hosted):
            raise ValueError(f"a heartbeat takes a card of {C.N3_CARD_BYTES} bytes for each of {self.hosted}")
        written = ffi.new("size_t *")
        _check(lib.n3_rhythm_heartbeat(self._rhythm, b"".join(cards[s] for s in self.hosted), self._out,
                                       len(self._out), written), "n3_rhythm_heartbeat")
        return _bytes(self._out, written[0])


@dataclass(frozen=True)
class DeviceTick:
    """What one tick of a device did."""
    frames: tuple           # the transmissions, in order: nodes' messages, decisions, the heartbeat
    nodes: dict             # sender id -> the node's report
    resolvers: dict         # sender id -> the resolver's report
    heartbeat: bytes        # b"" when none was due


@dataclass(frozen=True)
class Night:
    health: object          # health's report, or None on a device without health


@dataclass(frozen=True)
class LoopTick:
    """What one tick of the device loop did."""
    presses: tuple          # the feedback sources taken before it
    learnt: tuple           # the ones whose press changed the readout (a mistake)
    resets: tuple           # the ones whose reset was taken before it
    forgets: tuple          # the ones whose forget was taken before it
    night: Night            # None when no night ran before it
    decisions: tuple        # per output, its reader's decision this tick
    frames: tuple
    nodes: dict
    resolvers: dict
    heartbeat: bytes


class Device:
    """A device's tick as the application runs it (n3.h, the Rhythm Machine), with the reference's interface
    (spec/arithmetic.md, section 16c): sense, its nodes in ascending sender id; finish, their listening, then its resolvers on what
    they heard and what the nodes sent, then the heartbeat when one is due. A resolver hears its device's nodes the
    same tick, everything else the next. `health`, an n3.health.HealthSettings, or None for none."""
    def __init__(self, device_id, nodes=(), resolvers=(), health=None):
        self.nodes = {n.sender_id: n for n in sorted(nodes, key=lambda n: n.sender_id)}
        self.resolvers = {r.sender_id: r for r in sorted(resolvers, key=lambda r: r.sender_id)}
        hosted = sorted({**self.nodes, **self.resolvers}.items())
        if len(hosted) != len(nodes) + len(resolvers):
            raise ValueError("every sender on a device has its own sender id")
        if not hosted:
            raise ValueError("a device hosts at least one node or resolver")
        heartbeat_ticks, _, period = min((c.heartbeat_ticks, s, c.period_tenths) for s, c in hosted)
        self.device_id = device_id
        self.rhythm = Rhythm(device_id, heartbeat_ticks, period, {s: c.node_type for s, c in hosted})
        self._local, self._ports = [], None             # (sender, bytes) sent the tick before; this tick's ports
        self.health = None if health is None else self._health(health)

    def _health(self, settings):
        if set(settings.inputs) != set(self.nodes):
            raise ValueError(f"health names an input for each node: {sorted(self.nodes)}")
        return Health([(s, settings.inputs[s], n.units) for s, n in self.nodes.items()], settings.day_ticks,
                      settings.commissioning_nights)

    def sense(self, inputs):
        """inputs: node sender id -> its sensor frame. Starts the tick; returns the nodes' ports messages."""
        if set(inputs) != set(self.nodes):
            raise ValueError(f"one input per node: {sorted(self.nodes)}")
        frames = {s: node.frame(inputs[s]) for s, node in self.nodes.items()}     # refused before anything changes
        self.rhythm.tick()
        self._ports = {s: node.sense(np.frombuffer(frames[s], np.uint8)) for s, node in self.nodes.items()}
        if self.health is not None:
            self.health.observe({s: node.code for s, node in self.nodes.items()})
        return [p for p in self._ports.values() if p]

    def finish(self, heard=()):
        """The rest of the tick, on the radio messages (bytes) that arrived: listening, the resolvers, the heartbeat."""
        if self._ports is None:
            raise RuntimeError("no tick in progress: call sense first")
        heard, before = list(heard), self._local
        nodes = {}
        for s, node in self.nodes.items():
            node.listen(heard + [d for sender, d in before if sender != s])
            nodes[s] = node.finish()
        sent_now = [(s, r.out) for s, r in nodes.items() if r.out]
        resolvers = {}
        for s, resolver in self.resolvers.items():
            local = [d for _, d in sent_now] + [d for sender, d in before
                                                if sender in (*self.resolvers, self.device_id) and sender != s]
            resolvers[s] = resolver.step(heard + local)
        sent_now += [(s, r.out) for s, r in resolvers.items() if r.out]
        for s, _ in sent_now:
            self.rhythm.transmitted(s)
        heartbeat = b""
        if self.rhythm.end_tick():
            heartbeat = self.rhythm.heartbeat({**{s: r.card for s, r in nodes.items()},
                                               **{s: r.card for s, r in resolvers.items()}})
        self._local, self._ports = sent_now + ([(self.device_id, heartbeat)] if heartbeat else []), None
        return DeviceTick(tuple(d for _, d in sent_now) + ((heartbeat,) if heartbeat else ()), nodes, resolvers,
                          heartbeat)

    def step(self, inputs, heard=()):
        self.sense(inputs)
        return self.finish(heard)

    ticks = property(lambda self: self.rhythm.ticks)

    def publish_calibration(self, node_id):
        """A node's calibration update (protocol.md, section 7): its fragments, which count as the node speaking."""
        if node_id not in self.nodes:
            raise ValueError(f"node {node_id} is not on device {self.device_id}")
        fragments = self.nodes[node_id].publish_calibration()
        self.rhythm.transmitted(node_id)
        return fragments

    def night(self):
        """Health's night, its mutes and unmutes in every resolver that hears those senders, then each natural reader's
        refit (arithmetic.md, 16g). Returns health's report, or None without health."""
        report = None if self.health is None else self.health.night()
        for resolver in self.resolvers.values():
            if report is not None:
                for s in (s for s in report.muted if resolver.hears(s)):
                    resolver.mute(s)
                for s in (s for s in report.unmuted if resolver.hears(s)):
                    resolver.unmute(s)
            if resolver.learns_naturally:
                resolver.night()
        return report


# --- health -------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class HealthLine:
    sender: int
    input: object
    worth: int                      # None where the runtime says N3_HEALTH_NONE
    inward: int
    between: int
    flagged: bool
    damaged: bool
    muted: bool
    baseline: int
    severity: int


@dataclass(frozen=True)
class HealthNight:
    nodes: tuple
    named: list
    muted: list
    unmuted: list

    def node(self, sender):
        return next(n for n in self.nodes if n.sender == sender)


def _known(value):
    return None if value == C.N3_HEALTH_NONE else value


def _health_night(report, inputs):
    """A night's n3_health_report_t, as the reference reports it; `inputs` names the runtime's input numbers."""
    lines = [report.nodes[k] for k in range(report.n_nodes)]
    nodes = tuple(HealthLine(n.sender, inputs[n.input], _known(n.worth), _known(n.inward), _known(n.between),
                             bool(n.flags & C.N3_HEALTH_FLAGGED), bool(n.flags & C.N3_HEALTH_DAMAGED),
                             bool(n.flags & C.N3_HEALTH_MUTED), _known(n.baseline), _known(n.severity))
                  for n in lines)
    named = list(dict.fromkeys(inputs[n.input] for n in lines if n.flags & C.N3_HEALTH_NAMED))
    return HealthNight(nodes, named, [n.sender for n in lines if n.flags & C.N3_HEALTH_MUTED_TONIGHT],
                       [n.sender for n in lines if n.flags & C.N3_HEALTH_UNMUTED_TONIGHT])


class Health:
    def __init__(self, nodes, day_ticks, commissioning_nights):
        """nodes: (sender id, input, units) each, in ascending sender id; an input is any value, the runtime numbers
        them in their order."""
        nodes = [tuple(n) for n in nodes]
        self._inputs = list(dict.fromkeys(i for _, i, _ in nodes))
        self._senders = [s for s, _, _ in nodes]
        self._health, self._work = ffi.new("n3_health_t *"), ffi.new("n3_health_work_t *")
        _check(lib.n3_health_start(self._health, len(nodes), ffi.new("uint8_t[]", self._senders),
                                   ffi.new("uint8_t[]", [self._inputs.index(i) for _, i, _ in nodes]),
                                   ffi.new("uint8_t[]", [u for _, _, u in nodes]), day_ticks, commissioning_nights),
               "n3_health_start")

    def observe(self, z):
        """z: sender id -> the node's codes this tick; refused with nothing changed unless one row of its units for
        every node, each within the clamp of z."""
        nodes = self._health.nodes
        if set(z) != set(self._senders) or any(len(z[s]) != nodes[k].units for k, s in enumerate(self._senders)):
            raise ValueError(f"health observes the codes of {self._senders}, each of its units")
        rows = [ffi.from_buffer("int16_t[]", np.ascontiguousarray(z[s], np.int16)) for s in self._senders]
        _check(lib.n3_health_observe(self._health, ffi.new("const int16_t *[]", rows)), "n3_health_observe")

    def night(self):
        report = ffi.new("n3_health_report_t *")
        _check(lib.n3_health_night(self._health, self._work, report), "n3_health_night")
        return _health_night(report, self._inputs)

    tick = property(lambda self: self._health.tick)

    def _node(self, sender):
        return self._health.nodes[self._senders.index(sender)]

    def others(self, sender):
        """Its mates and relations (16g), by sender id."""
        node = self._node(sender)
        return [self._senders[node.others[k]] for k in range(node.n_others)]

    @property
    def muted(self):
        return {s for k, s in enumerate(self._senders) if self._health.nodes[k].muted}

    @property
    def baseline(self):
        return {s: self._health.nodes[k].baseline for k, s in enumerate(self._senders)
                if self._health.nodes[k].has_baseline}


# --- liveness -----------------------------------------------------------------------------------------------------

class Liveness:
    """The listening side of the Rhythm Machine (arithmetic.md, 15). links: each sender's link id, by sender index;
    expected_period_ms: the period assumed for a sender until its first card (0 = none)."""

    def __init__(self, links, expected_period_ms=0):
        self._count = len(links)
        self._senders = ffi.new("n3_liveness_t[]", max(1, self._count))
        lib.n3_liveness_init(self._senders, self._count, ffi.new("uint8_t[]", list(links) or [0]))
        if expected_period_ms:
            lib.n3_liveness_expect(self._senders, self._count, expected_period_ms)

    @property
    def senders(self):
        """Each sender's learnt rhythm: its mean gap (in 1/16 ms) and the gaps counted."""
        return [SimpleNamespace(mean=self._senders[k].mean, gaps=self._senders[k].gaps) for k in range(self._count)]

    def heard(self, index, now, period_tenths=None):
        lib.n3_liveness_heard(self._senders + index, now & 0xFFFFFFFF, period_tenths or 0)     # time wraps (15)

    def suspected(self, index, now):
        return bool(lib.n3_liveness_suspected(self._senders + index, now & 0xFFFFFFFF))

    def link_alarm(self, index, now):
        return bool(lib.n3_liveness_link_alarm(self._senders, self._count, index, now & 0xFFFFFFFF))


# --- the device loop --------------------------------------------------------------------------------------------------

class DeviceLoop:
    """n3_device_* (section 16h): readings and actions as Python callables."""

    def __init__(self, bundle, plugins=None):
        bundle = _bundle_bytes(bundle, "DeviceLoop")
        self.bundle = read_device_bundle(bundle)
        self._bundle = _Bundle(bundle)
        self._device, self._kept = ffi.new("n3_device_t *"), ffi.new("n3_device_kept_t *")
        _check(lib.n3_device_open(self._device, self._bundle.data, self._bundle.length, plugins or offered(),
                                  self._kept), "n3_device_open")
        self._report, self._callbacks, self._inputs = ffi.new("n3_device_report_t *"), [], set()

    def _wired(self, status, what, name):
        if status == C.N3_ERR_MISSING:
            raise KeyError(f"the device has no {what} {name!r}")
        return _check(status, f"n3_device_{what}")

    def input(self, name, read):
        callback = ffi.callback("int32_t(void *)", lambda context: int(read()))
        self._callbacks.append(callback)
        self._wired(lib.n3_device_input(self._device, name.encode(), callback, ffi.NULL), "input", name)
        self._inputs.add(name)

    def output(self, name, act):
        callback = ffi.callback("void(void *, uint8_t)", lambda context, decision: act(decision))
        self._callbacks.append(callback)
        self._wired(lib.n3_device_output(self._device, name.encode(), callback, ffi.NULL), "output", name)

    def feedback(self, name):
        return self._wired(lib.n3_device_feedback(self._device, name.encode()), "feedback source", name)

    def wrong(self, feedback):
        _check(lib.n3_device_wrong(self._device, feedback), "n3_device_wrong")

    def reset(self, feedback, day):
        """A reset (arithmetic.md, 16h): its reader forgets to one `day` of presses at the next tick."""
        _check(lib.n3_device_reset(self._device, feedback, int(day)), "n3_device_reset")

    def forget(self, feedback):
        """A forget (arithmetic.md, 16h): its reader goes back to its bundle's readout at the next tick."""
        _check(lib.n3_device_forget(self._device, feedback), "n3_device_forget")

    def save(self):
        """What the readers learnt, as bytes to keep across restarts (arithmetic.md, 16i)."""
        written = ffi.new("size_t *")
        _check(lib.n3_device_save(self._device, ffi.NULL, 0, written), "n3_device_save")
        out = ffi.new("uint8_t[]", written[0])
        _check(lib.n3_device_save(self._device, out, written[0], written), "n3_device_save")
        return _bytes(out, written[0])

    def restore(self, saved):
        """Takes saved bytes back, on a device of the same bundle (arithmetic.md, 16i)."""
        _check(lib.n3_device_restore(self._device, saved, len(saved)), "n3_device_restore")

    def missed(self, n):
        _check(lib.n3_device_missed(self._device, n), "n3_device_missed")

    def tick(self):
        status, r, d = lib.n3_device_tick(self._device, self._report), self._report, self._device
        if status == C.N3_ERR_STATE:
            unwired = [n for n in self.bundle.inputs if n not in self._inputs]
            raise RuntimeError(f"no reading wired for {', '.join(unwired)}")
        _check(status, "n3_device_tick")
        side = d.now ^ 1                                # the buffer this tick sent from

        def sent(slot):
            return _bytes(d.sent[side][slot], d.sent_len[side][slot])

        nodes = {d.nodes[k].sender_id: NodeReport(n.cls, n.confidence, n.sent, n.valid, n.fired, n.novelty,
                                                  n.peer_deviation, n.cross_distance, _bytes(n.card, C.N3_CARD_BYTES),
                                                  sent(k))
                 for k, n in ((k, r.nodes[k]) for k in range(r.n_nodes))}
        readers = {d.readers[k].sender_id: ResolverReport(n.decision, n.role, n.used, n.sent,
                                                          _bytes(n.card, C.N3_CARD_BYTES), sent(r.n_nodes + k))
                   for k, n in ((k, r.readers[k]) for k in range(r.n_readers))}
        night = None
        if r.night:
            night = Night(_health_night(r.health, self.bundle.inputs) if self.bundle.commissioning_nights else None)
        return LoopTick(presses=tuple(name for k, (name, _) in enumerate(self.bundle.feedback) if r.presses >> k & 1),
                        learnt=tuple(name for k, (name, _) in enumerate(self.bundle.feedback) if r.learnt >> k & 1),
                        resets=tuple(name for k, (name, _) in enumerate(self.bundle.feedback) if r.resets >> k & 1),
                        forgets=tuple(name for k, (name, _) in enumerate(self.bundle.feedback) if r.forgets >> k & 1),
                        night=night, decisions=tuple(r.decisions[k] for k in range(len(self.bundle.outputs))),
                        frames=tuple(_bytes(r.frames[k], r.frame_len[k]) for k in range(r.n_frames)),
                        nodes=nodes, resolvers=readers,
                        heartbeat=_bytes(r.heartbeat, r.heartbeat_len) if r.heartbeat_len else b"")


# --- a plug-in's front, and the vertical slice --------------------------------------------------------------------

def _plugin(plugins, name, version):
    for k in range(plugins.count):
        plugin = plugins.list[k]
        if ffi.string(plugin.name).decode() == name and plugin.version == version:
            return plugin
    raise N3Error(C.N3_ERR_UNSUPPORTED, f"plug-in {name} {version}")


class _FrontRun:
    """Runs an opened n3_front_t on inputs in order from a fresh state: one int32 array (n, units) per port."""

    def __init__(self, front):
        declared = front.declared
        self._front = front
        self.ports = [declared.ports[k] for k in range(declared.n_ports)]
        self.input_shape = (declared.in_h, declared.in_w, declared.in_c)
        self._scratch = ffi.new("uint8_t[]", max(1, declared.scratch_bytes))
        self._states = [ffi.new("uint8_t[]", max(1, declared.state_bytes)) for _ in range(2)]
        self._units = ffi.new("int32_t[]", max(1, front.units))

    state_bytes = property(lambda self: self._front.declared.state_bytes)
    scratch_bytes = property(lambda self: self._front.declared.scratch_bytes)
    cost = property(lambda self: self._front.declared.cost)

    def start(self):
        """A fresh state (front.md, 6): b"" for a front that keeps none."""
        _check(lib.n3_front_start(self._front, self._states[0], len(self._states[0])), "n3_front_start")
        return _bytes(self._states[0], self.state_bytes)

    def run(self, x):
        return self.step(x, self.start())[0]

    def step(self, x, state):
        """Inputs run in order from `state`: per port, int32 units (n, units); and the state after."""
        frames = np.ascontiguousarray(x, np.uint8).reshape(len(x), -1)
        if len(state) != self.state_bytes:
            raise ValueError(f"a state of {self.state_bytes} bytes, not {len(state)}")
        before, after = self._states
        ffi.memmove(before, state, len(state))
        rows = np.empty((len(frames), self._front.units), np.int32)
        for n, frame in enumerate(frames):
            _check(lib.n3_front_run(self._front, ffi.from_buffer("uint8_t[]", frame), self._scratch,
                                    len(self._scratch), before, after, self._units), "n3_front_run")
            rows[n] = np.frombuffer(ffi.buffer(self._units, 4 * self._front.units), np.int32)
            before, after = after, before
        units = tuple(np.split(rows, np.cumsum([p.units for p in self.ports])[:-1], axis=1))
        return units, _bytes(before, self.state_bytes)


class Front(_FrontRun):
    """A plug-in's front opened from its blob alone (front.md, 5): its declarations as the plug-in gives them, run on
    inputs in order from a fresh state, or stepped from a given one."""

    def __init__(self, name, version, blob, plugins=None):
        plugin = _plugin(plugins or offered(), name, version)
        self._blob = _Bundle(blob)
        front = ffi.new("n3_front_t *")
        _check(plugin.open(front.params, ffi.sizeof(front.params), self._blob.data, self._blob.length,
                           ffi.addressof(front, "declared")), f"{name} {version} open")
        front.plugin = plugin
        front.units = sum(front.declared.ports[k].units for k in range(front.declared.n_ports))
        if front.declared.state_bytes and plugin.start == ffi.NULL:
            raise N3Error(C.N3_ERR_UNSUPPORTED, f"{name} {version}: a state and no start")
        super().__init__(front)


class Slice:
    """The vertical slice's steps on a node bundle and a receiver bundle, as the C runtime takes them."""

    def __init__(self, node_bundle, receiver_bundle, plugins=None):
        self._node, self._receiver_bundle = _Bundle(node_bundle), _Bundle(receiver_bundle)
        front = ffi.new("n3_front_t *")
        _check(lib.n3_front_open(front, plugins or offered(), self._node.data, self._node.length, C.N3_TAG_FRONT),
               "n3_front_open")
        self._run = _FrontRun(front)
        self._ports, self._receiver = ffi.new("n3_ports_t *"), ffi.new("n3_receiver_t *")
        self._calibration = ffi.new("n3_calibration_t *")
        _check(lib.n3_ports_open(self._ports, self._node.data, self._node.length), "n3_ports_open")
        _check(lib.n3_receiver_open(self._receiver, self._receiver_bundle.data, self._receiver_bundle.length),
               "n3_receiver_open")
        _check(lib.n3_calibration_open(self._calibration, self._node.data, self._node.length), "n3_calibration_open")
        self._codes = ffi.new("uint8_t[]", max(1, self._ports.units))
        self._out = ffi.new("uint8_t[]", C.N3_RADIO_FRAME_BYTES)

    def front(self, x):
        return self._run.run(x)

    @staticmethod
    def _header(h):
        return ffi.new("n3_header_t *", {"sender_id": h.sender_id, "node_type": h.node_type, "sequence": h.sequence,
                                         "confidence": h.confidence, "kind": h.kind, "trace_id": h.trace_id})

    def message(self, header, units):
        units = np.ascontiguousarray(units, np.int32)
        written = ffi.new("size_t *")
        _check(lib.n3_ports_encode(self._ports, ffi.from_buffer("int32_t[]", units), len(units), self._codes,
                                   len(self._codes)), "n3_ports_encode")
        _check(lib.n3_message_build(self._ports, self._header(header), self._codes, self._out, len(self._out),
                                    written), "n3_message_build")
        return _bytes(self._out, written[0])

    def decide(self, heard):
        r = self._receiver
        round_, features = ffi.new("n3_round_t *"), ffi.new("int32_t[]", r.n_features)
        logits = ffi.new("int32_t[]", r.n_classes)
        lib.n3_receiver_begin(r, round_, features)
        for message in heard:
            _check(lib.n3_receiver_hear(r, round_, features, message, len(message)), "n3_receiver_hear")
        decision = _check(lib.n3_receiver_decide(r, round_, features, logits), "n3_receiver_decide")
        return (np.frombuffer(ffi.buffer(features, 4 * r.n_features), np.int32).copy(),
                np.frombuffer(ffi.buffer(logits, 4 * r.n_classes), np.int32).copy(), decision)

    def fragments(self, header, version, first_sequence):
        written, parts = ffi.new("size_t *"), []
        for k in range(lib.n3_calibration_fragments(self._calibration)):
            h = self._header(header)
            h.sequence = (first_sequence + k) % 65536
            _check(lib.n3_calibration_build(self._calibration, h, version, k, self._out, len(self._out), written),
                   "n3_calibration_build")
            parts.append(_bytes(self._out, written[0]))
        return parts

    def table(self, parts):
        units = self._calibration.units
        gain, offset = ffi.new("uint16_t[]", units), ffi.new("int16_t[]", units)
        got, version, first = ffi.new("n3_header_t *"), ffi.new("uint16_t *"), ffi.new("uint16_t *")
        count, mean, spread = ffi.new("uint8_t *"), ffi.new("const uint8_t **"), ffi.new("const uint8_t **")
        for data in parts:
            _check(lib.n3_calibration_read(data, len(data), got, version, first, count, mean, spread),
                   "n3_calibration_read")
            if first[0] + count[0] > units:
                raise N3Error(C.N3_ERR_MESSAGE, "a fragment beyond the sender's units")
            lib.n3_calibration_table(mean[0], spread[0], count[0], gain + first[0], offset + first[0])
        return (np.frombuffer(ffi.buffer(gain, 2 * units), np.uint16).copy(),
                np.frombuffer(ffi.buffer(offset, 2 * units), np.int16).copy())


class _Runtime:
    """The C runtime as n3.conformance replays a set on it."""
    node, resolver, device_loop = staticmethod(Node), staticmethod(Resolver), staticmethod(DeviceLoop)
    front, slice = staticmethod(Front), staticmethod(Slice)
    Device, Health, Liveness = Device, Health, Liveness


RUNTIME = _Runtime()
