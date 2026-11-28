"""The Rhythm Machine: a device's sense of time (spec/arithmetic.md, section 16c), and what it carries.

A device hosts nodes and resolvers on one tick. Its Rhythm Machine has three sides: the pacemaker (the device's
tick and its one heartbeat for everything it hosts, here), listening to other senders' rhythms (n3.liveness), and
entrainment to them (not specified yet). Each hosted sender keeps its own Counters: its tick count (uptime, trace
ids), its sequence number and what it sent.

Also here: the node card and the resolver card, the heartbeat that carries them (protocol.md, section 5) and the
resolver's decision message (section 6).
"""
import struct
from dataclasses import astuple, dataclass

from n3.message import HEADER_BYTES, KIND_DECISION, KIND_HEARTBEAT, SENDER_DEVICE, Header

FLAG_NOVELTY, FLAG_PEER, FLAG_CROSS, FLAG_CANARY, FLAG_SHADOW, FLAG_CALIBRATING, FLAG_STUCK = 1, 2, 4, 8, 16, 32, 64
FLAG_FRONT = 128                 # the front in use failed a step (front.md, section 4)
_CARD, _RESOLVER_CARD, _ENTRY = struct.Struct("<HHIHBBBBBB"), struct.Struct("<BBBBIH2xB3x"), struct.Struct("<BB")
CARD_BYTES = _CARD.size
CARD_PERIOD = 12                                    # byte of the heartbeat period, in both cards
ENTRY_BYTES = _ENTRY.size + CARD_BYTES
MAX_ENTRIES = 13                                    # what one 250-byte radio frame carries
DECISION_BYTES = HEADER_BYTES + CARD_BYTES
assert _RESOLVER_CARD.size == CARD_BYTES


def heartbeat_bytes(entries):
    return HEADER_BYTES + 1 + ENTRY_BYTES * entries


@dataclass(frozen=True)
class NodeCard:
    front_version: int
    shadow_version: int
    uptime: int
    messages_sent: int
    canary_drift: int
    flags: int
    heartbeat_period: int       # tenths of a second; 0 = unknown
    novelty: int                # health bytes: 32 = the usual level
    peer_deviation: int
    cross_modal: int

    def pack(self):
        return _CARD.pack(*astuple(self))

    @classmethod
    def unpack(cls, data):
        if len(data) != CARD_BYTES:
            raise ValueError(f"a node card is {CARD_BYTES} bytes")
        return cls(*_CARD.unpack(data))


@dataclass(frozen=True)
class ResolverCard:
    task: int
    decision: int               # 255 = none
    role: int                   # bit 0: active
    used: int                   # senders pooled in the decision
    uptime: int
    decisions_sent: int
    heartbeat_period: int

    def pack(self):
        return _RESOLVER_CARD.pack(*astuple(self))

    @classmethod
    def unpack(cls, data):
        if len(data) != CARD_BYTES:
            raise ValueError(f"a resolver card is {CARD_BYTES} bytes")
        return cls(*_RESOLVER_CARD.unpack(data))


@dataclass(frozen=True)
class Entry:
    """One hosted sender in a heartbeat: its id, its sender type and its card's bytes."""
    sender_id: int
    sender_type: int
    card: bytes


def build_heartbeat(header, entries):
    return header.pack() + bytes((len(entries),)) + b"".join(_ENTRY.pack(e.sender_id, e.sender_type) + e.card for e in entries)


def parse_heartbeat(data):
    """(header, entries) of a heartbeat; ValueError if it is malformed (protocol.md, section 5)."""
    header = Header.unpack(data)
    if header.kind != KIND_HEARTBEAT:
        raise ValueError("not a heartbeat")
    count = data[HEADER_BYTES] if len(data) > HEADER_BYTES else 0
    if not 1 <= count <= MAX_ENTRIES or len(data) != heartbeat_bytes(count):
        raise ValueError(f"a heartbeat is {HEADER_BYTES + 1} + {ENTRY_BYTES} n bytes, n = 1 to {MAX_ENTRIES}")
    at = HEADER_BYTES + 1
    entries = tuple(Entry(*_ENTRY.unpack_from(data, at + k * ENTRY_BYTES),
                          bytes(data[at + k * ENTRY_BYTES + _ENTRY.size:at + (k + 1) * ENTRY_BYTES])) for k in range(count))
    if len({e.sender_id for e in entries}) != count:
        raise ValueError("a heartbeat lists a sender twice")
    return header, entries


def build_decision(header, card):
    return header.pack() + card.pack()


def parse_decision(data):
    """(header, ResolverCard) of a decision message (protocol.md, section 6)."""
    if len(data) != DECISION_BYTES:
        raise ValueError(f"a decision message is {DECISION_BYTES} bytes")
    header = Header.unpack(data)
    if header.kind != KIND_DECISION:
        raise ValueError("not a decision message")
    return header, ResolverCard.unpack(data[HEADER_BYTES:])


def senders_alive(data):
    """The senders a message other than a ports message proves alive: every sender a heartbeat lists, the resolver of
    a decision message; nothing for anything else, malformed messages included."""
    if len(data) == DECISION_BYTES and data[5] == KIND_DECISION:
        return (data[0],)
    if len(data) > 5 and data[5] == KIND_HEARTBEAT:
        try:
            return tuple(e.sender_id for e in parse_heartbeat(data)[1])
        except ValueError:
            return ()
    return ()


@dataclass
class Counters:
    """A sender's own counts: ticks (uptime, trace ids), its sequence number, and the messages it counts as sent."""
    ticks: int = 0
    sequence: int = 0
    sent: int = 0

    def tick(self):
        """Starts a tick; returns its trace id."""
        trace = self.ticks & 0xFFFF
        self.ticks = (self.ticks + 1) & 0xFFFFFFFF
        return trace

    def transmitted(self, counted):
        """Records a transmission; returns its sequence number. `counted`: it counts in the card's messages sent."""
        sequence = self.sequence
        self.sequence = (sequence + 1) & 0xFFFF
        if counted:
            self.sent = (self.sent + 1) & 0xFFFF
        return sequence


class RhythmMachine:
    """A device's pacemaker: its tick, a silent count per hosted sender, and one heartbeat for all of them."""

    def __init__(self, device_id, heartbeat_ticks, period_tenths, hosted):
        """hosted: sender id -> sender type, for every node and resolver on the device."""
        if not 1 <= len(hosted) <= MAX_ENTRIES:
            raise ValueError(f"a device hosts 1 to {MAX_ENTRIES} senders")
        if heartbeat_ticks < 1:
            raise ValueError("heartbeat ticks is at least 1")
        self.device_id, self.heartbeat_ticks, self.period_tenths = device_id, heartbeat_ticks, period_tenths
        self.hosted = dict(sorted(hosted.items()))
        self.ticks = self.sequence = self._trace = self.missed_ticks = 0
        self._silent = {s: 0 for s in self.hosted}
        self._spoke = set()

    def tick(self):
        """Starts a tick; returns its trace id."""
        self._trace = self.ticks & 0xFFFF
        self.ticks = (self.ticks + 1) & 0xFFFFFFFF
        return self._trace

    def transmitted(self, sender_id):
        """A hosted sender transmitted (this tick, or between ticks: it counts at the end of the next one)."""
        if sender_id not in self.hosted:
            raise ValueError(f"sender {sender_id} is not on device {self.device_id}")
        self._spoke.add(sender_id)

    def end_tick(self):
        """Ends a tick: updates the silent counts; True when a heartbeat is due."""
        for s in self._silent:
            self._silent[s] = 0 if s in self._spoke else min(self._silent[s] + 1, 255)
        self._spoke.clear()
        return any(n >= self.heartbeat_ticks for n in self._silent.values())

    def missed(self, n):
        """n ticks were skipped (section 16d): the device's time and every silent count advance by n, and so does
        the count of missed ticks; no sender ticks. True when a heartbeat is due (sent at the next tick)."""
        if n < 1:
            raise ValueError("at least one tick is missed")
        self.ticks = (self.ticks + n) & 0xFFFFFFFF
        self.missed_ticks = (self.missed_ticks + n) & 0xFFFFFFFF
        self._silent = {s: min(c + n, 255) for s, c in self._silent.items()}
        return any(c >= self.heartbeat_ticks for c in self._silent.values())

    def heartbeat(self, cards):
        """The heartbeat: cards is sender id -> card bytes for every hosted sender; each gets the device's period."""
        if set(cards) != set(self.hosted) or any(len(c) != CARD_BYTES for c in cards.values()):
            raise ValueError("a heartbeat carries one 16-byte card per hosted sender")
        entries = [Entry(s, t, cards[s][:CARD_PERIOD] + bytes((self.period_tenths,)) + cards[s][CARD_PERIOD + 1:])
                   for s, t in self.hosted.items()]
        header = Header(self.device_id, SENDER_DEVICE, self.sequence, 0, KIND_HEARTBEAT, self._trace)
        self.sequence = (self.sequence + 1) & 0xFFFF
        self._silent = dict.fromkeys(self._silent, 0)
        return build_heartbeat(header, entries)
