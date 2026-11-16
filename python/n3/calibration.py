"""What a node publishes so receivers can standardise its codes, the table they derive from it, and the
calibration update that carries it (spec/arithmetic.md, section 7b; spec/protocol.md, section 6)."""
import struct
from dataclasses import astuple, dataclass

import numpy as np

from n3.message import _HEADER, CODE_MAX, HEADER_BYTES, KIND_CALIBRATION, Header

POW = np.array([round(2 ** 15 * 2 ** (b / 16)) for b in range(16)], np.int64)
FRAGMENT_UNITS, MEAN_STEPS, SPREAD_STEPS = 118, 16, 16
_FRAGMENT = struct.Struct("<HHB")


@dataclass(frozen=True)
class Published:
    mean: np.ndarray        # uint8 per unit: the usual code in 1/16 of a code step
    spread: np.ndarray      # uint8 per unit: s = 2^((e − 128) / 16) code steps


def publish(calibrations):
    """The bytes a node publishes for its ports (Calibration per port, in message order)."""
    mean, spread = [], []
    for cal in calibrations:
        code_steps = CODE_MAX / cal.scale
        mean.append(np.clip(np.floor(MEAN_STEPS * code_steps * cal.mean + 0.5), 0, 255))
        log_spread = np.log2(np.maximum(code_steps * cal.spread, 2.0 ** -9))
        spread.append(np.clip(np.floor(128 + SPREAD_STEPS * log_spread + 0.5), 0, 255))
    return Published(np.concatenate(mean).astype(np.uint8), np.concatenate(spread).astype(np.uint8))


def table_of(published):
    """(gain uint16, offset int16) per unit."""
    q = 128 - published.spread.astype(np.int64)
    a, b = q // 16, q % 16
    up = POW[b] << np.maximum(a - 5, 0)
    down = (POW[b] + (np.int64(1) << np.maximum(4 - a, 0))) >> np.maximum(5 - a, 0)
    gain = np.minimum(np.where(a >= 5, up, down), 65535)
    offset = np.clip(-((gain * published.mean.astype(np.int64) + 8) >> 4), -32768, 32767)
    return gain.astype(np.uint16), offset.astype(np.int16)


# --- the calibration update ------------------------------------------------------------------------------------

def fragments(header, version, published, first_sequence=None):
    """The update as fragments (bytes), each a message of kind 3. Sequence numbers count up from first_sequence
    (default: the header's)."""
    sequence = header.sequence if first_sequence is None else first_sequence
    out = []
    for k, first in enumerate(range(0, len(published.mean), FRAGMENT_UNITS)):
        part = slice(first, first + FRAGMENT_UNITS)
        fields = astuple(header)[:2] + ((sequence + k) % 65536,) + (header.confidence, KIND_CALIBRATION, header.trace_id)
        out.append(_HEADER.pack(*fields) + _FRAGMENT.pack(version, first, len(published.mean[part]))
                   + published.mean[part].tobytes() + published.spread[part].tobytes())
    return out


def parse_fragment(data):
    """bytes -> (Header, version, first, mean bytes, spread bytes). Raises ValueError for anything to reject."""
    if len(data) < HEADER_BYTES + _FRAGMENT.size:
        raise ValueError("calibration fragment too short")
    header = Header(*_HEADER.unpack_from(data))
    version, first, count = _FRAGMENT.unpack_from(data, HEADER_BYTES)
    start = HEADER_BYTES + _FRAGMENT.size
    if header.kind != KIND_CALIBRATION or not 1 <= count <= FRAGMENT_UNITS or len(data) != start + 2 * count:
        raise ValueError("not a well-formed calibration fragment")
    body = np.frombuffer(data, np.uint8, 2 * count, start)
    return header, version, first, body[:count].copy(), body[count:].copy()


def apply_fragment(table, version, first, mean, spread):
    """A sender table with the fragment's units replaced by the table they derive."""
    if first + len(mean) > len(table.gain):
        raise ValueError("the fragment runs past the sender's units")
    gain, offset = table.gain.copy(), table.offset.copy()
    gain[first:first + len(mean)], offset[first:first + len(mean)] = table_of(Published(mean, spread))
    return type(table)(table.sender_id, table.group, gain, offset)
