"""Small complete nodes for tests: a conv node with a random front, two peers and a cross-modal partner; and a
leaky-bank node, whose front keeps a state."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

import n3e.graph  # noqa: F401  (the operations every front here runs on)
from n3e.alarm import AlarmParams
from n3e.message import SENDER_NODE
from n3e.node import assemble_node, build_node, node_messages
from n3e.parts import PEER_GROUP
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e.intakes.conv import export_node
from tests.test_conv import random_trunk, smooth_images

SENDER, PEERS, PARTNER = 1, (2, 3), 9
ALARM = AlarmParams(window=8, hold=4, k_sd=3, calibrate=30)


def noisy(x, seed, sd=6.0):
    return np.clip(x + sd * np.random.default_rng(seed).standard_normal(x.shape), 0, 255).astype(np.uint8)


def partner_view(x):
    """What the partner senses of the same scene: another modality, here simply the scene transposed and inverted."""
    return (255 - x.transpose(0, 2, 1)).astype(np.uint8)


@lru_cache(maxsize=None)
def demo():
    """(parts, node, partner node, experience)."""
    experience = smooth_images(1200)
    trunk = random_trunk()
    node, partner = export_node(trunk, experience), export_node(random_trunk(seed=7), partner_view(experience))
    views = np.stack([noisy(experience, 10 + k) for k in range(len(PEERS))], 1)
    parts = assemble_node(node, experience, SENDER, SENDER_NODE, peers=[(p, node) for p in PEERS], peer_views=views,
                          partner=(PARTNER, partner, experience, partner_view(experience)), alarm=ALARM,
                          preset_peer_levels=True, front_version=2)
    return parts, node, partner, experience


def heard_for(scenes, seed=0, peers=PEERS):
    """Per scene, the messages of the peers and of the partner."""
    _, node, partner, _ = demo()
    by_peer = [node_messages(node, noisy(scenes, seed + 100 + k), p, SENDER_NODE) for k, p in enumerate(peers)]
    by_partner = node_messages(partner, partner_view(scenes), PARTNER, SENDER_NODE)
    return [list(m) for m in zip(*by_peer, by_partner)]


BANK_SHIFTS = ((1, 4, 6), (3,))
PROBE_BANK = ((1, 4, 6, 8, 10, 12, 14, 15), (6, 10))      # the board's light (spec/fronts/leaky-bank.md, 3)


def light(n, seed=0):
    """A light level that switches between dim and bright every 40 ticks, with noise: frames (n, 1, 1)."""
    level = np.where(np.arange(n) // 40 % 2, 200.0, 40.0)
    return noisy(level.reshape(-1, 1, 1), seed, sd=4.0)


@lru_cache(maxsize=None)
def bank_demo():
    """(parts, experience): a leaky-bank node on a light that switches between dim and bright."""
    bank, segments = leaky_bank_front(*BANK_SHIFTS)
    experience = light(800)
    node = build_node(bank, segments, experience)
    return assemble_node(node, experience, SENDER, SENDER_NODE, alarm=ALARM, front_version=2), experience


def same_kind(parts, sender_id):
    """Another node of the kind, one of `parts`' peers: its own sender id, and it hears the original in its place."""
    original = parts.policy.sender_id
    tables = parts.peers.senders if parts.peers else ()
    if sender_id not in {t.sender_id for t in tables if t.group == PEER_GROUP}:
        raise ValueError(f"sender {sender_id} is not one of node {original}'s peers")
    tables = tuple(replace(t, sender_id=original) if t.sender_id == sender_id else t for t in tables)
    return replace(parts, policy=replace(parts.policy, sender_id=sender_id), peers=replace(parts.peers, senders=tables))


def on_runtime(parts):
    """A node or a reader on the runtime (n3e.runtime), opened from the bundle of its parts."""
    from n3e import runtime
    from n3e.parts import ReaderParts, reader_to_bundle as reader_bundle
    from n3e.parts import node_to_bundle as node_bundle
    if isinstance(parts, ReaderParts):
        return runtime.Reader(reader_bundle(parts))
    return runtime.Node(node_bundle(parts))
