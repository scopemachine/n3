"""A small complete node for tests: random fronts, two peers, a cross-modal partner, canaries and a shadow front."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

from n3.alarm import AlarmParams
from n3.front import run_front
from n3.message import SENDER_NODE
from n3.node import assemble_node, node_messages
from n3.plugins.conv import export_node, quantise, real_ports
from tests.test_plugin_conv import random_trunk, smooth_images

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
    rng = np.random.default_rng(0)
    usual = real_ports(node.front, node.plugin_data, *run_front(node.front, experience))[0].mean(0)
    w = 0.3 * rng.normal(size=(216, 4))
    head = (w, -usual @ w)                                  # centred, so the classes vary with the scene
    views = np.stack([noisy(experience, 10 + k) for k in range(len(PEERS))], 1)
    drifted = [{"w": layer["w"] + 0.15 * rng.normal(size=layer["w"].shape), "b": layer["b"]} for layer in trunk]
    parts = assemble_node(node, experience, head, SENDER, SENDER_NODE, peers=[(p, node) for p in PEERS], peer_views=views,
                          partner=(PARTNER, partner, experience, partner_view(experience)), alarm=ALARM,
                          preset_peer_levels=True, canary_inputs=experience[:3], versions=(2, 1))
    adapted = quantise(drifted, experience, act_scales=node.plugin_data)[0]
    return replace(parts, front=adapted, shadow=node.front), node, partner, experience


def steady():
    """The demo node before it adapted: its original front is the active one."""
    parts = demo()[0]
    return replace(parts, front=parts.shadow)


def heard_for(scenes, seed=0, peers=PEERS):
    """Per scene, the messages of the peers and of the partner."""
    _, node, partner, _ = demo()
    by_peer = [node_messages(node, noisy(scenes, seed + 100 + k), p, SENDER_NODE) for k, p in enumerate(peers)]
    by_partner = node_messages(partner, partner_view(scenes), PARTNER, SENDER_NODE)
    return [list(m) for m in zip(*by_peer, by_partner)]
