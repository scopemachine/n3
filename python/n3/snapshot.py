"""A snapshot of what a device learnt (arithmetic.md 16i, decision 67), on the host: read, and checked against the
bundle it belongs to by taking it back on a device opened from that bundle in the host library (one runtime, 49)."""
import hashlib
import struct
from dataclasses import dataclass

MAGIC, VERSION = b"n3sn", 1
HEAD, DIGEST = 24, 32


@dataclass(frozen=True)
class Snapshot:
    fingerprint: bytes
    saved: bytes
    statistics: bytes

    @classmethod
    def parse(cls, data):
        """The snapshot's parts, once its length, digest, magic, version and zeros hold; ValueError naming what fails."""
        data = bytes(data)
        if len(data) < HEAD + DIGEST:
            raise ValueError(f"a snapshot is at least {HEAD + DIGEST} bytes, not {len(data)}")
        if hashlib.sha256(data[:-DIGEST]).digest() != data[-DIGEST:]:
            raise ValueError("its digest does not match: damaged or cut short on the way")
        saved, statistics = struct.unpack_from("<II", data, 16)
        if data[:4] != MAGIC or data[4] != VERSION or any(data[5:8]) or any(data[12:16]):
            raise ValueError("not a snapshot of this version")
        if len(data) != HEAD + saved + statistics + DIGEST:
            raise ValueError("its lengths do not add up")
        return cls(data[8:12], data[HEAD:HEAD + saved], data[HEAD + saved:-DIGEST])


def fingerprint(bundle):
    return hashlib.sha256(bytes(bundle)).digest()[:4]


def check(bundle, data):
    """The snapshot, when a device of `bundle` takes it whole (16i); ValueError naming why not."""
    from n3.runtime import DeviceLoop, N3Error     # loads the C runtime: only the check needs it
    snapshot = Snapshot.parse(data)
    if snapshot.fingerprint != fingerprint(bundle):
        raise ValueError("it belongs to another bundle")
    try:
        DeviceLoop(bundle).load(data)
    except N3Error as refused:
        raise ValueError(f"a device of this bundle refuses it ({refused})") from None
    return snapshot
