"""The resolver (spec/arithmetic.md, section 16b): a component of its own that listens to senders, pools the last
message kept from each and decides for the network. Resolvers of one task succeed each other: the lowest live
sender id acts, the others stand by. A device hosts it next to its nodes (n3.device), or alone (a central receiver).
Resolver is the reference the C runtime's n3_resolver_step must match."""
import struct
from dataclasses import dataclass

import numpy as np

from n3.bundle import read_bundle, write_bundle
from n3.message import (KIND_DECISION, KIND_HEARTBEAT, KIND_PORTS, PORT_IDS, RADIO_FRAME_BYTES,
                        SENDER_RESOLVER, Header, parse_message)
from n3.reader import NATURAL, Readout
from n3.receiver import decide, pool
from n3.rhythm import (DECISION_BYTES, Counters, ResolverCard, build_decision, parse_decision, parse_heartbeat,
                       senders_alive)

NO_DECISION, ROLE_ACTIVE = 255, 1
SENT_NOTHING, SENT_DECISION = 0, KIND_DECISION
MAX_KNOWN_RESOLVERS = 4                 # known resolvers of the task: the first four learnt of (section 16b)
_REPORT = struct.Struct("<BBBB16s")
REPORT_BYTES = _REPORT.size


@dataclass(frozen=True)
class ResolverParts:
    """Everything a resolver's bundle holds: whom it listens to and its readout, and its own settings."""
    receiver: object                    # Receiver, with C > 0 classes
    policy: object                      # ResolverPolicy
    learning: object = None             # Learning: the readout learns from corrections (section 16e), the reader


def to_bundle(parts):
    return write_bundle(receiver=parts.receiver, resolver=parts.policy, learning=parts.learning)


def from_bundle(data):
    bundle = read_bundle(data)
    if bundle.receiver is None or bundle.resolver is None:
        raise ValueError("a resolver bundle holds RECEIVER and RESOLVER sections")
    return ResolverParts(bundle.receiver, bundle.resolver, bundle.learning)


@dataclass(frozen=True)
class ResolverReport:
    """What one tick did."""
    decision: int                       # NO_DECISION when no kept message qualified
    role: int                           # ROLE_ACTIVE, or 0 on standby
    used: int                           # senders pooled in the decision
    sent: int                           # SENT_NOTHING or SENT_DECISION
    card: bytes                         # the resolver card after the tick
    out: bytes                          # the decision message, if one was sent

    def pack(self):
        return _REPORT.pack(self.decision, self.role, self.used, self.sent, self.card)


class Resolver:
    def __init__(self, parts):
        if parts.receiver.weights.shape[1] == 0:
            raise ValueError("a resolver decides: its RECEIVER section has classes")
        self.parts = parts
        self.counters = Counters()
        self.muted, self.active, self.decision_sent = set(), False, None
        self.decision, self.used = NO_DECISION, 0
        self._tables = {t.sender_id: t for t in parts.receiver.senders}
        self._kept, self._heard_at, self._known = {}, {}, {}   # sender -> codes; sender -> tick; resolver -> tick
        self.readout = None if parts.learning is None else Readout(parts.receiver.weights, parts.receiver.bias,
                                                                   parts.learning)
        self._input = None                                      # the input of the last decision (section 16e)

    # --- maintenance -------------------------------------------------------------------------------------------

    def hears(self, sender_id):
        return sender_id in self._tables

    @property
    def learns_naturally(self):
        return self.readout is not None and self.readout.learning.kind == NATURAL

    def mute(self, sender_id):
        """Quarantine: leave a sender out of the decision (arithmetic.md, section 13)."""
        self._listened(sender_id)
        self.muted.add(sender_id)

    def unmute(self, sender_id):
        self._listened(sender_id)
        self.muted.discard(sender_id)

    def correct(self, right):
        """A correction (sections 16e and 16f): `right` is the class the last decision should have been. True when it
        changed the readout: only a mistake does."""
        if self.readout is None:
            raise ValueError("this resolver does not learn: its bundle has no LEARNING section")
        if not 0 <= right < self.parts.receiver.weights.shape[1]:
            raise ValueError(f"class {right} is not one of the resolver's")
        return self.decision != NO_DECISION and self.readout.correct(self._input, self.decision, right, self._heard())

    def wrong(self):
        """A press saying the last decision was wrong: for two classes, the other one is right."""
        if self.readout is None:
            raise ValueError("this resolver does not learn: its bundle has no LEARNING section")
        if self.parts.receiver.weights.shape[1] != 2:
            raise ValueError("'wrong' names the right class only for an output of two classes")
        return self.decision != NO_DECISION and self.correct(1 - self.decision)

    def night(self):
        """A natural reader's nightly refit from its kept statistics (section 16f)."""
        if self.readout is None:
            raise ValueError("this resolver does not learn: its bundle has no LEARNING section")
        self.readout.night(self._heard())

    def _heard(self):
        """A bool per feature: False for the features of a group whose every sender is muted (section 16f)."""
        receiver, heard = self.parts.receiver, []
        for group, units in enumerate(receiver.group_sizes):
            on = any(s.group == group and s.sender_id not in self.muted for s in receiver.senders)
            heard += [on] * units
        return np.array(heard, bool)

    def _listened(self, sender_id):
        if sender_id not in self._tables:
            raise ValueError(f"sender {sender_id} is not one this resolver listens to")

    # --- one tick ------------------------------------------------------------------------------------------------

    def _fresh(self, tick):
        return tick is not None and (self.counters.ticks - tick) & 0xFFFFFFFF <= 2 * self.parts.policy.heartbeat_ticks

    def _learn_resolvers(self, data, now):
        """A decision message, or a heartbeat entry of a resolver, with a card of this resolver's task."""
        cards = []
        if len(data) == DECISION_BYTES and data[5] == KIND_DECISION:
            header, card = parse_decision(data)
            cards.append((header.sender_id, card))
        elif len(data) > 5 and data[5] == KIND_HEARTBEAT:
            try:
                entries = parse_heartbeat(data)[1]
            except ValueError:
                entries = ()
            cards += [(e.sender_id, ResolverCard.unpack(e.card)) for e in entries if e.sender_type == SENDER_RESOLVER]
        for sender, card in cards:
            if card.task == self.parts.policy.task and sender != self.parts.policy.sender_id and (
                    sender in self._known or len(self._known) < MAX_KNOWN_RESOLVERS):
                self._known[sender] = now

    def _hear(self, heard):
        """Keeps the first acceptable ports message per sender this tick (section 12's rule) and notes who was heard."""
        now, kept_now = self.counters.ticks, set()
        for data in heard:
            self._learn_resolvers(data, now)
            for sender in senders_alive(data):
                if sender in self._tables:
                    self._heard_at[sender] = now
            try:
                header, ports = parse_message(data, known_ports=PORT_IDS)
            except ValueError:
                continue
            table = self._tables.get(header.sender_id)
            if header.kind != KIND_PORTS or table is None or header.sender_id in kept_now or header.sender_id in self.muted:
                continue
            row = np.concatenate([ports[p] for p in sorted(ports)]) if ports else np.empty(0, np.uint8)
            if len(row) == len(table.gain):
                kept_now.add(header.sender_id)
                self._heard_at[header.sender_id] = now
                if len(data) <= RADIO_FRAME_BYTES:
                    self._kept[header.sender_id] = row[None, :]

    def step(self, heard=()):
        """One tick on the messages (bytes) heard since the last one, local ones included."""
        trace = self.counters.tick()
        self._hear(heard)
        fresh = {s: row for s, row in self._kept.items() if s not in self.muted and self._fresh(self._heard_at.get(s))}
        receiver, me = self.parts.receiver, self.parts.policy.sender_id
        self.decision = self._decide(pool(receiver, fresh)[0]) if fresh else NO_DECISION
        self.used = len(fresh)
        active = not any(s < me and self._fresh(t) for s, t in self._known.items())
        due = active and self.decision != NO_DECISION and (self.decision != self.decision_sent or not self.active)
        self.active, out = active, b""
        if due:
            self.decision_sent = self.decision
            header = Header(me, SENDER_RESOLVER, self.counters.transmitted(True), 0, KIND_DECISION, trace)
            out = build_decision(header, self.card())
        return ResolverReport(self.decision, ROLE_ACTIVE * active, self.used, SENT_DECISION if out else SENT_NOTHING,
                              self.card().pack(), out)

    def _decide(self, features):
        """Section 7's readout, or the reader's (section 16e), which keeps the input it decided on."""
        if self.readout is None:
            return int(decide(self.parts.receiver, features[None])[0][0])
        self._input = self.readout.input(features)
        return self.readout.decide(self._input)

    def card(self):
        p = self.parts.policy
        return ResolverCard(p.task, self.decision, ROLE_ACTIVE * self.active, self.used, self.counters.ticks,
                            self.counters.sent, p.period_tenths)
