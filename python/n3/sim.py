"""A small simulated network of n³ devices, for demos and the viewer (tools/viewer/index.html).

Each member is a device (n3.device) with one node, a full NodeRuntime, and maybe a resolver; the receiver pools the
last ports message of every sender it does not suspect (liveness) or quarantine, and reads it out. Assumptions of
the simulation, not of the spec:

- nodes do not share a clock: each ticks at its own phase (a fraction of a tick, 0 by default), and a message
  reaches a listener in the first of the listener's ticks after it was sent, plus an optional random radio delay
  (exponential, mean `jitter` ticks). With every phase 0 and no jitter, what a node sends in a tick reaches its
  listeners in that same tick;
- the receiver listens all the time: it gets every transmission in the tick it is sent;
- a link that is down carries nothing either way; the receiver hears every link;
- maintenance on top of the nodes (a supervisor's view): a blamed camera is quarantined at every listener and at the
  receiver, as long as two cameras stay in, and released after probation (its own peer-deviation level stays at or
  below its threshold for `hold` values); the receiver leaves a cross-modal partner out while most of its listeners
  have the cross-modal alarm active and are quiet about themselves, and takes it back when none has. Canary checks
  and rollbacks are the nodes' own (arithmetic.md, section 14); the network only asks for timed checks. Two blame rules (provisional): "first alarm" (E7b, the
  default), the first camera whose alarm fires (simultaneous ones: the furthest above its usual level); "standout",
  the camera whose peer-deviation level, relative to its usual level, is at least twice every other's, once its own
  alarm is active. E7b's rule needs every node's alarm to take values at its own event rate, which peer deviation on
  the node's own ports messages gives (arithmetic.md, section 12; N3_Beyond, 2.6).
"""
import base64
import json
import math
from dataclasses import dataclass, replace

import numpy as np

from n3.device import Device
from n3.liveness import Liveness
from n3.message import KIND_HEARTBEAT, KIND_PORTS, PORT_COLUMNAR, PORT_WIDE, Header, parse_message
from n3.receiver import decide, pool
from n3.resolver import Resolver
from n3.rhythm import (CARD_PERIOD, FLAG_CALIBRATING, FLAG_CANARY, FLAG_CROSS, FLAG_NOVELTY, FLAG_PEER, FLAG_SHADOW,
                       FLAG_STUCK, NodeCard, parse_heartbeat)
from n3.runtime import ALARM_CROSS, ALARM_NOVELTY, ALARM_PEER, PARTNER_GROUP, PEER_GROUP, VALID_PEER, NodeRuntime

TICK_MS = 100
DEVICE_BASE = 100                   # a member's device id: DEVICE_BASE + its node's sender id, unless given
MIN_PEERS_IN = 2
BLAME_RATIO = 2
_FLAGS = {"novelty": FLAG_NOVELTY, "peer": FLAG_PEER, "cross": FLAG_CROSS, "canary": FLAG_CANARY,
          "shadow": FLAG_SHADOW, "calibrating": FLAG_CALIBRATING, "stuck": FLAG_STUCK}
_ALARMS = ("novelty", "peer", "cross")


@dataclass(frozen=True)
class Member:
    """A device with one node, and maybe a resolver next to it."""
    name: str
    parts: object           # NodeParts
    link: int
    position: tuple         # (x, y) in 0..1, for the viewer
    resolver: object = None  # ResolverParts
    device_id: int = None

    @property
    def id(self):
        return self.parts.policy.sender_id

    @property
    def device(self):
        return self.device_id if self.device_id is not None else DEVICE_BASE + self.id


def same_kind(parts, sender_id):
    """The parts of another node of the same kind, one of `parts`' peers: same core and calibration, its own sender
    id, and it listens to the original node in its own place."""
    original = parts.policy.sender_id
    tables = parts.peers.senders if parts.peers else ()
    if sender_id not in {t.sender_id for t in tables if t.group == PEER_GROUP}:
        raise ValueError(f"sender {sender_id} is not one of node {original}'s peers")
    tables = tuple(replace(t, sender_id=original) if t.sender_id == sender_id else t for t in tables)
    return replace(parts, policy=replace(parts.policy, sender_id=sender_id), peers=replace(parts.peers, senders=tables))


def blame_standout(levels, active, ratio=BLAME_RATIO):
    """The sender to quarantine: the one whose peer-deviation level is highest relative to its usual level, if its
    alarm is active and it is at least `ratio` times every other's; None otherwise. levels: sender -> (run, usual) of
    every calibrated peer-deviation alarm. Running levels, not this tick's scores: nodes that do not share a clock
    rarely all have a score in the same tick."""
    if not levels:
        return None
    above = {s: run / max(usual, 1) for s, (run, usual) in levels.items()}
    top = max(above, key=above.get)
    return top if top in active and all(above[top] >= ratio * v for s, v in above.items() if s != top) else None


def blame_partner(listeners):
    """N3_Beyond 2.5: a partner is left out when most of its listeners have the cross-modal alarm active while their
    own novelty and peer-deviation alarms are quiet (a pair score cannot say which side is wrong; the listeners'
    quiet own alarms say it is not them). listeners: [{"cross", "novelty", "peer": alarm active}]."""
    blaming = sum(1 for a in listeners if a["cross"] and not a["novelty"] and not a["peer"])
    return 2 * blaming > len(listeners) > 0


def blame_first_alarm(fired, levels):
    """E7b's rule: the sender to quarantine among those whose peer-deviation alarm fired this tick; when several fired
    at once, the one whose running level is furthest above its usual level. levels: sender -> (run, usual)."""
    candidates = [s for s in fired if s in levels]
    if not candidates:
        return None
    return max(candidates, key=lambda s: levels[s][0] / max(levels[s][1], 1))


BLAME_RULES = ("first alarm", "standout")


def summarise_runs(runs):
    """runs: one dict per run, measure -> number or None (not measured in that run). Returns measure -> its count,
    mean, spread (sample standard deviation; 0 for one run) and range over the runs that have it."""
    summary = {}
    for key in dict.fromkeys(k for run in runs for k in run):
        present = [run[key] for run in runs if run.get(key) is not None]
        if not present:
            summary[key] = {"n": 0, "mean": None, "sd": None, "min": None, "max": None}
            continue
        values = np.array(present, float)
        summary[key] = {"n": len(present), "mean": float(values.mean()),
                        "sd": float(values.std(ddof=1)) if len(present) > 1 else 0.0, "min": min(present), "max": max(present)}
    return summary


def card_fields(card):
    """The node card's bytes as plain fields, flags by name."""
    c = NodeCard.unpack(card)
    return {"core_version": c.core_version, "shadow_version": c.shadow_version, "uptime": c.uptime,
            "messages_sent": c.messages_sent, "canary_drift": c.canary_drift, "heartbeat_period": c.heartbeat_period,
            "health": [c.novelty, c.peer_deviation, c.cross_modal],
            "flags": {name: bool(c.flags & bit) for name, bit in _FLAGS.items()}}


class Network:
    def __init__(self, members, receiver, tick_ms=TICK_MS, phases=None, jitter=0.0, rng=None, blame_rule="first alarm",
                 liveness=None):
        """phases: sender id -> its tick's phase in [0, 1); jitter: mean radio delay in ticks; blame_rule: one of
        BLAME_RULES; liveness: the receiver's Liveness settings (factor_q8, quiet_periods), default the spec's."""
        if blame_rule not in BLAME_RULES:
            raise ValueError(f"blame_rule is one of {BLAME_RULES}")
        self.blame_rule = blame_rule
        self.members = tuple(members)
        self.receiver = receiver
        self.tick_ms = tick_ms
        self.tick = 0
        self.quarantined, self.partner_out = [], []
        self._calm = {}                                     # quarantined sender -> values in a row at or below threshold
        self._devices = {m.id: Device(m.device, nodes=[NodeRuntime(m.parts)],
                                      resolvers=[Resolver(m.resolver)] if m.resolver is not None else [])
                         for m in self.members}
        self._runtimes = {m.id: self._devices[m.id].nodes[m.id] for m in self.members}
        self._resolvers = {r: (m.id, d.resolvers[r]) for m, d in ((m, self._devices[m.id]) for m in self.members)
                           for r in d.resolvers}
        self._index = {m.id: k for k, m in enumerate(self.members)}
        self._link = {m.id: m.link for m in self.members}
        self._liveness = Liveness([m.link for m in self.members], **(liveness or {}))
        self._last_codes = {}
        self._readable = {t.sender_id for t in receiver.senders}
        self._phase = {m.id: float((phases or {}).get(m.id, 0.0)) for m in self.members}
        self._jitter, self._rng = jitter, rng if rng is not None else np.random.default_rng(0)
        self._pending = {}                                  # tick -> listener -> [(sender, bytes)]

    # --- interventions -------------------------------------------------------------------------------------------

    def device_of(self, sender_id):
        """The device id of the member whose node or resolver has this sender id."""
        host = self._resolvers[sender_id][0] if sender_id in self._resolvers else sender_id
        return self._devices[host].device_id if host in self._devices else None

    def _runtime(self, sender_id):
        if sender_id not in self._runtimes:
            raise ValueError(f"no member has sender id {sender_id}")
        return self._runtimes[sender_id]

    def corrupt(self, sender_id, core):
        """A bad core update reaches the node: the core it ran until now becomes its shadow, and the node checks the new
        one at the start of its next tick (arithmetic.md, section 14)."""
        self._runtime(sender_id).install(core)

    def quarantine(self, sender_id):
        self._runtime(sender_id)
        if sender_id in self.quarantined:
            return
        self.quarantined.append(sender_id)
        self._calm[sender_id] = 0
        for listener in self._listeners_of(sender_id):
            listener.mute(sender_id)

    def release(self, sender_id):
        """The end of probation: every listener and the receiver take the sender back."""
        if sender_id not in self.quarantined:
            return
        self.quarantined.remove(sender_id)
        self._calm.pop(sender_id, None)
        for listener in self._listeners_of(sender_id):
            listener.unmute(sender_id)

    def _listeners_of(self, sender_id):
        """Every node and resolver that listens to the sender."""
        nodes = [r for r in self._runtimes.values() if r.parts.peers and sender_id in {t.sender_id for t in r.parts.peers.senders}]
        return nodes + [r for _, r in self._resolvers.values() if sender_id in {t.sender_id for t in r.parts.receiver.senders}]

    def _check_canaries(self, alive):
        for sender_id in alive:
            runtime = self._runtimes[sender_id]
            if runtime.parts.canaries is not None:
                runtime.check_canaries()                      # a failed check rolls back on its own

    def _repairs(self, before):
        """What the nodes did to themselves this tick: canary alarms raised and rollbacks."""
        actions = []
        for sender_id, (alarm, shadow) in before.items():
            runtime = self._runtimes[sender_id]
            if runtime.canary_alarm and not alarm:
                actions.append(self._action("canary alarm", sender_id, drift=int(runtime.canary_drift)))
            if runtime.on_shadow and not shadow:
                actions.append(self._action("rollback", sender_id))
        return actions

    def _probation(self, reports):
        """Releases a quarantined camera whose own peer-deviation level has stayed at or below its threshold for
        `hold` values in a row."""
        actions = []
        for sender_id in list(self.quarantined):
            report, alarm = reports.get(sender_id), self._runtimes[sender_id].alarms[ALARM_PEER]
            if report is None or not report.valid & VALID_PEER or not alarm.calibrated:
                continue
            self._calm[sender_id] = self._calm[sender_id] + 1 if alarm.run <= alarm.threshold else 0
            if self._calm[sender_id] >= alarm.params.hold:
                self.release(sender_id)
                actions.append(self._action("release", sender_id))
        return actions

    def _partners(self, alive):
        """Leaves out, at the receiver, a partner its listeners disagree with (blame_partner); takes it back when no
        listener's cross-modal alarm is active any more."""
        actions = []
        for partner in sorted({t.sender_id for r in self._runtimes.values() if r.parts.peers
                               for t in r.parts.peers.senders if t.group == PARTNER_GROUP}):
            listeners = [self._runtimes[s].alarms for s in alive if s not in self.quarantined
                         and self._runtimes[s].parts.projections is not None
                         and partner in {t.sender_id for t in self._runtimes[s].parts.peers.senders if t.group == PARTNER_GROUP}]
            states = [{"cross": a[ALARM_CROSS].active, "novelty": a[ALARM_NOVELTY].active, "peer": a[ALARM_PEER].active}
                      for a in listeners]
            if partner not in self.partner_out and blame_partner(states):
                self.partner_out.append(partner)
                actions.append(self._action("partner out", partner))
            elif partner in self.partner_out and not any(state["cross"] for state in states):
                self.partner_out.remove(partner)
                actions.append(self._action("partner back", partner))
        return actions

    def _blamed(self, reports):
        peer = {s: self._runtimes[s].alarms[ALARM_PEER] for s in reports if s not in self.quarantined}
        if self.blame_rule == "first alarm":
            fired = {s for s in peer if reports[s].fired >> ALARM_PEER & 1}
            return blame_first_alarm(fired, {s: (peer[s].run, peer[s].usual) for s in fired})
        levels = {s: (alarm.run, alarm.usual) for s, alarm in peer.items() if alarm.calibrated}
        return blame_standout(levels, {s for s in levels if peer[s].active})

    def _blame(self, reports):
        blamed = self._blamed(reports)
        cameras_in = sum(1 for m in self.members if m.parts.peers and m.id not in self.quarantined
                         and any(t.group == PEER_GROUP for t in m.parts.peers.senders))
        if blamed is None or cameras_in - 1 < MIN_PEERS_IN:
            return []
        self.quarantine(blamed)
        return [self._action("quarantine", blamed, score=int(reports[blamed].peer_deviation))]

    def _action(self, action, sender_id, **more):
        return {"tick": self.tick, "action": action, "sender": sender_id, **more}

    # --- one tick ------------------------------------------------------------------------------------------------

    def _delay(self, sender_id, listener_id):
        """Ticks until a message sent now is in one of the listener's ticks (0 = the listener's tick of this round)."""
        radio = self._rng.exponential(self._jitter) if self._jitter else 0.0
        return max(0, math.ceil(self._phase[sender_id] + radio - self._phase[listener_id]))

    def _send(self, sender_id, data, earliest=0):
        """To every other member, in the first of its ticks after the message was sent (at least `earliest` ticks on:
        what a node sends after listening reaches the others' next tick)."""
        for m in self.members:
            if m.id != sender_id:
                delay = max(earliest, self._delay(sender_id, m.id))
                self._pending.setdefault(self.tick + delay, {}).setdefault(m.id, []).append((sender_id, data))

    def step(self, inputs, down=frozenset(), links_down=frozenset(), check_canaries=False):
        """inputs: sender id -> (h, w) unsigned bytes for every member that is up; down: ids of members whose device
        is off; links_down: link ids that carry nothing. Returns the tick's record (plain Python values)."""
        alive = [m.id for m in self.members if m.id not in down]
        before = {s: (self._runtimes[s].canary_alarm, self._runtimes[s].on_shadow) for s in alive}
        if check_canaries:
            self._check_canaries(alive)
        delivered = {}
        for s in alive:
            for ports in self._devices[s].sense({s: inputs[s]}):
                if self._link[s] not in links_down:
                    self._send(s, ports)
                    delivered.setdefault(s, []).append(ports)
        due = self._pending.pop(self.tick, {})
        nodes, reports, devices = {s: None for s in self._runtimes}, {}, {}
        resolvers = {r: None for r in self._resolvers}
        for s in alive:
            got = [] if self._link[s] in links_down else due.get(s, [])
            tick = self._devices[s].finish([data for _, data in got])
            report = reports[s] = tick.nodes[s]
            nodes[s] = self._node_record(self._runtimes[s], report, [sender for sender, _ in got], tick.heartbeat)
            devices[self._devices[s].device_id] = {"host": s, "heartbeat": bool(tick.heartbeat)}
            for r, rep in tick.resolvers.items():
                resolvers[r] = {"device": self._devices[s].device_id, "host": s, "decision": int(rep.decision),
                                "role": int(rep.role), "used": int(rep.used), "sent": int(rep.sent), "bytes": rep.out.hex()}
            if self._link[s] not in links_down:
                for data in tick.frames[sum(1 for _ in delivered.get(s, ())):]:     # decisions, heartbeat: after listening
                    self._send(s, data, earliest=1)
                    delivered.setdefault(s, []).append(data)
        actions = self._repairs(before) + self._probation(reports) + self._blame(reports) + self._partners(alive)
        receiver = self._receive(delivered)
        record = {"tick": self.tick, "nodes": nodes, "resolvers": resolvers, "devices": devices, "receiver": receiver,
                  "actions": actions, "quarantined": list(self.quarantined), "down": sorted(down),
                  "links_down": sorted(links_down)}
        self.tick += 1
        return record

    @staticmethod
    def _node_record(runtime, report, heard, heartbeat):
        """The node's tick; a tick in which its device's heartbeat carried its card shows as a heartbeat."""
        beat = heartbeat and report.sent != KIND_PORTS
        return {"cls": int(report.cls), "confidence": int(report.confidence),
                "sent": KIND_HEARTBEAT if beat else int(report.sent), "bytes": (heartbeat if beat else report.out).hex(),
                "valid": int(report.valid),
                "fired": [name for k, name in enumerate(_ALARMS) if report.fired >> k & 1],
                "scores": {"novelty": int(report.novelty), "peer": int(report.peer_deviation),
                           "cross": int(report.cross_distance)},
                "card": card_fields(report.card), "muted": sorted(runtime.muted), "heard": heard,
                "shadow": bool(runtime.on_shadow), "canary_drift": int(runtime.canary_drift)}

    def _receive(self, delivered):
        """delivered: member id -> the frames its device sent this tick that reached the air."""
        now, heard = self.tick * self.tick_ms, set()
        for s, frames in delivered.items():
            for data in frames:
                header = Header.unpack(data)
                if header.kind == KIND_PORTS:
                    self._liveness.heard(self._index[s], now)
                    heard.add(s)
                    ports = parse_message(data, known_ports=(PORT_COLUMNAR, PORT_WIDE))[1]
                    self._last_codes[s] = np.concatenate([ports[p] for p in sorted(ports)])
                elif header.kind == KIND_HEARTBEAT:
                    for entry in parse_heartbeat(data)[1]:
                        if entry.sender_id in self._index:
                            self._liveness.heard(self._index[entry.sender_id], now, entry.card[CARD_PERIOD])
                            heard.add(entry.sender_id)
        suspected = [m.id for m in self.members if self._liveness.suspected(self._index[m.id], now)]
        link_alarm = [m.id for m in self.members if self._liveness.link_alarm(self._index[m.id], now)]
        used = sorted(s for s in self._last_codes if s in self._readable and s not in suspected
                      and s not in self.quarantined and s not in self.partner_out)
        decision, logits = None, []
        if used:
            decisions, all_logits = decide(self.receiver, pool(self.receiver, {s: self._last_codes[s][None] for s in used}))
            decision, logits = int(decisions[0]), [int(v) for v in all_logits[0]]
        return {"heard": sorted(heard), "used": used, "suspected": suspected, "link_alarm": link_alarm,
                "partner_out": list(self.partner_out),
                "decision": decision, "logits": logits}


class Trace:
    """What the viewer replays: the network's layout, the events of the scenario, and every tick's record with the
    inputs that changed since the tick before (base64 of the raw bytes)."""

    def __init__(self, network, classes, receiver_position=(0.5, 0.5), tick_ms=None):
        self.meta = {"tick_ms": tick_ms or network.tick_ms, "classes": list(classes),
                     "receiver": {"position": list(receiver_position)}, "events": [],
                     "nodes": [{"id": m.id, "name": m.name, "type": m.parts.policy.node_type, "link": m.link,
                                "position": list(m.position), "device": m.device,
                                "resolver": None if m.resolver is None else m.resolver.policy.sender_id}
                               for m in network.members]}
        self.ticks = []
        self._last_inputs = {}

    def event(self, tick, text):
        self.meta["events"].append({"tick": tick, "text": text})

    def add(self, record, inputs, truth=None):
        changed = {}
        for s, x in inputs.items():
            data = np.ascontiguousarray(x, np.uint8).tobytes()
            if self._last_inputs.get(s) != data:
                changed[s] = base64.b64encode(data).decode("ascii")
                self._last_inputs[s] = data
        self.ticks.append({**record, "inputs": changed, "truth": None if truth is None else int(truth)})

    def to_json(self):
        return json.dumps({"meta": self.meta, "ticks": self.ticks}, separators=(",", ":"))
