"""A node's tick, as a device runs it (spec/arithmetic.md, section 16): core, codes, head, the node's own checks,
listening to peers, and the send policy. NodeRuntime is the reference the C runtime's n3_node_step must match.

A tick runs in three phases, `sense`, `listen` and `finish` (`step` runs all three). What a node sends to its peers
is known after `sense`, so a simulation can deliver it in the same tick without a dry run."""
import struct
from dataclasses import dataclass, fields, replace

import numpy as np

from n3.alarm import Alarm
from n3.bundle import read_bundle, write_bundle
from n3.calibration import Published, fragments, table_of
from n3.core import Core, run_core
from n3.head import Head, head_logits, read_head
from n3.maintain import Canaries, canary_drift
from n3.message import (KIND_HEARTBEAT, KIND_PORTS, PORT_COLUMNAR, PORT_WIDE, RADIO_FRAME_BYTES, _HEADER, Header, build_message,
                        encode_codes, parse_message)
from n3.monitor import Novelty, input_hash, novelty, project, squared_distance
from n3.policy import Policy, squared_change
from n3.receiver import Receiver, SenderTable, pool, standardise
from n3.message import KIND_CALIBRATION
from n3.rhythm import (FLAG_CALIBRATING, FLAG_CANARY, FLAG_CROSS, FLAG_NOVELTY, FLAG_PEER, FLAG_SHADOW, FLAG_STUCK,
                       HEARTBEAT_BYTES, NodeCard, RhythmMachine, build_heartbeat)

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


@dataclass
class _Tick:
    """What `sense` leaves for `listen` and `finish`."""
    z: np.ndarray
    report: Report
    header: Header = None           # of the heartbeat, when one is due


class NodeRuntime:
    def __init__(self, parts):
        if len(parts.alarms) != 3:
            raise ValueError("a node has three alarms: novelty, peer deviation, cross-modal distance")
        self.parts = parts
        self.table = SenderTable(parts.policy.sender_id, PEER_GROUP, *table_of(parts.calibration))
        self.rhythm = RhythmMachine(parts.policy.heartbeat_ticks, parts.policy.period_tenths)
        self.alarms = [Alarm(p) for p in parts.alarms]
        self.z_sent = self.class_sent = self.z_prev = None
        self.input_hash, self.repeats, self._tick = None, 0, None
        self._check_due = True                          # section 14: the first tick checks the canaries
        self._kept, self._heard_at = {}, {}             # peer -> its last ports message's codes; sender -> tick last heard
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

    def install(self, core):
        """A new core arrives (on a device, in a new bundle): the core running until now becomes its shadow, and the
        canaries are checked at the start of the next tick, before the new core is used (section 14)."""
        self.parts = replace(self.parts, core=core, shadow=self.core)
        self.on_shadow, self._check_due = False, True

    def check_canaries(self):
        """Section 14: the drift of the canaries; a failed check rolls back to the shadow core at once."""
        if self.parts.canaries is None:
            raise ValueError("this node keeps no canaries")
        self.canary_drift = canary_drift(self.core, self.parts.head, self.parts.canaries)
        self.canary_alarm = self.canary_drift > self.parts.canaries.threshold
        if self.canary_alarm and self.parts.shadow is not None and not self.on_shadow:
            self.on_shadow = True
        return self.canary_drift

    def recalibrate(self):
        """Calibration in place (section 13): every alarm calibrates again on its next values, ignoring presets."""
        for alarm in self.alarms:
            alarm.rebase(None)

    def mute(self, sender_id):
        """Quarantine: leave a blamed sender out (section 13)."""
        self._listened(sender_id)
        if sender_id not in self.muted:
            self.muted.add(sender_id)
            self._rebase_peer_alarm(sender_id)

    def unmute(self, sender_id):
        """The end of probation: listen to the sender again (section 13)."""
        self._listened(sender_id)
        if sender_id in self.muted:
            self.muted.discard(sender_id)
            self._rebase_peer_alarm(sender_id)

    def _listened(self, sender_id):
        if sender_id not in self._tables:
            raise ValueError(f"sender {sender_id} is not one this node listens to")

    def _rebase_peer_alarm(self, changed):
        """The peer-deviation alarm moves to the level for the peers now muted: level 0 with everyone in, level i with
        only the i-th peer out, calibration again otherwise or when no such level is known."""
        if changed not in self._peer_ids:
            return
        out = [i for i in self._peer_ids if i in self.muted]
        levels = self.parts.alarms[ALARM_PEER].levels
        index = 0 if not out else self._peer_ids.index(out[0]) + 1 if len(out) == 1 else None
        self.alarms[ALARM_PEER].rebase(levels[index] if index is not None and index < len(levels) else None)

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

    def _hear(self, heard):
        """The codes of the messages heard this tick that the listening rule accepts (first per sender, muted ones
        left out); keeps each peer's latest and notes when every sender was last heard (section 12)."""
        rows, now = {}, self.rhythm.ticks
        for data in heard:
            if len(data) == HEARTBEAT_BYTES:
                header = Header(*_HEADER.unpack_from(data))
                if header.kind == KIND_HEARTBEAT and header.sender_id in self._tables:
                    self._heard_at[header.sender_id] = now
                    continue
            try:
                header, ports = parse_message(data, known_ports=(PORT_COLUMNAR, PORT_WIDE))
            except ValueError:
                continue
            table = self._tables.get(header.sender_id)
            if header.kind != KIND_PORTS or table is None or header.sender_id in rows or header.sender_id in self.muted:
                continue
            row = np.concatenate(list(ports.values())) if ports else np.empty(0, np.uint8)
            if len(row) == len(table.gain):
                rows[header.sender_id] = row[None, :]
                self._heard_at[header.sender_id] = now
                if table.group == PEER_GROUP and len(data) <= RADIO_FRAME_BYTES:
                    self._kept[header.sender_id] = row[None, :]
        return rows

    def _fresh_peers(self):
        """The kept messages of peers that are neither muted nor silent for more than 2 x heartbeat_ticks ticks."""
        limit, now = 2 * self.parts.policy.heartbeat_ticks, self.rhythm.ticks
        return {s: row for s, row in self._kept.items()
                if s not in self.muted and (now - self._heard_at[s]) & 0xFFFFFFFF <= limit}

    def card(self):
        policy, a = self.parts.policy, self.alarms
        flags = (a[ALARM_NOVELTY].active * FLAG_NOVELTY | a[ALARM_PEER].active * FLAG_PEER | a[ALARM_CROSS].active * FLAG_CROSS
                 | self.canary_alarm * FLAG_CANARY | self.on_shadow * FLAG_SHADOW | self.calibrating * FLAG_CALIBRATING
                 | self.stuck * FLAG_STUCK)
        return NodeCard(policy.shadow_version if self.on_shadow else policy.core_version, policy.shadow_version,
                        self.rhythm.ticks, self.rhythm.messages_sent, self.canary_drift, flags, policy.period_tenths,
                        a[ALARM_NOVELTY].health, a[ALARM_PEER].health, a[ALARM_CROSS].health)

    @property
    def calibrating(self):
        """An alarm that has a source is still calibrating (protocol.md, flag bit 5)."""
        a = self.alarms
        return (not a[ALARM_NOVELTY].calibrated or (bool(self._peer_ids) and not a[ALARM_PEER].calibrated)
                or (self.parts.projections is not None and not a[ALARM_CROSS].calibrated))

    @property
    def stuck(self):
        """The input has stayed identical for heartbeat_ticks ticks or more (section 12b)."""
        return self.repeats >= self.parts.policy.heartbeat_ticks

    def _check_frame(self, x_u8):
        """The sensor frame the core expects: unsigned bytes, (h, w) or (h, w, c) with the core's input shape."""
        h, w, c = self.parts.core.input_shape
        expected = (h, w) if c == 1 else (h, w, c)
        if not isinstance(x_u8, np.ndarray) or x_u8.dtype != np.uint8 or x_u8.shape not in {expected, (h, w, c)}:
            raise ValueError(f"a frame is a uint8 array of shape {expected}, got "
                             f"{getattr(x_u8, 'dtype', type(x_u8).__name__)} {getattr(x_u8, 'shape', '')}")

    def _check_input(self, x_u8):
        h = input_hash(x_u8)
        self.repeats = min(self.repeats + 1, 65535) if h == self.input_hash else 0
        self.input_hash = h

    def _wants_ports(self, z, cls):
        return self.z_sent is None or squared_change(z, self.z_sent) > self.parts.policy.change_threshold or cls != self.class_sent

    def sense(self, x_u8):
        """Steps 1-4 of the tick and the send decision. Returns the ports message the node sends this tick (b"" if
        none): the only transmission its peers listen to."""
        self._check_frame(x_u8)                                                 # refused before anything changes
        if self._check_due:                                                     # step 0 (section 14)
            if self.parts.canaries is not None:
                self.check_canaries()
            self._check_due = False
        parts, policy = self.parts, self.parts.policy
        trace = self.rhythm.tick()
        self._check_input(x_u8)
        units = run_core(self.core, np.asarray(x_u8)[None])
        codes = np.hstack([encode_codes(port, u) for port, u in zip(parts.ports, units)])
        z = standardise(self.table, codes)[0]
        cls, confidence = (int(v[0]) for v in read_head(parts.head, head_logits(parts.head, units[0]))[:2])
        score = novelty(parts.novelty, z)
        out, sent, fired, header = b"", SENT_NOTHING, 0, None
        if self._wants_ports(z, cls):
            header = Header(policy.sender_id, policy.node_type, self.rhythm.transmitted(True), confidence, KIND_PORTS, trace)
            bounds = np.cumsum([0] + [p.count for p in parts.ports])
            out = build_message(header, [(p.port_id, codes[0, a:b]) for p, a, b in zip(parts.ports, bounds[:-1], bounds[1:])])
            sent, self.z_sent, self.class_sent, header = SENT_PORTS, z, cls, None
            fired = int(self.alarms[ALARM_NOVELTY].update(score)) << ALARM_NOVELTY      # novelty: on transmissions only
        elif self.rhythm.stayed_silent():
            header = Header(policy.sender_id, policy.node_type, self.rhythm.transmitted(False), confidence, KIND_HEARTBEAT, trace)
            sent = SENT_HEARTBEAT
        self._tick = _Tick(z, Report(cls, confidence, sent, 0, fired, score, 0, 0, b"", out), header)
        return out

    def listen(self, heard=()):
        """Step 5: the messages heard this tick update the kept peer messages; peer deviation (on ticks with a ports
        message, over the kept messages) and cross-modal distance (when the partner is heard), each against the closer
        of the node's messages this tick and the tick before (section 12)."""
        tick, parts = self._current(), self.parts
        if parts.peers is None:
            return
        z, before = tick.z, tick.z if self.z_prev is None else self.z_prev
        report = tick.report
        partner = {s: row for s, row in self._hear(heard).items() if self._tables[s].group == PARTNER_GROUP}
        peers = self._fresh_peers() if report.sent == SENT_PORTS else {}       # peer deviation: on own transmissions
        features = pool(parts.peers, {**peers, **partner})[0]
        valid, fired, peer, cross = report.valid, report.fired, 0, 0
        if peers:
            mean = features[:self._peer_units]
            peer, valid = min(squared_distance(z, mean), squared_distance(before, mean)), valid | VALID_PEER
            fired |= int(self.alarms[ALARM_PEER].update(peer)) << ALARM_PEER
        if parts.projections is not None and partner:
            own, partner = parts.projections
            theirs = project(partner, features[self._peer_units:])
            cross = min(squared_distance(project(own, z), theirs), squared_distance(project(own, before), theirs))
            valid |= VALID_CROSS
            fired |= int(self.alarms[ALARM_CROSS].update(cross)) << ALARM_CROSS
        tick.report = replace(report, valid=valid, fired=fired, peer_deviation=peer, cross_distance=cross)
        if fired & (1 << ALARM_PEER | 1 << ALARM_CROSS):
            self._check_due = True                                              # the network noticed: check next tick

    def finish(self):
        """Step 6's heartbeat (its card shows the state after listening) and step 7. Returns the tick's Report."""
        tick = self._current()
        out = build_heartbeat(tick.header, self.card()) if tick.header is not None else tick.report.out
        self.z_prev, self._tick = tick.z, None
        return replace(tick.report, card=self.card().pack(), out=out)

    def _current(self):
        if self._tick is None:
            raise RuntimeError("no tick in progress: call sense first")
        return self._tick

    def step(self, x_u8, heard=()):
        """One tick on the input (h, w) of unsigned bytes, with the messages (bytes) heard since the last one."""
        self.sense(x_u8)
        self.listen(heard)
        return self.finish()
