"""A node's tick, as a device runs it (spec/arithmetic.md, section 16): front, codes, head, the node's own checks,
listening to peers, and the send policy. NodeRuntime is the reference the C runtime's n3_node_step must match.

A node decides only for itself and sends no heartbeat: deciding for the network is a resolver's job (n3.resolver),
keeping time the device's (n3.device, n3.rhythm).

A tick runs in three phases, `sense`, `listen` and `finish` (`step` runs all three). What a node sends to its peers
is known after `sense`, so a simulation can deliver it in the same tick without a dry run."""
import struct
from dataclasses import dataclass, fields, replace

import numpy as np

from n3.alarm import Alarm
from n3.bundle import read_bundle, write_bundle
from n3.calibration import Published, fragments, table_of
from n3.front import Front, FrontError, port_units, start_front, step_front
from n3.head import Head, head_logits, read_head
from n3.maintain import Canaries, canary_distance, drift_from_distance
from n3.message import (KIND_CALIBRATION, KIND_PORTS, PORT_IDS, RADIO_FRAME_BYTES, Header, build_message,
                        encode_codes, parse_message)
from n3.monitor import Novelty, input_hash, novelty, project, squared_distance
from n3.policy import Policy, squared_change
from n3.receiver import Receiver, SenderTable, pool, standardise
from n3.rhythm import (FLAG_CALIBRATING, FLAG_CANARY, FLAG_CROSS, FLAG_FRONT, FLAG_NOVELTY, FLAG_PEER, FLAG_SHADOW,
                       FLAG_STUCK, Counters, NodeCard, senders_alive)

SENT_NOTHING, SENT_PORTS = 0, KIND_PORTS
NO_CLASS = 255                      # the class of a node without a head: its readers decide (arithmetic.md, 10)
VALID_PEER, VALID_CROSS = 1, 2
PEER_GROUP, PARTNER_GROUP = 0, 1
ALARM_NOVELTY, ALARM_PEER, ALARM_CROSS = 0, 1, 2
_REPORT = struct.Struct("<BBBBB3xIII16s")
REPORT_BYTES = _REPORT.size


@dataclass(frozen=True)
class NodeParts:
    """Everything a node's bundle holds."""
    front: Front
    ports: tuple
    calibration: Published          # what the node publishes; its own table derives from it
    head: Head                      # None: a node whose readers decide (bundle.md, 5)
    policy: Policy
    novelty: Novelty
    alarms: tuple                   # AlarmParams: novelty, peer deviation, cross-modal distance
    peers: Receiver = None          # whom it listens to: group 0 peers of its kind, group 1 its partner
    projections: tuple = None       # (own side, partner side)
    canaries: Canaries = None
    shadow: Front = None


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
    sent: int                       # SENT_NOTHING or SENT_PORTS
    valid: int                      # VALID_PEER | VALID_CROSS: which listening scores have a value this tick
    fired: int                      # bit per alarm that fired this tick
    novelty: int
    peer_deviation: int
    cross_distance: int
    card: bytes                     # the node card after the tick
    out: bytes                      # the ports message, if one was sent

    def pack(self):
        return _REPORT.pack(self.cls, self.confidence, self.sent, self.valid, self.fired, self.novelty,
                            self.peer_deviation, self.cross_distance, self.card)


@dataclass
class _Tick:
    """What `sense` leaves for `listen` and `finish`."""
    z: np.ndarray
    report: Report


class NodeRuntime:
    def __init__(self, parts):
        if len(parts.alarms) != 3:
            raise ValueError("a node has three alarms: novelty, peer deviation, cross-modal distance")
        if parts.head is None and parts.canaries is not None:
            raise ValueError("canaries are read through a head, and this node has none (bundle.md, 5)")
        self.parts = parts
        self.table = SenderTable(parts.policy.sender_id, PEER_GROUP, *table_of(parts.calibration))
        if parts.peers is not None and parts.peers.weights.shape[1] > 0:
            raise ValueError("a node's listening rule has no readout: deciding for the network is a resolver's job")
        self.counters = Counters()
        self.alarms = [Alarm(p) for p in parts.alarms]
        self.z_sent = self.class_sent = self.z_prev = None
        self.input_hash, self.repeats, self._tick = None, 0, None
        self._check_due = True                          # section 14: the first tick checks the canaries
        self.canary_budget = 0                          # canaries per tick, the device's choice; 0 = all at once
        self._check = None                              # a spread check under way: (next canary, D so far, shadow?)
        self._kept, self._heard_at = {}, {}             # sender -> its last ports message's codes; sender -> tick last heard
        self.muted, self.on_shadow, self.canary_drift, self.canary_alarm = set(), False, 0, False
        self.front_fault = False                        # the front in use failed a step (protocol.md, flag bit 7)
        self.front_state = start_front(parts.front)     # the active front's own state (front.md, 6)
        self._tables = {s.sender_id: s for s in parts.peers.senders} if parts.peers else {}
        self._peer_ids = [s.sender_id for s in self._tables.values() if s.group == PEER_GROUP]
        sizes = parts.peers.group_sizes if parts.peers else []
        self._peer_units = sizes[PEER_GROUP] if sizes else 0
        if self._peer_ids and self._peer_units != len(self.table.gain):
            raise ValueError("peers of a node's own kind have its number of units")

    # --- maintenance ---------------------------------------------------------------------------------------

    @property
    def front(self):
        return self.parts.shadow if self.on_shadow else self.parts.front

    def rollback(self):
        if self.parts.shadow is None:
            raise ValueError("no shadow front to roll back to")
        self._use_shadow()

    def _use_shadow(self):
        if not self.on_shadow:
            fresh = start_front(self.parts.shadow)                      # the shadow did not run beside the front
            self.on_shadow, self.front_fault, self.front_state = True, False, fresh   # the flag described the front left

    def _run(self, run, *args):
        """A run of the front in use (front.md, 4): one that breaks the contract flags it until the node changes front;
        nothing else changes."""
        try:
            return run(*args)
        except FrontError:
            self.front_fault = True
            raise

    def install(self, front):
        """A new front arrives (on a device, in a new bundle): the front running until now becomes its shadow, and
        the canaries are checked at the start of the next tick, before the new front is used (section 14)."""
        fresh = start_front(front)
        self.parts = replace(self.parts, front=front, shadow=self.front)
        self.on_shadow, self._check_due, self._check, self.front_fault = False, True, None, False
        self.front_state = fresh

    def check_canaries(self):
        """Section 14: the whole check at once (whatever the budget): the drift of the canaries; a failed check rolls
        back to the shadow front at once. It answers a due check too."""
        if self.parts.canaries is None:
            raise ValueError("this node keeps no canaries")
        n = len(self.parts.canaries.recorded)
        drift = self.decide_canaries(self._run(canary_distance, self.front, self.parts.head, self.parts.canaries, 0, n),
                                     self.on_shadow)
        self._check_due, self._check = False, None
        return drift

    def decide_canaries(self, distance, shadow):
        """Section 14, the decision: D over every canary, measured through the shadow front or not. Returns the drift,
        or None when that is no longer the active front (the result is ignored and nothing changes)."""
        canaries = self.parts.canaries
        if canaries is None:
            raise ValueError("this node keeps no canaries")
        if shadow != self.on_shadow:
            return None
        self.canary_drift = drift_from_distance(distance, len(canaries.recorded))
        self.canary_alarm = self.canary_drift > canaries.threshold
        if self.canary_alarm and self.parts.shadow is not None:
            self._use_shadow()
        return self.canary_drift

    def _step_canaries(self):
        """Step 0 of a tick with a check due: the whole check, or the budget's share of it. True once it decided."""
        canaries = self.parts.canaries
        if canaries is None:
            return True
        if not self.canary_budget:
            self.check_canaries()
            return True
        if self._check is None or self._check[2] != self.on_shadow:          # new, or the front changed: start over
            self._check = (0, 0, self.on_shadow)
        first, distance, shadow = self._check
        count = min(self.canary_budget, len(canaries.recorded) - first)
        distance += self._run(canary_distance, self.front, self.parts.head, canaries, first, count)
        if first + count < len(canaries.recorded):
            self._check = (first + count, distance, shadow)
            return False
        self._check = None
        self.decide_canaries(distance, shadow)
        return True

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
        version = policy.shadow_version if self.on_shadow else policy.front_version
        header = Header(policy.sender_id, policy.node_type, 0, 0, KIND_CALIBRATION, self.counters.ticks & 0xFFFF)
        count = len(fragments(header, version, self.parts.calibration))
        first = self.counters.sequence
        for _ in range(count):
            self.counters.transmitted(False)
        return fragments(header, version, self.parts.calibration, first_sequence=first)

    # --- one tick --------------------------------------------------------------------------------------------

    def _hear(self, heard):
        """The codes of the messages heard this tick that the listening rule accepts (first per sender, muted ones
        left out); keeps each peer's latest and notes when every sender was last heard: a device heartbeat for every
        sender it lists, a decision for its resolver (section 12)."""
        rows, now = {}, self.counters.ticks
        for data in heard:
            for sender in senders_alive(data):
                if sender in self._tables:
                    self._heard_at[sender] = now
            try:
                header, ports = parse_message(data, known_ports=PORT_IDS)
            except ValueError:
                continue
            table = self._tables.get(header.sender_id)
            if header.kind != KIND_PORTS or table is None or header.sender_id in rows or header.sender_id in self.muted:
                continue
            row = np.concatenate(list(ports.values())) if ports else np.empty(0, np.uint8)
            if len(row) == len(table.gain):
                rows[header.sender_id] = row[None, :]
                self._heard_at[header.sender_id] = now
                if len(data) <= RADIO_FRAME_BYTES:
                    self._kept[header.sender_id] = row[None, :]
        return rows

    def _fresh(self, sender_id):
        """Heard (any message) within 2 x heartbeat_ticks ticks (section 12)."""
        heard = self._heard_at.get(sender_id)
        return heard is not None and (self.counters.ticks - heard) & 0xFFFFFFFF <= 2 * self.parts.policy.heartbeat_ticks

    def _fresh_kept(self, group=None):
        """The kept messages of senders that are neither muted nor expired, of one group or all."""
        return {s: row for s, row in self._kept.items() if s not in self.muted and self._fresh(s)
                and (group is None or self._tables[s].group == group)}

    def card(self):
        policy, a = self.parts.policy, self.alarms
        flags = (a[ALARM_NOVELTY].active * FLAG_NOVELTY | a[ALARM_PEER].active * FLAG_PEER | a[ALARM_CROSS].active * FLAG_CROSS
                 | self.canary_alarm * FLAG_CANARY | self.on_shadow * FLAG_SHADOW | self.calibrating * FLAG_CALIBRATING
                 | self.stuck * FLAG_STUCK | self.front_fault * FLAG_FRONT)
        return NodeCard(policy.shadow_version if self.on_shadow else policy.front_version, policy.shadow_version,
                        self.counters.ticks, self.counters.sent, self.canary_drift, flags, policy.period_tenths,
                        a[ALARM_NOVELTY].health, a[ALARM_PEER].health, a[ALARM_CROSS].health)

    @property
    def calibrating(self):
        """An alarm that has a source is still calibrating (protocol.md, flag bit 5)."""
        a = self.alarms
        return (not a[ALARM_NOVELTY].calibrated or (bool(self._peer_ids) and not a[ALARM_PEER].calibrated)
                or (self.parts.projections is not None and not a[ALARM_CROSS].calibrated))

    @property
    def stuck(self):
        """The input has stayed identical, and not resting, for the policy's stuck ticks or more (section 12b)."""
        return self.repeats >= self.parts.policy.stuck_after

    def check_frame(self, x_u8):
        """The sensor frame the front expects: unsigned bytes, (h, w) or (h, w, c) with the front's input shape."""
        h, w, c = self.parts.front.declared.input_shape
        expected = (h, w) if c == 1 else (h, w, c)
        if not isinstance(x_u8, np.ndarray) or x_u8.dtype != np.uint8 or x_u8.shape not in {expected, (h, w, c)}:
            raise ValueError(f"a frame is a uint8 array of shape {expected}, got "
                             f"{getattr(x_u8, 'dtype', type(x_u8).__name__)} {getattr(x_u8, 'shape', '')}")

    def _check_input(self, x_u8):
        h, p = input_hash(x_u8), self.parts.policy
        resting = p.rests and bool(((x_u8 >= p.rest_low) & (x_u8 <= p.rest_high)).all())
        self.repeats = min(self.repeats + 1, 65535) if h == self.input_hash and not resting else 0
        self.input_hash = h

    def _wants_ports(self, z, cls):
        return self.z_sent is None or squared_change(z, self.z_sent) > self.parts.policy.change_threshold or cls != self.class_sent

    def _decide(self, units):
        """The node's own class and confidence (section 10); none without a head."""
        head = self.parts.head
        if head is None:
            return NO_CLASS, 0
        return (int(v[0]) for v in read_head(head, head_logits(head, port_units(self.front, units, head.port)))[:2])

    def sense(self, x_u8):
        """Steps 1-4 of the tick and the send decision. Returns the ports message the node sends this tick (b"" if
        none): the only transmission its peers listen to."""
        self.check_frame(x_u8)                                                 # refused before anything changes
        if self._check_due and self._step_canaries():                           # step 0 (section 14)
            self._check_due = False
        parts, policy = self.parts, self.parts.policy
        units, self.front_state = self._run(step_front, self.front, np.asarray(x_u8)[None], self.front_state)
        trace = self.counters.tick()
        self._check_input(x_u8)
        codes = np.hstack([encode_codes(port, u) for port, u in zip(parts.ports, units)])
        z = standardise(self.table, codes)[0]
        cls, confidence = self._decide(units)
        score = novelty(parts.novelty, z)
        out, sent, fired = b"", SENT_NOTHING, 0
        if self._wants_ports(z, cls):
            header = Header(policy.sender_id, policy.node_type, self.counters.transmitted(True), confidence, KIND_PORTS, trace)
            bounds = np.cumsum([0] + [p.count for p in parts.ports])
            out = build_message(header, [(p.port_id, codes[0, a:b]) for p, a, b in zip(parts.ports, bounds[:-1], bounds[1:])])
            sent, self.z_sent, self.class_sent = SENT_PORTS, z, cls
            fired = int(self.alarms[ALARM_NOVELTY].update(score)) << ALARM_NOVELTY      # novelty: on transmissions only
        self._tick = _Tick(z, Report(cls, confidence, sent, 0, fired, score, 0, 0, b"", out))
        return out

    @property
    def code(self):
        """This tick's z codes (section 7), between `sense` and `finish`."""
        return self._tick.z

    @property
    def units(self):
        return len(self.table.gain)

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
        peers = self._fresh_kept(PEER_GROUP) if report.sent == SENT_PORTS else {}   # peer deviation: own transmissions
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
        """Step 7, after listening; returns the tick's Report, with the card as it is after the tick."""
        tick = self._current()
        self.z_prev, self._tick = tick.z, None
        return replace(tick.report, card=self.card().pack())

    def _current(self):
        if self._tick is None:
            raise RuntimeError("no tick in progress: call sense first")
        return self._tick

    def step(self, x_u8, heard=()):
        """One tick on the input (h, w) of unsigned bytes, with the messages (bytes) heard since the last one."""
        self.sense(x_u8)
        self.listen(heard)
        return self.finish()

