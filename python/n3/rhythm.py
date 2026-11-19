"""The Rhythm Machine: a node's own pacemaker, and the node card it sends with each heartbeat.

It is the one place where a node's sense of time lives: the tick counter (uptime, trace ids), the count of silent
ticks that decides when a heartbeat is due, the sequence number, and the heartbeat period published in the node
card (spec/protocol.md, section 5; spec/arithmetic.md, sections 11 and 16). It is not a shared clock: nodes do not
synchronise. Liveness (n3.liveness) is the listening side.
"""
import struct
from dataclasses import astuple, dataclass

from n3.message import HEADER_BYTES, KIND_HEARTBEAT, Header, _HEADER

FLAG_NOVELTY, FLAG_PEER, FLAG_CROSS, FLAG_CANARY, FLAG_SHADOW, FLAG_CALIBRATING, FLAG_STUCK = 1, 2, 4, 8, 16, 32, 64
_CARD = struct.Struct("<HHIHBBBBBB")
CARD_BYTES = _CARD.size
HEARTBEAT_BYTES = HEADER_BYTES + CARD_BYTES


@dataclass(frozen=True)
class NodeCard:
    core_version: int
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


def build_heartbeat(header, card):
    return _HEADER.pack(*astuple(header)) + card.pack()


def parse_heartbeat(data):
    if len(data) != HEARTBEAT_BYTES:
        raise ValueError(f"a heartbeat is {HEARTBEAT_BYTES} bytes")
    header = Header(*_HEADER.unpack_from(data))
    if header.kind != KIND_HEARTBEAT:
        raise ValueError("not a heartbeat")
    return header, NodeCard.unpack(data[HEADER_BYTES:])


@dataclass
class RhythmMachine:
    heartbeat_ticks: int
    period_tenths: int
    ticks: int = 0
    silent: int = 0
    sequence: int = 0
    messages_sent: int = 0

    def tick(self):
        """Starts a tick; returns its trace id."""
        trace = self.ticks & 0xFFFF
        self.ticks = (self.ticks + 1) & 0xFFFFFFFF
        return trace

    def transmitted(self, ports_message):
        """Records a transmission (any transmission is proof of life); returns its sequence number."""
        sequence = self.sequence
        self.sequence = (sequence + 1) & 0xFFFF
        self.silent = 0
        if ports_message:
            self.messages_sent = (self.messages_sent + 1) & 0xFFFF
        return sequence

    def stayed_silent(self):
        """Records a tick without a message; True when a heartbeat is due."""
        self.silent += 1
        return self.silent >= self.heartbeat_ticks
