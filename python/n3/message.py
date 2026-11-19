"""The v0 message (spec/protocol.md) and the integer code rule (spec/arithmetic.md, section 6)."""
import struct
from dataclasses import dataclass

import numpy as np

from n3.quant import fixed_point_u16

NODE_IMAGERY, NODE_SOUND, NODE_SOUND_BAND = 1, 2, 3          # sender types (protocol.md, section 2): nodes,
SENDER_DEVICE, SENDER_RESOLVER = 4, 5                         # a device, a resolver
KIND_PORTS, KIND_HEARTBEAT, KIND_CALIBRATION, KIND_PROJECTED, KIND_DECISION = 1, 2, 3, 4, 5
PORT_COLUMNAR, PORT_WIDE = 1, 2
RESERVED, EXTENSION = 0, 255
CODE_MAX = 15
SECTION_BYTES = 2
_HEADER = struct.Struct("<BBHBBH")
RADIO_FRAME_BYTES = 250          # one radio frame (ESP-NOW): the longest message a node keeps
HEADER_BYTES = _HEADER.size
_SPREAD_FLOOR = 0.01


# --- calibration -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Calibration:
    """What a node publishes about one port: its clipping scale and each unit's usual mean and std (real units)."""
    scale: float
    mean: np.ndarray
    std: np.ndarray

    @property
    def spread(self):
        """What receivers divide by: the std, floored so nearly dead units do not dominate."""
        return np.maximum(self.std, _SPREAD_FLOOR * np.median(self.std))


def fit_calibration(values, clip_percentile=99.9):
    """From the node's own unlabelled port values (n, d), in real units."""
    scale = float(np.percentile(values, clip_percentile))
    return Calibration(scale if scale > 0 else 1.0, values.mean(0), values.std(0))


# --- port values to codes ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Segment:
    count: int
    mult: int
    shift: int


@dataclass(frozen=True)
class PortCode:
    port_id: int
    segments: tuple

    @property
    def count(self):
        return sum(s.count for s in self.segments)


def _fit_segment(count, unit_scale, u_max, port_scale):
    return Segment(int(count), *fixed_point_u16(unit_scale * CODE_MAX / port_scale, u_max))


def fit_port_code(port_id, segments, port_scale):
    """segments: [(units, real value of one unit, largest unit value)]; port_scale: the port's clipping scale."""
    return PortCode(port_id, tuple(_fit_segment(*s, port_scale) for s in segments))


def encode_codes(port_code, u):
    """Port units (n, d), non-negative integers -> 4-bit codes (n, d)."""
    u = np.asarray(u)
    if u.ndim != 2 or u.shape[1] != port_code.count:
        raise ValueError(f"port {port_code.port_id} has {port_code.count} units, got {u.shape}")
    out, start = np.empty(u.shape, np.uint8), 0
    for seg in port_code.segments:
        part = u[:, start:start + seg.count].astype(object)       # exact integers: the bound below must not wrap
        if part.size and (part.min() < 0 or part.max() * seg.mult + 2 ** (seg.shift - 1) >= 2 ** 32):
            raise ValueError("a port value is negative or overflows the 32-bit code rule")
        scaled = (part.astype(np.uint64) * np.uint64(seg.mult) + np.uint64(2 ** (seg.shift - 1))) >> np.uint64(seg.shift)
        out[:, start:start + seg.count] = np.minimum(scaled, CODE_MAX)
        start += seg.count
    return out


def pack_codes(codes):
    """Codes (n, d) -> bytes (n, ceil(d / 2)): two per byte, the first in the high nibble."""
    padded = np.pad(np.asarray(codes, np.uint8), ((0, 0), (0, codes.shape[1] % 2)))
    return (padded[:, 0::2] << 4 | padded[:, 1::2]).astype(np.uint8)


def unpack_codes(packed, d):
    packed = np.asarray(packed, np.uint8)
    out = np.empty((len(packed), 2 * packed.shape[1]), np.uint8)
    out[:, 0::2], out[:, 1::2] = packed >> 4, packed & 0x0F
    return out[:, :d]


# --- the message ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Header:
    sender_id: int
    node_type: int          # the sender type: a kind of node, a device or a resolver
    sequence: int
    confidence: int
    kind: int
    trace_id: int

    def pack(self):
        return _HEADER.pack(self.sender_id, self.node_type, self.sequence, self.confidence, self.kind, self.trace_id)

    @classmethod
    def unpack(cls, data):
        """The header at the start of a message; ValueError if the message is shorter than one."""
        if len(data) < HEADER_BYTES:
            raise ValueError("a message is at least a header")
        return cls(*_HEADER.unpack_from(data))


def message_size(port_counts):
    return HEADER_BYTES + sum(SECTION_BYTES + -(-n // 2) for n in port_counts)


def build_message(header, sections):
    """sections: [(port id, codes (d,))]; they are sent in ascending port id."""
    out = bytearray(_HEADER.pack(header.sender_id, header.node_type, header.sequence, header.confidence,
                                 header.kind, header.trace_id))
    for port_id, codes in sorted(sections, key=lambda s: s[0]):
        codes = np.asarray(codes)
        if codes.ndim != 1 or not 1 <= len(codes) <= 255:
            raise ValueError("a section carries 1 to 255 codes")
        if codes.size and (codes.min() < 0 or codes.max() > CODE_MAX):
            raise ValueError("codes are 4 bits")
        out += bytes([port_id, len(codes)]) + pack_codes(codes[None, :])[0].tobytes()
    return bytes(out)


def parse_message(data, known_ports=None):
    """bytes -> (Header, {port id: codes}); ports outside `known_ports` (if given) are skipped.
    Raises ValueError for anything protocol.md, section 4 tells a receiver to reject."""
    if len(data) < HEADER_BYTES:
        raise ValueError("message shorter than its header")
    header = Header(*_HEADER.unpack_from(data))
    if header.kind == RESERVED:
        raise ValueError("kind 0 is reserved")
    ports, seen, at = {}, set(), HEADER_BYTES
    while at < len(data):
        if at + SECTION_BYTES > len(data):
            raise ValueError("section header cut short")
        port_id, count = data[at], data[at + 1]
        size = -(-count // 2)
        if count == 0 or at + SECTION_BYTES + size > len(data):
            raise ValueError("empty section, or section running past the end of the message")
        if port_id in seen:
            raise ValueError(f"port {port_id} appears twice")
        seen.add(port_id)
        if known_ports is None or port_id in known_ports:
            payload = np.frombuffer(data, np.uint8, size, at + SECTION_BYTES)
            ports[port_id] = unpack_codes(payload[None, :], count)[0]
        at += SECTION_BYTES + size
    return header, ports
