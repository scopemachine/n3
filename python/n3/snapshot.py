"""A snapshot of what a device learnt (arithmetic.md 16i and 16k, decisions 67 and 69), on the host: read, and checked
against the bundle it belongs to by taking it back on a device opened from that bundle in the host library (one
runtime, 49)."""
import hashlib
from dataclasses import dataclass

MAGIC, VERSION = b"n3sn", 2
HEAD, DIGEST = 16, 32
COPY, LOCAL = 0, 1
SCOPES = {COPY: "copy", LOCAL: "local"}


@dataclass(frozen=True)
class Snapshot:
    scope: str
    readers: int
    health_nodes: int
    fingerprint: bytes
    body: bytes         # the readers' readouts and statistics, and for a local snapshot the days after them

    @classmethod
    def parse(cls, data):
        """The snapshot's head and body, once its length, digest, magic, version and scope hold; ValueError naming
        what fails. What the body holds is the bundle's to say: `check` takes it back."""
        data = bytes(data)
        if len(data) < HEAD + DIGEST:
            raise ValueError(f"a snapshot is at least {HEAD + DIGEST} bytes, not {len(data)}")
        if hashlib.sha256(data[:-DIGEST]).digest() != data[-DIGEST:]:
            raise ValueError("its digest does not match: damaged or cut short on the way")
        if data[:4] != MAGIC or data[4] != VERSION or data[5] not in SCOPES:
            raise ValueError("not a snapshot of this version")
        if int.from_bytes(data[12:16], "little") != len(data) - DIGEST:
            raise ValueError("its length does not add up")
        return cls(SCOPES[data[5]], data[6], data[7], data[8:12], data[HEAD:-DIGEST])


def fingerprint(bundle):
    return hashlib.sha256(bytes(bundle)).digest()[:4]


def check(bundle, data):
    """The snapshot, when a device of `bundle` takes it whole (16i, 16k); ValueError naming why not."""
    from n3.runtime import DeviceLoop, N3Error     # loads the C runtime: only the check needs it
    snapshot = Snapshot.parse(data)
    if snapshot.fingerprint != fingerprint(bundle):
        raise ValueError("it belongs to another bundle")
    try:
        DeviceLoop(bundle).load(data)
    except N3Error as refused:
        raise ValueError(f"a device of this bundle refuses it ({refused})") from None
    return snapshot
