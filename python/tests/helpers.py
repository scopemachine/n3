"""Small complete nodes for tests: a conv node with random fronts, two peers, a cross-modal partner, canaries and a
shadow front; and a leaky-bank node, whose front keeps a state, with canaries of several steps and a shadow."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

import n3.plugins  # noqa: F401  (the standard plug-ins, registered)
from n3.alarm import AlarmParams
from n3.front import run_front
from n3.message import SENDER_NODE
from n3.node import assemble_node, build_node, node_messages, real_values
from n3.plugins import leaky_bank
from n3.plugins.conv import ConvGraph, export_node, quantise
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
    usual = real_values(node, run_front(node.front, experience))[0].mean(0)
    w = 0.3 * rng.normal(size=(216, 4))
    head = (w, -usual @ w)                                  # centred, so the classes vary with the scene
    views = np.stack([noisy(experience, 10 + k) for k in range(len(PEERS))], 1)
    drifted = [{"w": layer["w"] + 0.15 * rng.normal(size=layer["w"].shape), "b": layer["b"]} for layer in trunk]
    parts = assemble_node(node, experience, head, SENDER, SENDER_NODE, peers=[(p, node) for p in PEERS], peer_views=views,
                          partner=(PARTNER, partner, experience, partner_view(experience)), alarm=ALARM,
                          preset_peer_levels=True, canary_inputs=experience[:3], versions=(2, 1))
    params, _ = quantise(drifted, experience, act_scales=node.plugin_data)
    adapted = ConvGraph(params, node.plugin_data).make()[0]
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


BANK_SHIFTS, SHADOW_SHIFTS, CANARY_STEPS = ((1, 4, 6), (3,)), ((2, 5, 7), (4,)), 8


def light(n, seed=0):
    """A light level that switches between dim and bright every 40 ticks, with noise: frames (n, 1, 1)."""
    level = np.where(np.arange(n) // 40 % 2, 200.0, 40.0)
    return noisy(level.reshape(-1, 1, 1), seed, sd=4.0)


@lru_cache(maxsize=None)
def bank_demo():
    """(parts, experience): a leaky-bank node whose head reads its change port, rising (class 0) or falling (class 1),
    so its class depends on the front's state. Three canaries of CANARY_STEPS inputs: a rise, a fall, steady light."""
    bank, segments = leaky_bank.LeakyBank.of(leaky_bank.LeakyBankParams(*BANK_SHIFTS)).make()
    experience = light(800)
    node = build_node(bank, segments, experience)
    above, below = np.tile([1.0, -1.0], (2, 1)), np.tile([-1.0, 1.0], (2, 1))
    head = (np.vstack([above, below]), np.zeros(2))
    canaries = np.concatenate([experience[36:44], experience[76:84], experience[10:18]])
    shadow = leaky_bank.LeakyBank.of(leaky_bank.LeakyBankParams(*SHADOW_SHIFTS)).make()[0]
    parts = assemble_node(node, experience, head, SENDER, SENDER_NODE, alarm=ALARM, canary_inputs=canaries,
                          canary_steps=CANARY_STEPS, shadow=shadow, head_port=leaky_bank.PORT_CHANGE, versions=(2, 1))
    return parts, experience


def on_runtime(parts):
    """A node or a resolver on the runtime (n3.runtime), opened from the bundle of its parts."""
    from n3 import runtime
    from n3.parts import ResolverParts, resolver_to_bundle as resolver_bundle
    from n3.parts import node_to_bundle as node_bundle
    if isinstance(parts, ResolverParts):
        return runtime.Resolver(resolver_bundle(parts))
    return runtime.Node(node_bundle(parts))
