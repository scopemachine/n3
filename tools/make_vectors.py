"""Write the golden vector sets from the fixtures (fixtures/README.md).

    tools/run.sh make_vectors python tools/make_vectors.py      # writes out/vectors/; copy the sets to spec/vectors/

  slice_v1     two imagery senders (the developed core) and a receiver reading the digit; then each sender's
               calibration update and the tables a receiver rebuilds from it
  node_v1      360 ticks of one imagery node with two peers and a sound partner: scenes that stay and change,
               lost and broken messages, a brightened camera from tick 200, the partner's microphone dead from
               225, a peer muted at 250 and unmuted at 280, canary checks and a rollback at 300-320, a
               recalibration at 340. The node starts on an adapted (perturbed) core, which its first tick's canary
               check rolls back to the shadow (the developed core).
  liveness_v1  heartbeats of four senders on two links over a jittery link: one sender dies, one link has an outage
"""
import datetime
import os
from dataclasses import replace
from pathlib import Path

import numpy as np

import data
from n3.alarm import AlarmParams
from n3.bundle import write_bundle
from n3.calibration import publish
from n3.conformance import (NO_SENDER, OP_CANARIES, OP_MUTE, OP_RECALIBRATE, OP_ROLLBACK, OP_UNMUTE, liveness_events, run_liveness,
                            run_node, run_slice,
                            slots, write_vectors)
from n3.core import quantise_core
from n3.maintain import canary_drift
from n3.message import NODE_IMAGERY, NODE_SOUND
from n3.node import assemble_node, build_node, node_codes, node_messages
from n3.receiver import Receiver, fit_readout, pool, quantise_readout, sender_table
from n3.runtime import to_bundle

OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "vectors"
EXPERIENCE, TRAIN, DIGITS, NOISE, SENDERS, VERSION = 2000, 5000, 56, 0.1, (1, 2), 1
TICKS, PEERS, PARTNER, PAIRS = 360, (2, 3), 9, 3000
STILL, FAULT_AT, MISMATCH_AT, MUTE_AT, CANARY_AT, BRIGHTER, LOST = (110, 165), 200, 225, 250, 300, 0.3, 0.1
UNMUTE_AT, RECALIBRATE_AT = 280, 340
NODE_ALARM = AlarmParams(window=20, hold=10, k_sd=3, calibrate=100)      # the rule on a short stream
NOVELTY_CALIBRATE = 40     # novelty takes one value per ports message: fewer values in the short stream


def to_u8(x):
    return np.rint(np.clip(x, 0, 1) * 255).astype(np.uint8)


def second_view(x_u8, rng, noise=NOISE):
    """The same scene through another camera: one pixel to the right, with sensor noise."""
    shifted = np.pad(x_u8, ((0, 0), (0, 0), (1, 0)))[:, :, :-1] / 255.0
    return to_u8(shifted + noise * rng.standard_normal(shifted.shape))


def provenance(**more):
    return {"generator": "tools/make_vectors.py", "date": datetime.date.today().isoformat(), "data": "fixtures/",
            "arithmetic": "spec/arithmetic.md draft 2", "pipeline": "int8", **more}


# --- slice ---------------------------------------------------------------------------------------------------

def edge_inputs(rng):
    checker = (255 * (np.indices((14, 14)).sum(0) % 2)).astype(np.uint8)
    return np.stack([np.zeros((14, 14), np.uint8), np.full((14, 14), 255, np.uint8), checker, 255 - checker]
                    + [rng.integers(0, 256, (14, 14)).astype(np.uint8) for _ in range(4)])


def slice_set(img):
    rng = np.random.default_rng(0)
    experience = img["digits_X"][:EXPERIENCE]
    x_train, y_train = img["digits_X"][EXPERIENCE:EXPERIENCE + TRAIN], img["digits_y"][EXPERIENCE:EXPERIENCE + TRAIN]
    node = build_node(data.imagery_core()[0], experience)
    tables = tuple(sender_table(s, 0, node.calibrations) for s in SENDERS)
    blank = Receiver(tables, np.zeros((252, 10), np.int8), np.zeros(10, np.int32))
    codes = {1: node_codes(node, x_train), 2: node_codes(node, second_view(x_train, rng))}
    receiver = Receiver(tables, *quantise_readout(*fit_readout(pool(blank, codes), y_train, 10)))
    first = np.concatenate([img["digits_test_X"][:DIGITS], edge_inputs(rng)])
    given = {"inputs": np.stack([first, second_view(first, rng)], 1), "present": np.ones((len(first), 2), bool)}
    given["present"][3::8, 1], given["present"][5::8, 0] = False, False
    given["present"][7::16] = False
    bundles = {"node.n3b": write_bundle(core=node.core, ports=node.ports, calibration=publish(node.calibrations)),
               "receiver.n3b": write_bundle(receiver=receiver)}
    settings = {"senders": list(SENDERS), "version": VERSION}
    write_vectors(OUT / "slice_v1", "slice", given, settings, bundles, provenance(
        core="fixtures/cores.npz imagery (developed, seed 0)", inputs="digits_test_X[:56] + 8 edge inputs",
        activation_scale="maximum over 2,000 training digits"))
    out = run_slice(bundles, given, settings)
    right = out["decisions"][:DIGITS] == img["digits_test_y"][:DIGITS]
    assert all(np.array_equal(out["gain"][k], t.gain) and np.array_equal(out["offset"][k], t.offset) for k, t in enumerate(tables))
    print(f"slice_v1: {len(first)} events, node bundle {len(bundles['node.n3b']):,} B, receiver bundle "
          f"{len(bundles['receiver.n3b']):,} B, digits right {right.mean() * 100:.1f}%; calibration update "
          f"{out['calibration'][0, :, 0].tolist()} B", flush=True)


# --- node ------------------------------------------------------------------------------------------------------

def adapted_core(trunk, node, head, canaries, experience, rng):
    """The developed core with its weights disturbed just enough for the canaries to notice."""
    for strength in (0.1, 0.2, 0.3, 0.4, 0.6, 0.8, 1.2):
        moved = [{"w": layer["w"] + strength * layer["w"].std() * rng.standard_normal(layer["w"].shape), "b": layer["b"]}
                 for layer in trunk]
        core = quantise_core(moved, experience, act_scales=node.act_scales)[0]
        drift = canary_drift(core, head, canaries)
        print(f"  disturbance {strength} sd: canary drift {drift}/255", flush=True)
        if drift > canaries.threshold:
            return core, strength, drift
    raise RuntimeError("no disturbance moved the canaries")


def node_set(img, snd):
    rng = np.random.default_rng(1)
    held_out = snd["speakers"] == sorted(set(snd["speakers"]))[0]
    clips, clip_digit = snd["X"], snd["y"]
    images, image_digit = img["digits_X"][-PAIRS:], img["digits_y"][-PAIRS:]

    def clip_for(digits, pool_mask):
        return np.array([rng.choice(np.flatnonzero(pool_mask & (clip_digit == d))) for d in digits])
    trunk, head = data.imagery_core()
    node = build_node(trunk, images[:EXPERIENCE])
    partner = build_node(data.sound_core(), clips[~held_out])
    views = np.stack([second_view(images[:EXPERIENCE], rng, 0.05) for _ in PEERS], 1)
    parts = assemble_node(node, images[:EXPERIENCE], head, 1, NODE_IMAGERY, peers=[(p, node) for p in PEERS], peer_views=views,
                          partner=(PARTNER, partner, images, clips[clip_for(image_digit, ~held_out)]), alarm=NODE_ALARM,
                          preset_peer_levels=True, canary_inputs=img["digits_test_X"][500:505], versions=(2, 1))
    core, strength, drift = adapted_core(trunk, node, parts.head, parts.canaries, images[:EXPERIENCE], rng)
    parts = replace(parts, core=core, shadow=node.core)
    parts = replace(parts, alarms=(replace(parts.alarms[0], calibrate=NOVELTY_CALIBRATE),) + parts.alarms[1:])

    scene = np.repeat(np.arange(TICKS), rng.integers(1, 7, TICKS))[:TICKS]          # each scene stays 1 to 6 ticks
    scene[STILL[0]:STILL[1]] = scene[STILL[0]]
    digits, shown = img["digits_test_y"][scene], img["digits_test_X"][scene]
    own = to_u8(shown / 255.0 + 0.02 * rng.standard_normal(shown.shape))
    own[STILL[0]:STILL[1]] = shown[STILL[0]]                                          # a perfectly still stretch
    own[FAULT_AT:] = to_u8(own[FAULT_AT:] / 255.0 + BRIGHTER)                         # the camera turns brighter
    heard = [node_messages(node, second_view(shown, rng, 0.05), p, NODE_IMAGERY) for p in PEERS]
    heard_clips = clips[clip_for(digits, held_out)]
    heard_clips[MISMATCH_AT:] = 0                                                     # the partner's microphone dies
    heard.append(node_messages(partner, heard_clips, PARTNER, NODE_SOUND))
    heard = np.stack([slots(m) for m in heard], 1)
    heard[rng.random(heard.shape[:2]) < LOST, 0] = 0                                  # lost messages
    heard[50, 0, 0] = 60                                                              # cut short
    heard[51, 0, 6] = 2                                                               # not a ports message
    heard[52, 0, 1] = 77                                                              # from a stranger
    heard[53, 1] = heard[53, 0]                                                       # the same sender twice
    ops = np.zeros(TICKS, np.uint8)
    ops[MUTE_AT], ops[CANARY_AT], ops[CANARY_AT + 1], ops[CANARY_AT + 20] = OP_MUTE, OP_CANARIES, OP_ROLLBACK, OP_CANARIES
    ops[UNMUTE_AT], ops[RECALIBRATE_AT] = OP_UNMUTE, OP_RECALIBRATE
    bundles, given, settings = {"node.n3b": to_bundle(parts)}, {"inputs": own, "ops": ops, "heard": heard}, {"mute": PEERS[0]}
    write_vectors(OUT / "node_v1", "node", given, settings, bundles, provenance(
        core=f"developed imagery core, weights disturbed by {strength} sd (canary drift {drift}/255); shadow: the developed core",
        partner="fixtures/cores.npz sound core on fixtures/sound.npz", alarm_rule=f"window 20, hold 10, 3 sd, calibrate 100 (novelty {NOVELTY_CALIBRATE})"))

    out = run_node(bundles, given, settings)
    lengths, report = out["out"][:, 0], out["report"]
    fired, flags = report[:, 4], report[:, 31]
    ticks = {name: np.flatnonzero(fired & bit).tolist() for name, bit in (("novelty", 1), ("peer deviation", 2), ("cross-modal", 4))}
    print(f"node_v1: bundle {len(bundles['node.n3b']):,} B; sent {np.sum(lengths == 138)} ports messages, "
          f"{np.sum(lengths == 24)} heartbeats, silent on {np.sum(lengths == 0)} ticks; alarms fired at ticks {ticks}", flush=True)
    # The adapted core disagrees with its peers from the start; the brighter camera (tick 200) must show in novelty,
    # the dead microphone (tick 225) in the cross-modal distance.
    assert {0, 24, 138} == set(lengths.tolist()) and all(ticks.values()) and min(ticks["novelty"]) >= FAULT_AT and min(ticks["cross-modal"]) >= MISMATCH_AT
    assert flags[0] & 8 and flags[0] & 16                     # the first tick's check catches the adapted core and rolls back
    assert not flags[CANARY_AT] & 8 and flags[CANARY_AT + 1] & 16  # on the shadow core the canaries pass
    assert flags[RECALIBRATE_AT] & 32 and not flags[RECALIBRATE_AT - 1] & 32
    stuck = np.flatnonzero(flags & 64)                                                # the still stretch repeats exactly
    assert len(stuck) and stuck.min() >= STILL[0] + 20 and stuck.max() < STILL[1]
    assert (report[:, 3] == 0).any() and (report[:, 3] == 3).any()


# --- liveness --------------------------------------------------------------------------------------------------

def liveness_set():
    rng = np.random.default_rng(2)
    links, period, start, duration = [0, 0, 0, 1], 2000, 2 ** 32 - 50_000, 160_000     # the clock wraps on the way
    events = [(t, NO_SENDER, 0) for t in range(0, duration, 1000)]
    for sender, link in enumerate(links):
        for sent in range(100 * sender, duration, period):
            dead = sender == 3 and sent > 60_000
            outage = link == 0 and 100_000 <= sent < 130_000
            if not (dead or outage or rng.random() < 0.01):
                events.append((sent + 10 + int(0.2 * period * rng.lognormal(0.0, 1.0)), sender, 20))
    events = liveness_events([((start + t) % 2 ** 32, s, p) for t, s, p in sorted(events)])
    settings = {"links": links}
    write_vectors(OUT / "liveness_v1", "liveness", {"events": events}, settings, provenance=provenance(
        simulation="heartbeats every 2 s, delay 10 ms + 0.2 x period x LogNormal(0, 1), 1% lost; sender 3 dies at 60 s; "
                   "link 0 is down from 100 to 130 s"))
    state = run_liveness({}, {"events": events}, settings)["state"]
    print(f"liveness_v1: {len(events)} events; suspected at some time {np.bitwise_or.reduce(state[:, 0]):04b}, "
          f"link alarms {np.bitwise_or.reduce(state[:, 1]):04b}", flush=True)
    assert np.bitwise_or.reduce(state[:, 0]) == 0b1111 and np.bitwise_or.reduce(state[:, 1]) == 0b0111


if __name__ == "__main__":
    images = data.images()
    slice_set(images)
    node_set(images, data.sound())
    liveness_set()
