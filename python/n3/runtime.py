"""A node's tick, as a device runs it (spec/arithmetic.md, section 16): core, codes, head, the node's own checks,
listening to peers, and the send policy. NodeRuntime is the reference the C runtime's n3_node_step must match."""
import struct
from dataclasses import dataclass, fields

import numpy as np

from n3.alarm import Alarm
from n3.bundle import read_bundle, write_bundle
from n3.calibration import Published, fragments, table_of
from n3.core import Core, run_core
from n3.head import Head, head_logits, read_head
from n3.maintain import Canaries, canary_drift
from n3.message import KIND_HEARTBEAT, KIND_PORTS, PORT_COLUMNAR, PORT_WIDE, Header, build_message, encode_codes, parse_message
from n3.monitor import Novelty, novelty, project, squared_distance
from n3.policy import Policy, squared_change
from n3.receiver import Receiver, SenderTable, pool, standardise
from n3.message import KIND_CALIBRATION
from n3.rhythm import (FLAG_CALIBRATING, FLAG_CANARY, FLAG_CROSS, FLAG_NOVELTY, FLAG_PEER, FLAG_SHADOW, NodeCard,
                               RhythmMachine, build_heartbeat)

SENT_NOTHING, SENT_PORTS, SENT_HEARTBEAT = 0, KIND_PORTS, KIND_HEARTBEAT
VALID_PEER, VALID_CROSS = 1, 2
PEER_GROUP, PARTNER_GROUP = 0, 1
ALARM_NOVELTY, ALARM_PEER, ALARM_CROSS = 0, 1, 2
_REPORT = struct.Struct("<BBBBB3xIII16s")
REPORT_BYTES = _REPORT.size


@dataclass(frozen=True)
class NodeParts:
    """Everything a node's bundle holds."""
    core: Core
    ports: tuple
    calibration: Published          # what the node publishes; its own table derives from it
    head: Head
    policy: Policy
    novelty: Novelty
    alarms: tuple                   # AlarmParams: novelty, peer deviation, cross-modal distance
    peers: Receiver = None          # whom it listens to: group 0 peers of its kind, group 1 its partner
    projections: tuple = None       # (own side, partner side)
    canaries: Canaries = None
    shadow: Core = None


def to_bundle(parts):
    return write_bundle(**{f.name: getattr(parts, f.name) for f in fields(parts)})


def from_bundle(data):
    bundle = read_bundle(data)
    return NodeParts(**{f.name: getattr(bundle, f.name) for f in fields(NodeParts)})


@dataclass(frozen=True)
class Report:
    """What one tick did."""
    cls: int
    confidence: int
    sent: int                       # SENT_NOTHING, SENT_PORTS or SENT_HEARTBEAT
    valid: int                      # VALID_PEER | VALID_CROSS: which listening scores have a value this tick
    fired: int                      # bit per alarm that fired this tick
    novelty: int
    peer_deviation: int
    cross_distance: int
    card: bytes                     # the node card after the tick
    out: bytes                      # the transmission, if any

    def pack(self):
        return _REPORT.pack(self.cls, self.confidence, self.sent, self.valid, self.fired, self.novelty,
                            self.peer_deviation, self.cross_distance, self.card)


class NodeRuntime:
    def __init__(self, parts):
        if len(parts.alarms) != 3:
            raise ValueError("a node has three alarms: novelty, peer deviation, cross-modal distance")
        self.parts = parts
        self.table = SenderTable(parts.policy.sender_id, PEER_GROUP, *table_of(parts.calibration))
        self.rhythm = RhythmMachine(parts.policy.heartbeat_ticks, parts.policy.period_tenths)
        self.alarms = [Alarm(p) for p in parts.alarms]
        self.z_sent = self.class_sent = None
        self.muted, self.on_shadow, self.canary_drift, self.canary_alarm = set(), False, 0, False
        self._tables = {s.sender_id: s for s in parts.peers.senders} if parts.peers else {}
        self._peer_ids = [s.sender_id for s in self._tables.values() if s.group == PEER_GROUP]
        sizes = parts.peers.group_sizes if parts.peers else []
        self._peer_units = sizes[PEER_GROUP] if sizes else 0
        if self._peer_ids and self._peer_units != len(self.table.gain):
            raise ValueError("peers of a node's own kind have its number of units")

    # --- maintenance ---------------------------------------------------------------------------------------

    @property
    def core(self):
        return self.parts.shadow if self.on_shadow else self.parts.core

    def rollback(self):
        if self.parts.shadow is None:
            raise ValueError("no shadow core to roll back to")
        self.on_shadow = True

    def check_canaries(self):
        if self.parts.canaries is None:
            raise ValueError("this node keeps no canaries")
        self.canary_drift = canary_drift(self.core, self.parts.head, self.parts.canaries)
        self.canary_alarm = self.canary_drift > self.parts.canaries.threshold
        return self.canary_drift

    def mute(self, sender_id):
        """Quarantine: leave a blamed sender out. The peer-deviation alarm moves to the level it has without
        that peer (or calibrates again if none is known) and starts its window afresh."""
        if sender_id not in self._tables:
            raise ValueError(f"sender {sender_id} is not one this node listens to")
        if sender_id in self.muted:
            return
        self.muted.add(sender_id)
        if sender_id in self._peer_ids:
            out = [i for i in self._peer_ids if i in self.muted]
            levels = self.parts.alarms[ALARM_PEER].levels
            index = self._peer_ids.index(sender_id) + 1
            self.alarms[ALARM_PEER].rebase(levels[index] if len(out) == 1 and index < len(levels) else None)

    def publish_calibration(self):
        """The calibration update (protocol.md, section 6): one transmission per fragment."""
        policy = self.parts.policy
        version = policy.shadow_version if self.on_shadow else policy.core_version
        header = Header(policy.sender_id, policy.node_type, 0, 0, KIND_CALIBRATION, self.rhythm.ticks & 0xFFFF)
        count = len(fragments(header, version, self.parts.calibration))
        first = self.rhythm.sequence
        for _ in range(count):
            self.rhythm.transmitted(False)
        return fragments(header, version, self.parts.calibration, first_sequence=first)

    # --- one tick --------------------------------------------------------------------------------------------

    def _listen(self, heard):
        """(features of the listening groups, senders counted per group) from the messages heard this tick."""
        codes, counts = {}, {}
        for data in heard:
            try:
                header, ports = parse_message(data, known_ports=(PORT_COLUMNAR, PORT_WIDE))
            except ValueError:
                continue
            table = self._tables.get(header.sender_id)
            if header.kind != KIND_PORTS or table is None or header.sender_id in codes or header.sender_id in self.muted:
                continue
            row = np.concatenate(list(ports.values())) if ports else np.empty(0, np.uint8)
            if len(row) == len(table.gain):
                codes[header.sender_id] = row[None, :]
                counts[table.group] = counts.get(table.group, 0) + 1
        return pool(self.parts.peers, codes)[0], counts

    def card(self):
        policy, a = self.parts.policy, self.alarms
        flags = (a[ALARM_NOVELTY].active * FLAG_NOVELTY | a[ALARM_PEER].active * FLAG_PEER | a[ALARM_CROSS].active * FLAG_CROSS
                 | self.canary_alarm * FLAG_CANARY | self.on_shadow * FLAG_SHADOW | (not a[ALARM_NOVELTY].calibrated) * FLAG_CALIBRATING)
        return NodeCard(policy.shadow_version if self.on_shadow else policy.core_version, policy.shadow_version,
                        self.rhythm.ticks, self.rhythm.messages_sent, self.canary_drift, flags, policy.period_tenths,
                        a[ALARM_NOVELTY].health, a[ALARM_PEER].health, a[ALARM_CROSS].health)

    def step(self, x_u8, heard=()):
        """One tick on the input (h, w) of unsigned bytes, with the messages (bytes) heard since the last one."""
        parts, policy = self.parts, self.parts.policy
        trace = self.rhythm.tick()
        units = run_core(self.core, np.asarray(x_u8)[None])
        codes = np.hstack([encode_codes(port, u) for port, u in zip(parts.ports, units)])
        z = standardise(self.table, codes)[0]
        cls, confidence = (int(v[0]) for v in read_head(parts.head, head_logits(parts.head, units[0]))[:2])
        score = novelty(parts.novelty, z)
        fired, valid, peer, cross = int(self.alarms[ALARM_NOVELTY].update(score)) << ALARM_NOVELTY, 0, 0, 0
        if parts.peers is not None:
            features, counts = self._listen(heard)
            if counts.get(PEER_GROUP):
                peer, valid = squared_distance(z, features[:self._peer_units]), valid | VALID_PEER
                fired |= int(self.alarms[ALARM_PEER].update(peer)) << ALARM_PEER
            if parts.projections is not None and counts.get(PARTNER_GROUP):
                own, partner = parts.projections
                cross = squared_distance(project(own, z), project(partner, features[self._peer_units:]))
                valid |= VALID_CROSS
                fired |= int(self.alarms[ALARM_CROSS].update(cross)) << ALARM_CROSS
        out, sent = b"", SENT_NOTHING
        if self.z_sent is None or squared_change(z, self.z_sent) > policy.change_threshold or cls != self.class_sent:
            header = Header(policy.sender_id, policy.node_type, self.rhythm.transmitted(True), confidence, KIND_PORTS, trace)
            bounds = np.cumsum([0] + [p.count for p in parts.ports])
            out = build_message(header, [(p.port_id, codes[0, a:b]) for p, a, b in zip(parts.ports, bounds[:-1], bounds[1:])])
            sent, self.z_sent, self.class_sent = SENT_PORTS, z, cls
        elif self.rhythm.stayed_silent():
            header = Header(policy.sender_id, policy.node_type, self.rhythm.transmitted(False), confidence, KIND_HEARTBEAT, trace)
            out, sent = build_heartbeat(header, self.card()), SENT_HEARTBEAT
        return Report(cls, confidence, sent, valid, fired, score, peer, cross, self.card().pack(), out)
