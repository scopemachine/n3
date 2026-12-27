"""What a node publishes so receivers can standardise its codes, the table they derive from it, and the
calibration update that carries it (spec/arithmetic.md, section 7b; spec/protocol.md, section 6)."""
import struct
from dataclasses import astuple, dataclass

import numpy as np

from n3e.message import _HEADER, CODE_MAX, HEADER_BYTES, KIND_CALIBRATION, Header

POW = np.array([round(2 ** 15 * 2 ** (b / 16)) for b in range(16)], np.int64)
FRAGMENT_UNITS, MEAN_STEPS, SPREAD_STEPS = 118, 16, 16
_FRAGMENT = struct.Struct("<HHB")


@dataclass(frozen=True)
class Published:
    mean: np.ndarray        # uint8 per unit: the usual code in 1/16 of a code step
    spread: np.ndarray      # uint8 per unit: s = 2^((e − 128) / 16) code steps


def _publish_code_units(mean_codes, spread_codes):
    mean = np.clip(np.floor(MEAN_STEPS * mean_codes + 0.5), 0, 255)
    spread = np.clip(np.floor(128 + SPREAD_STEPS * np.log2(np.maximum(spread_codes, 2.0 ** -9)) + 0.5), 0, 255)
    return mean.astype(np.uint8), spread.astype(np.uint8)


def publish(calibrations):
    """The bytes a node publishes for its ports (Calibration per port, in message order)."""
    parts = [_publish_code_units(cal.mean * CODE_MAX / cal.scale, cal.spread * CODE_MAX / cal.scale) for cal in calibrations]
    return Published(np.concatenate([m for m, _ in parts]), np.concatenate([s for _, s in parts]))


def read_floored(published):
    """What a reader derives its table from (decision 94): each unit's spread byte at least its node's median one (the
    lower middle of an even count), so a unit quiet in the build's recordings is not turned up beyond the node's typical
    unit. The node's own table, its alarms and its peers' tables keep the published bytes."""
    floor = np.sort(published.spread)[(len(published.spread) - 1) // 2]
    return Published(published.mean, np.maximum(published.spread, floor).astype(np.uint8))


def table_of(published):
    """(gain uint16, offset int16) per unit, by the C runtime's n3_calibration_table (arithmetic.md, 7b)."""
    from n3e import _native
    ffi, lib = _native.ffi, _native.lib
    n = len(published.mean)
    gain, offset = ffi.new("uint16_t[]", n), ffi.new("int16_t[]", n)
    mean = ffi.from_buffer("uint8_t[]", np.ascontiguousarray(published.mean, np.uint8))
    spread = ffi.from_buffer("uint8_t[]", np.ascontiguousarray(published.spread, np.uint8))
    for first in range(0, n, 32768):            # the C count is a uint16; a node's units never reach it
        lib.n3_calibration_table(mean + first, spread + first, min(32768, n - first),
                                 gain + first, offset + first)
    return (np.frombuffer(ffi.buffer(gain, 2 * n), np.uint16).copy(),
            np.frombuffer(ffi.buffer(offset, 2 * n), np.int16).copy())


# --- the calibration update ------------------------------------------------------------------------------------

def fragments(header, version, published, first_sequence=None):
    """The update as fragments (bytes), each a message of kind 3. Sequence numbers count up from first_sequence
    (default: the header's)."""
    sequence = header.sequence if first_sequence is None else first_sequence
    out = []
    for k, first in enumerate(range(0, len(published.mean), FRAGMENT_UNITS)):
        part = slice(first, first + FRAGMENT_UNITS)
        fields = astuple(header)[:2] + ((sequence + k) % 65536, KIND_CALIBRATION, header.trace_id)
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
