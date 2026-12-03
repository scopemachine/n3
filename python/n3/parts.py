"""The bundle parts, builder side: what a node's and a resolver's bundles hold, written and read.

    NodeParts, ResolverParts               everything a bundle holds (bundle.md)
    node_to_bundle, node_from_bundle       a node's parts <-> its bundle bytes
    resolver_to_bundle, resolver_from_bundle

The constituent dataclasses stay in their spec modules (n3.front, n3.head, n3.policy, n3.monitor,
n3.receiver, n3.reader, n3.bundle's Sampler); this module only assembles the two top-level parts.
Nothing here runs on a device: the tick itself is n3.runtime, opened from the bytes these write.
"""
import struct
from dataclasses import dataclass, fields

from n3.bundle import Sampler, read_bundle, write_bundle
from n3.calibration import Published
from n3.front import Front
from n3.head import Head
from n3.maintain import Canaries
from n3.monitor import Novelty
from n3.policy import Policy
from n3.receiver import Receiver

NO_CLASS = 255                      # the class of a node without a head: its readers decide (arithmetic.md, 10)
VALID_PEER, VALID_CROSS = 1, 2
PEER_GROUP, PARTNER_GROUP = 0, 1
ALARM_NOVELTY, ALARM_PEER, ALARM_CROSS = 0, 1, 2
NODE_REPORT_BYTES = struct.Struct("<BBBBB3xIII16s").size
MAX_KNOWN_RESOLVERS = 4             # known resolvers of the task: the first four learnt of (section 16b)
RESOLVER_REPORT_BYTES = struct.Struct("<BBBB16s").size


@dataclass(frozen=True)
class NodeParts:
    """Everything a node's bundle holds."""
    front: Front
    ports: tuple
    calibration: Published          # what the node publishes; its own table derives from it
    head: Head                      # None: a node whose readers decide (bundle.md, 5)
    policy: Policy
    novelty: Novelty
    alarms: tuple                   # AlarmParams: novelty, peer deviation, cross-modal distance
    peers: Receiver = None          # whom it listens to: group 0 peers of its kind, group 1 its partner
    projections: tuple = None       # (own side, partner side)
    canaries: Canaries = None
    shadow: Front = None
    sampler: Sampler = None         # from a reading to the front's input byte; the device applies it (16h)


def node_to_bundle(parts):
    return write_bundle(**{f.name: getattr(parts, f.name) for f in fields(parts)})


def node_from_bundle(data):
    bundle = read_bundle(data)
    return NodeParts(**{f.name: getattr(bundle, f.name) for f in fields(NodeParts)})


@dataclass(frozen=True)
class ResolverParts:
    """Everything a resolver's bundle holds: whom it listens to and its readout, and its own settings."""
    receiver: object                    # Receiver, with C > 0 classes
    policy: object                      # ResolverPolicy
    learning: object = None             # Learning: the readout learns from corrections (section 16e), the reader


def resolver_to_bundle(parts):
    return write_bundle(receiver=parts.receiver, resolver=parts.policy, learning=parts.learning)


def resolver_from_bundle(data):
    bundle = read_bundle(data)
    if bundle.receiver is None or bundle.resolver is None:
        raise ValueError("a resolver bundle holds RECEIVER and RESOLVER sections")
    return ResolverParts(bundle.receiver, bundle.resolver, bundle.learning)
