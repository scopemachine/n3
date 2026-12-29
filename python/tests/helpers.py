"""Small complete views for tests: a conv view with a random front, two peers and a cross-modal partner; and a
leaky-bank view, whose front keeps a state."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

import n3e.graph  # noqa: F401  (the operations every front here runs on)
from n3e.alarm import AlarmParams
from n3e.message import SENDER_VIEW
from n3e.view import assemble_view, build_view, view_messages
from n3e.parts import PEER_GROUP
from n3e.intakes.leaky_bank import leaky_bank_front
from n3e.intakes.conv import export_view
from tests.test_conv import random_trunk, smooth_images

SENDER, PEERS, PARTNER = 1, (2, 3), 9
ALARM = AlarmParams(window=8, hold=4, k_sd=3, calibrate=30)


def noisy(x, seed, sd=6.0):
    return np.clip(x + sd * np.random.default_rng(seed).standard_normal(x.shape), 0, 255).astype(np.uint8)


def partner_scene(x):
    """What the partner senses of the same scene: another modality, here simply the scene transposed and inverted."""
    return (255 - x.transpose(0, 2, 1)).astype(np.uint8)


@lru_cache(maxsize=None)
def image_view():
    """(parts, view, partner view, experience)."""
    experience = smooth_images(1200)
    trunk = random_trunk()
    view, partner = export_view(trunk, experience), export_view(random_trunk(seed=7), partner_scene(experience))
    peer_inputs = np.stack([noisy(experience, 10 + k) for k in range(len(PEERS))], 1)
    parts = assemble_view(view, experience, SENDER, SENDER_VIEW, peers=[(p, view) for p in PEERS], peer_inputs=peer_inputs,
                          partner=(PARTNER, partner, experience, partner_scene(experience)), alarm=ALARM,
                          preset_peer_levels=True, front_version=2)
    return parts, view, partner, experience


def heard_for(scenes, seed=0, peers=PEERS):
    """Per scene, the messages of the peers and of the partner."""
    _, view, partner, _ = image_view()
    by_peer = [view_messages(view, noisy(scenes, seed + 100 + k), p, SENDER_VIEW) for k, p in enumerate(peers)]
    by_partner = view_messages(partner, partner_scene(scenes), PARTNER, SENDER_VIEW)
    return [list(m) for m in zip(*by_peer, by_partner)]


BANK_SHIFTS = ((1, 4, 6), (3,))
PROBE_BANK = ((1, 4, 6, 8, 10, 12, 14, 15), (6, 10))      # the board's light (spec/fronts/leaky-bank.md, 3)


def light(n, seed=0):
    """A light level that switches between dim and bright every 40 ticks, with noise: frames (n, 1, 1)."""
    level = np.where(np.arange(n) // 40 % 2, 200.0, 40.0)
    return noisy(level.reshape(-1, 1, 1), seed, sd=4.0)


@lru_cache(maxsize=None)
def bank_view():
    """(parts, experience): a leaky-bank view on a light that switches between dim and bright."""
    bank, segments = leaky_bank_front(*BANK_SHIFTS)
    experience = light(800)
    view = build_view(bank, segments, experience)
    return assemble_view(view, experience, SENDER, SENDER_VIEW, alarm=ALARM, front_version=2), experience


def same_kind(parts, sender_id):
    """Another view of the kind, one of `parts`' peers: its own sender id, and it hears the original in its place."""
    original = parts.policy.sender_id
    tables = parts.peers.senders if parts.peers else ()
    if sender_id not in {t.sender_id for t in tables if t.group == PEER_GROUP}:
        raise ValueError(f"sender {sender_id} is not one of view {original}'s peers")
    tables = tuple(replace(t, sender_id=original) if t.sender_id == sender_id else t for t in tables)
    return replace(parts, policy=replace(parts.policy, sender_id=sender_id), peers=replace(parts.peers, senders=tables))


def on_runtime(parts):
    """A view or a reader on the runtime (n3e.runtime), opened from the bundle of its parts."""
    from n3e import runtime
    from n3e.parts import ReaderParts, reader_to_bundle as reader_bundle
    from n3e.parts import view_to_bundle as view_bundle
    if isinstance(parts, ReaderParts):
        return runtime.Reader(reader_bundle(parts))
    return runtime.View(view_bundle(parts))
