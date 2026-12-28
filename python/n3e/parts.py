"""The bundle parts, builder side: what a node's and a reader's bundles hold, written and read.

    NodeParts, ReaderParts               everything a bundle holds (bundle.md)
    node_to_bundle, node_from_bundle       a node's parts <-> its bundle bytes
    reader_to_bundle, reader_from_bundle

The constituent dataclasses stay in their spec modules (n3e.front, n3e.policy, n3e.monitor,
n3e.receiver, n3e.reader, n3e.bundle's Sampler); this module only assembles the two top-level parts.
Nothing here runs on a device: the tick itself is n3e.runtime, opened from the bytes these write.
"""
import struct
from dataclasses import dataclass, fields

from n3e.bundle import Sampler, read_bundle, write_bundle
from n3e.calibration import Published
from n3e.front import Front
from n3e.monitor import Novelty
from n3e.policy import Policy
from n3e.receiver import Receiver

VALID_PEER, VALID_CROSS = 1, 2
PEER_GROUP, PARTNER_GROUP = 0, 1
ALARM_NOVELTY, ALARM_PEER, ALARM_CROSS = 0, 1, 2
NODE_REPORT_BYTES = struct.Struct("<BBBxIII16s").size
MAX_KNOWN_READERS = 4               # known readers of the task: the first four learnt of (section 16b)
READER_REPORT_BYTES = struct.Struct("<BBBB16s").size


@dataclass(frozen=True)
class NodeParts:
    """Everything a node's bundle holds."""
    front: Front
    ports: tuple
    calibration: Published          # what the node publishes; its own table derives from it
    policy: Policy
    novelty: Novelty
    alarms: tuple                   # AlarmParams: novelty, peer deviation, cross-modal distance
    peers: Receiver = None          # whom it listens to: group 0 peers of its kind, group 1 its partner
    projections: tuple = None       # (own side, partner side)
    sampler: Sampler = None         # from a reading to the front's input byte; the device applies it (16h)


def node_to_bundle(parts):
    return write_bundle(**{f.name: getattr(parts, f.name) for f in fields(parts)})


def node_from_bundle(data):
    bundle = read_bundle(data)
    return NodeParts(**{f.name: getattr(bundle, f.name) for f in fields(NodeParts)})


@dataclass(frozen=True)
class ReaderParts:
    """Everything a reader's bundle holds: whom it listens to and its readout, and its own settings."""
    receiver: object                    # Receiver, with C > 0 classes
    policy: object                      # ResolverPolicy
    learning: object = None             # Learning: the readout learns from corrections (section 16e), the reader
    act: object = None                  # Act: what a reader that acts gives (bundle.md, 18; arithmetic.md, 16l)


def reader_to_bundle(parts):
    return write_bundle(receiver=parts.receiver, resolver=parts.policy, learning=parts.learning, act=parts.act)


def reader_from_bundle(data):
    bundle = read_bundle(data)
    if bundle.receiver is None or bundle.resolver is None:
        raise ValueError("a reader bundle holds RECEIVER and RESOLVER sections")
    return ReaderParts(bundle.receiver, bundle.resolver, bundle.learning, bundle.act)
