"""What a device's Rhythm Machine carries (spec/arithmetic.md, section 16c): the node card and the resolver card,
the heartbeat that carries them (protocol.md, section 5) and the resolver's decision message (section 6). The
Rhythm Machine itself runs in the C runtime (n3.runtime.Rhythm)."""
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
