"""Write the golden vector sets from the fixtures (fixtures/README.md), every output computed by the C runtime, n³'s
one runtime (n3e.runtime), and checked where the comments say what a set must show.

    tools/run.sh make_vectors python tools/make_vectors.py      # writes out/vectors/; copy the sets to spec/vectors/

To compare with spec/vectors, keep run.sh's 4 threads (N3_CPUS): slice_v1's readout is fitted in float, and its last
digits follow the number of threads.

  slice_v1     two imagery senders (the developed conv front) and a receiver reading the digit; then each sender's
               calibration update and the tables a receiver rebuilds from it
  view_v1      360 ticks of one imagery view (sender 4) on a device of its own, with two peers and a sound
               partner: scenes that stay and change, lost and broken messages, the peers' device heartbeats, a
               brightened camera from tick 200, the partner's microphone dead from 225, a peer muted at 250 and
               unmuted at 310, a recalibration at 340.
  resolver_v1  360 ticks of a reader (sender 24) on a device of its own, hearing what view_v1's view hears:
               reader 20 of its task announces decisions at 150-159 and appears in a heartbeat at 190, so it
               stands by until 40 ticks after; peer 2 is muted at 250 and unmuted at 310.
  liveness_v1  heartbeats of four senders on two links over a jittery link: one sender dies, one link has an outage
  conv_v1      conv's own cases: blobs, inputs and units
  leaky_bank_v1  the leaky bank's own cases, each a stream run in order from a fresh state
  graph_v2     the graph front's cases (spec/ops.md): conv_v1's and leaky_bank_v1's cases as graphs, giving the same
               units, a graph of every operation over signed values and every storage, and a robot camera's view
  view_state_v1  360 ticks of one light view (sender 4) whose front keeps a state (a leaky bank), hearing a
               stranger
  reader_v1    600 ticks of a reader (a reader that learns, sender 25) of a light view: rebased, each
               lesson of 1/sqrt(n), presses when it is wrong about "on while dim"
  device_v1    the two-lights project (tools/vector_projects/n3.toml) built on a day of 600 ticks and run through its device loop for three
               days and a tick: two light sensors, the lamp's dead (reading 0) from day 1.5 to day 2.5, presses on
               both buttons
  device_time_v1  device_v1's device and first 1,801 ticks, lived on to 3,600 with saves after the nights, skipped
               ticks within a day and across a night, and a restart from a save 50 ticks old
  device_label_v1  tools/vector_projects/labels.toml for two days and a tick: a button per class of a three-class output on a
               reader of examples, pressed for the class the light is in, and a "wrong" button and an "on" button on a
               reader of steps (decision 63)
  device_pace_v1  tools/vector_projects/pace.toml for 2,401 ticks: the lamp's sensor looked at on one tick in two, ticks skipped
               around its looks, and dead from tick 400: muted within the day by two windows of its own looks
  device_act_v1  tools/vector_projects/act.toml for 2,820 ticks: an output that acts taught, corrected and gated through the
               device loop beside a reader of examples, a restart, a dead sensor muted and taken up, and a copy on
               another unit with its reference (decisions 65, 67 and 76)
  device_frame_v1  tools/vector_projects/frame.toml for 601 ticks: one frame input (8 x 8 x 3, a moving pattern with noise)
               read by two graph views, one reading input read by a leaky bank, a reader of examples that decides
               (decision 71)
  device_large_v1  tools/vector_projects/large.toml for 121 ticks: a view of 512 units, which no radio frame carries (its message
               would be 266 bytes), beside a small light view, and a reader of steps that reads both from the
               device's memory (decision 93); short, for the board's flash
  device_outcome_v1  tools/vector_projects/outcome.toml for 1,201 ticks: a lamp of three classes that learns from what is felt two ticks
               after what it did, often busy, sometimes doing something else, told now and then what another class would have
               brought, and contradicted by two buttons; a restart, a copy and skipped ticks
  reward_v1    the reward critic's cases (spec/critics/reward.md), each from a fresh critic: declared (3 readings,
               2 acts, S = 2; each act lowers the readings it declares, the first good and the second bad, felt 0
               to 3 ticks late; two acts on a tick, counts of 2, every direction), learned (4 readings, 3 acts,
               S = 3, the own effect learned), no-readings (marks alone), widest (30 readings, S = 12, the inputs
               at their bounds), edges (2 readings, 2 acts, S = 1, learned, the bounds past the warm-up), and gaps and
               gaps-edges (learned's and edges' kinds of ticks, one in eight told of skipped ones)
"""
import datetime
import os
from dataclasses import replace
from pathlib import Path

import numpy as np

import data
from n3e.alarm import AlarmParams
from n3e.bundle import write_bundle
from n3e.calibration import publish, table_of
from n3e.bundle import read_device_bundle
from n3e.conformance import (CALL_REFERENCE, CALL_TAUGHT, NOT_ACTED, RESTART_COPY, RESTART_OWN,
                            NO_SENDER, OP_MUTE, OP_NIGHT, OP_RECALIBRATE, OP_UNMUTE, OP_WRONG, OP_TARGET, OP_SIDE,
                            OP_TAUGHT, OP_REFERENCE, OP_REFERENCE_INPUT, run_acting,
                            DAMAGED, FLAGGED, MUTED, NAMED, UNMUTED_TONIGHT, heard_messages, liveness_events, run_device, run_health,
                            run_liveness, run_view, run_reader, run_slice, slots, write_reward_vectors, write_vectors, give_outcomes)
from n3e.front import make_front, run_front, write_vectors as write_front_vectors
from n3e.graph import GRAPH
from n3e.intakes.leaky_bank import LEVEL_TOP, leaky_bank_front
from n3e.intakes.conv import ConvLayer, ConvParams, conv_front, export_view
from n3e.critics.reward import Settings as RewardSettings
from n3e import limits, ops
from n3e.message import KIND_DECISION, KIND_HEARTBEAT, SENDER_DEVICE, SENDER_VIEW, SENDER_READER, Header
from n3e.policy import ResolverPolicy
from n3e.reader import Act, Learning
from n3e.parts import ReaderParts, reader_to_bundle as reader_bundle
from n3e.rhythm import Entry, ViewCard, ReaderCard, build_decision, build_heartbeat
from n3e.view import assemble_view, build_view, view_codes, view_messages
from n3e.receiver import Receiver, SenderTable, fit_readout, pool, quantise_readout, sender_table
from n3e.parts import view_to_bundle as to_bundle
from n3e.runtime import NO_DECISION, RUNTIME

OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "vectors"
EXPERIENCE, TRAIN, DIGITS, NOISE, SENDERS, VERSION = 2000, 5000, 56, 0.1, (1, 2), 1
TICKS, PEERS, PARTNER, PAIRS = 360, (2, 3), 9, 3000
STILL, FAULT_AT, MISMATCH_AT, MUTE_AT, BRIGHTER, LOST = (110, 165), 200, 225, 250, 0.3, 0.1
UNMUTE_AT, RECALIBRATE_AT = 310, 340
VIEW_ID, VIEW_DEVICE, PEERS_DEVICE = 4, 40, 30    # the view and its device; the device hosting peers 2 and 3
TASK_READER_ID, READER_DEVICE, OTHER_READER, TASK = 24, 60, 20, 1
TASK_READER_HEARD, TASK_READER_BEAT = (150, 160), 190  # reader 20 announces at 150-159, its device beats at 190
VIEW_ALARM = AlarmParams(window=20, hold=10, k_sd=3, calibrate=100)      # the rule on a short stream
NOVELTY_CALIBRATE = 40     # novelty takes one value per ports message: fewer values in the short stream


def to_u8(x):
    return np.rint(np.clip(x, 0, 1) * 255).astype(np.uint8)


def second_camera(x_u8, rng, noise=NOISE):
    """The same scene through another camera: one pixel to the right, with sensor noise."""
    shifted = np.pad(x_u8, ((0, 0), (0, 0), (1, 0)))[:, :, :-1] / 255.0
    return to_u8(shifted + noise * rng.standard_normal(shifted.shape))


def provenance(**more):
    return {"generator": "tools/make_vectors.py", "date": datetime.date.today().isoformat(), "data": "fixtures/",
            "arithmetic": "spec/arithmetic.md draft 3", "pipeline": "int8", **more}


# --- slice ---------------------------------------------------------------------------------------------------

def edge_inputs(rng):
    checker = (255 * (np.indices((14, 14)).sum(0) % 2)).astype(np.uint8)
    return np.stack([np.zeros((14, 14), np.uint8), np.full((14, 14), 255, np.uint8), checker, 255 - checker]
                    + [rng.integers(0, 256, (14, 14)).astype(np.uint8) for _ in range(4)])


def slice_set(img):
    rng = np.random.default_rng(0)
    experience = img["digits_X"][:EXPERIENCE]
    x_train, y_train = img["digits_X"][EXPERIENCE:EXPERIENCE + TRAIN], img["digits_y"][EXPERIENCE:EXPERIENCE + TRAIN]
    view = export_view(data.imagery_core()[0], experience)
    tables = tuple(sender_table(s, 0, view.calibrations) for s in SENDERS)
    blank = Receiver(tables, np.zeros((252, 10), np.int8), np.zeros(10, np.int32))
    codes = {1: view_codes(view, x_train), 2: view_codes(view, second_camera(x_train, rng))}
    receiver = Receiver(tables, *quantise_readout(*fit_readout(pool(blank, codes), y_train, 10)))
    first = np.concatenate([img["digits_test_X"][:DIGITS], edge_inputs(rng)])
    given = {"inputs": np.stack([first, second_camera(first, rng)], 1), "present": np.ones((len(first), 2), bool)}
    given["present"][3::8, 1], given["present"][5::8, 0] = False, False
    given["present"][7::16] = False
    bundles = {"view.n3b": write_bundle(front=view.front, ports=view.ports, calibration=publish(view.calibrations)),
               "receiver.n3b": write_bundle(receiver=receiver)}
    settings = {"senders": list(SENDERS), "version": VERSION}
    write_vectors(OUT / "slice_v1", "slice", given, settings, bundles, provenance(
        front="a graph of conv (conv.md), fixtures/cores.npz imagery (developed, seed 0)", inputs="digits_test_X[:56] + 8 edge inputs",
        activation_scale="maximum over 2,000 training digits"))
    out = run_slice(bundles, given, settings, RUNTIME)
    right = out["decisions"][:DIGITS] == img["digits_test_y"][:DIGITS]
    assert all(np.array_equal(out["gain"][k], t.gain) and np.array_equal(out["offset"][k], t.offset) for k, t in enumerate(tables))
    print(f"slice_v1: {len(first)} events, view bundle {len(bundles['view.n3b']):,} B, receiver bundle "
          f"{len(bundles['receiver.n3b']):,} B, digits right {right.mean() * 100:.1f}%; calibration update "
          f"{out['calibration'][0, :, 0].tolist()} B", flush=True)


# --- view ------------------------------------------------------------------------------------------------------

def view_set(img, snd):
    rng = np.random.default_rng(1)
    held_out = snd["speakers"] == sorted(set(snd["speakers"]))[0]
    clips, clip_digit = snd["X"], snd["y"]
    images, image_digit = img["digits_X"][-PAIRS:], img["digits_y"][-PAIRS:]

    def clip_for(digits, pool_mask):
        return np.array([rng.choice(np.flatnonzero(pool_mask & (clip_digit == d))) for d in digits])
    view = export_view(data.imagery_core()[0], images[:EXPERIENCE])
    partner = export_view(data.sound_core(), clips[~held_out])
    peer_inputs = np.stack([second_camera(images[:EXPERIENCE], rng, 0.05) for _ in PEERS], 1)
    parts = assemble_view(view, images[:EXPERIENCE], VIEW_ID, SENDER_VIEW, peers=[(p, view) for p in PEERS], peer_inputs=peer_inputs,
                          partner=(PARTNER, partner, images, clips[clip_for(image_digit, ~held_out)]), alarm=VIEW_ALARM,
                          preset_peer_levels=True, front_version=2)
    parts = replace(parts, alarms=(replace(parts.alarms[0], calibrate=NOVELTY_CALIBRATE),) + parts.alarms[1:])

    scene = np.repeat(np.arange(TICKS), rng.integers(1, 7, TICKS))[:TICKS]          # each scene stays 1 to 6 ticks
    scene[STILL[0]:STILL[1]] = scene[STILL[0]]
    digits, shown = img["digits_test_y"][scene], img["digits_test_X"][scene]
    own = to_u8(shown / 255.0 + 0.02 * rng.standard_normal(shown.shape))
    own[STILL[0]:STILL[1]] = shown[STILL[0]]                                          # a perfectly still stretch
    own[FAULT_AT:] = to_u8(own[FAULT_AT:] / 255.0 + BRIGHTER)                         # the camera turns brighter
    heard = [view_messages(view, second_camera(shown, rng, 0.05), p, SENDER_VIEW) for p in PEERS]
    heard_clips = clips[clip_for(digits, held_out)]
    heard_clips[MISMATCH_AT:] = 0                                                     # the partner's microphone dies
    heard.append(view_messages(partner, heard_clips, PARTNER, SENDER_VIEW))
    beats = [b""] * TICKS                                                             # the peers' device, every 20 ticks
    for t in range(10, TICKS, 20):
        card = ViewCard(1, t + 1, t // 2, 0, 20, 32, 32, 32).pack()
        beats[t] = build_heartbeat(Header(PEERS_DEVICE, SENDER_DEVICE, t // 20, KIND_HEARTBEAT, t),
                                   [Entry(p, SENDER_VIEW, card) for p in PEERS])
    heard.append(beats)
    heard = np.stack([slots(m) for m in heard], 1)
    heard[rng.random(heard.shape[:2]) < LOST, 0] = 0                                  # lost messages
    heard[50, 0, 0] = 60                                                              # cut short
    heard[51, 0, 6] = 2                                                               # not a ports message
    heard[52, 0, 1] = 77                                                              # from a stranger
    heard[53, 1] = heard[53, 0]                                                       # the same sender twice
    ops = np.zeros(TICKS, np.uint8)
    ops[MUTE_AT], ops[UNMUTE_AT], ops[RECALIBRATE_AT] = OP_MUTE, OP_UNMUTE, OP_RECALIBRATE
    bundles, given = {"view.n3b": to_bundle(parts)}, {"inputs": own, "ops": ops, "heard": heard}
    settings = {"mute": PEERS[0], "device": VIEW_DEVICE}
    write_vectors(OUT / "view_v1", "view", given, settings, bundles, provenance(
        front="a graph of the developed imagery conv (conv.md)",
        partner="conv, fixtures/cores.npz sound front on fixtures/sound.npz", alarm_rule=f"window 20, hold 10, 3 sd, calibrate 100 (novelty {NOVELTY_CALIBRATE})"))

    out = run_view(bundles, given, settings, RUNTIME)
    lengths, report = out["out"][:, 0], out["report"]
    fired, flags = report[:, 2], report[:, 16 + 11]
    ticks = {name: np.flatnonzero(fired & bit).tolist() for name, bit in (("novelty", 1), ("peer deviation", 2), ("cross-modal", 4))}
    print(f"view_v1: bundle {len(bundles['view.n3b']):,} B; sent {np.sum(lengths == 138)} ports messages, "
          f"{np.sum(lengths == 27)} heartbeats, silent on {np.sum(lengths == 0)} ticks; alarms fired at ticks {ticks}", flush=True)
    # The brighter camera (tick 200) must show in novelty and peer deviation, the dead microphone (tick 225) in the
    # cross-modal distance.
    assert {0, 27, 138} == set(lengths.tolist()) and all(ticks.values()) and min(ticks["novelty"]) >= FAULT_AT
    assert min(ticks["peer deviation"]) >= FAULT_AT and min(ticks["cross-modal"]) >= MISMATCH_AT
    assert flags[RECALIBRATE_AT] & 32 and not flags[RECALIBRATE_AT - 1] & 32
    stuck = np.flatnonzero(flags & 64)                                                # the still stretch repeats exactly
    assert len(stuck) and stuck.min() >= STILL[0] + 20 and stuck.max() < STILL[1]
    assert (report[:, 1] == 0).any() and (report[:, 1] == 3).any()
    resolver_set(parts, heard, ops, rng)


def resolver_set(view_parts, view_heard, view_ops, rng):
    """A reader listening to whom view_v1's view listens to, with a random 10-class readout over their groups."""
    readout = rng.integers(-60, 61, (view_parts.peers.weights.shape[0], 10)).astype(np.int8)
    receiver = replace(view_parts.peers, weights=readout, bias=np.zeros(10, np.int32))
    parts = ReaderParts(receiver, ResolverPolicy(TASK_READER_ID, TASK, 20, 20))
    other = [b""] * TICKS                                                             # reader 20, a lower id of the task
    for t in range(*TASK_READER_HEARD):
        card = ReaderCard(TASK, 3, 1, 3, t + 1, t - TASK_READER_HEARD[0] + 1, 20)
        other[t] = build_decision(Header(OTHER_READER, SENDER_READER, t, KIND_DECISION, t), card)
    card = ReaderCard(TASK, 3, 0, 3, TASK_READER_BEAT + 1, 10, 20).pack()
    other[TASK_READER_BEAT] = build_heartbeat(Header(PEERS_DEVICE + 1, SENDER_DEVICE, 0, KIND_HEARTBEAT, TASK_READER_BEAT),
                                           [Entry(OTHER_READER, SENDER_READER, card)])
    heard, other = view_heard.copy(), slots(other)
    heard[:, 3] = np.where((other[:, 0] > 0)[:, None], other, view_heard[:, 3])    # else the peers' device heartbeats
    ops = np.where(np.isin(view_ops, (OP_MUTE, OP_UNMUTE)), view_ops, 0).astype(np.uint8)
    bundles, given = {"resolver.n3b": reader_bundle(parts)}, {"ops": ops, "heard": heard}
    settings = {"mute": PEERS[0], "device": READER_DEVICE}
    write_vectors(OUT / "resolver_v1", "resolver", given, settings, bundles, provenance(
        readout="random int8, 10 classes, seed of view_v1's generator", heard="view_v1's heard slots; slot 3: reader 20"))
    out = run_reader(bundles, given, settings, RUNTIME)
    lengths, report = out["out"][:, 0], out["report"]
    decision, role, used = report[:, 0], report[:, 1], report[:, 2]
    standby = np.flatnonzero(role == 0)
    print(f"resolver_v1: bundle {len(bundles['resolver.n3b']):,} B; {np.sum(lengths == 24)} decisions, "
          f"{np.sum(lengths == 27)} heartbeats; on standby at ticks {standby.min()}-{standby.max()}", flush=True)
    assert (role[:TASK_READER_HEARD[0]] == 1).all() and (role[TASK_READER_HEARD[0]:TASK_READER_BEAT + 41] == 0).all()
    assert (role[TASK_READER_BEAT + 41:] == 1).all() and len(standby) == TASK_READER_BEAT + 41 - TASK_READER_HEARD[0]
    assert (used[MUTE_AT:UNMUTE_AT] <= 2).all() and (used[UNMUTE_AT:UNMUTE_AT + 5] == 3).any()
    assert {0, 24, 27} == set(lengths.tolist()) and (decision != 255).all()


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
    state = run_liveness({}, {"events": events}, settings, RUNTIME)["state"]
    print(f"liveness_v1: {len(events)} events; suspected at some time {np.bitwise_or.reduce(state[:, 0]):04b}, "
          f"link alarms {np.bitwise_or.reduce(state[:, 1]):04b}", flush=True)
    assert np.bitwise_or.reduce(state[:, 0]) == 0b1111 and np.bitwise_or.reduce(state[:, 1]) == 0b0111


# --- conv's own vectors (spec/front.md, 5) --------------------------------------------------------------------------

def three_layer_front(rng):
    """Shapes the trained fronts do not have: three input channels, 3 x 1 and 1 x 1 kernels, and a third layer.
    The units do not depend on the scales, which only say the real value of one unit."""
    def layer(ci, co, kernel, pool):
        return ConvLayer(weights=rng.integers(-127, 128, (co,) + kernel + (ci,)).astype(np.int8),
                         bias=rng.integers(-3000, 3000, co).astype(np.int32),
                         multiplier=rng.integers(2 ** 30, 2 ** 31, co).astype(np.int32),
                         shift=rng.integers(-10, -7, co).astype(np.int8), pool=pool)
    params = ConvParams((9, 7, 3), (layer(3, 4, (3, 1), True), layer(4, 5, (1, 1), False), layer(5, 2, (3, 3), True)))
    return conv_front(params, (1.0, 1.0, 1.0))[0]


def conv_set(img, snd):
    rng = np.random.default_rng(3)
    imagery = export_view(data.imagery_core()[0], img["digits_X"][:EXPERIENCE]).front
    sound = export_view(data.sound_core(), snd["X"]).front
    cases = {"imagery": (imagery, np.concatenate([img["digits_test_X"][:12], edge_inputs(rng)])),
             "sound": (sound, snd["X"][:8]),
             "three-layers": (three_layer_front(rng), rng.integers(0, 256, (8, 9, 7, 3)).astype(np.uint8))}
    write_front_vectors(OUT / "conv_v1", cases)
    for name, (front, inputs) in cases.items():
        units = np.hstack(run_front(front, inputs))
        assert units.any() and len(np.unique(units)) > 10, name                   # neither dead nor constant
    print(f"conv_v1: {', '.join(f'{n} ({len(x)} inputs)' for n, (_, x) in cases.items())}", flush=True)
    return cases


# --- a front that keeps a state (front.md, 6) ---------------------------------------------------------------------

PROBE_BANK = ((1, 4, 6, 8, 10, 12, 14, 15), (6, 10))        # the board's light (spec/fronts/leaky-bank.md, 3)
STATE_SHIFTS, SLOW_SHIFTS = ((1, 3, 5, 7), (4,)), ((2, 4, 6, 8), (5,))


def light(n, rng):
    """A light sensor's bytes (n, 1, 1): levels held 20 to 120 ticks, reached by a switch or a slow change of 10 to
    60 ticks, a fifth of them flickering; noise of 2 steps."""
    out, level = [], 40.0
    while len(out) < n:
        target = rng.uniform(10, 230)
        out.extend(np.linspace(level, target, (1 if rng.random() < 0.5 else int(rng.integers(10, 60))) + 1)[1:])
        hold = np.full(int(rng.integers(20, 120)), target)
        out.extend(hold + 25 * (np.arange(len(hold)) % 2) if rng.random() < 0.2 else hold)
        level = target
    return np.clip(np.rint(np.asarray(out[:n]) + 2 * rng.standard_normal(n)), 0, 255).astype(np.uint8).reshape(n, 1, 1)


def leaky_bank_set():
    rng = np.random.default_rng(4)
    widest = ([int(v) for v in rng.integers(0, 16, 16)], [int(v) for v in rng.integers(0, 16, 4)])
    extremes = np.repeat(np.array([255, 0, 255, 0, 128], np.uint8), [8, 24, 16, 4, 12])   # shift 15: the slowest in Q8
    cases = {"probe": (PROBE_BANK, light(800, rng)),
             "two-means": (((0, 15),), extremes.reshape(-1, 1, 1)),
             "widest": (widest, rng.integers(0, 256, (300, 1, 1)).astype(np.uint8))}
    cases = {name: (leaky_bank_front(*shifts)[0], x) for name, (shifts, x) in cases.items()}
    write_front_vectors(OUT / "leaky_bank_v1", cases)
    for name, (front, inputs) in cases.items():
        units = np.hstack(run_front(front, inputs))
        assert units.any() and len(np.unique(units)) > 10, name
    assert np.hstack(run_front(*cases["two-means"])).max() == LEVEL_TOP       # the largest value is reached
    print(f"leaky_bank_v1: {', '.join(f'{n} ({len(x)} inputs)' for n, (_, x) in cases.items())}", flush=True)
    return cases


# --- the graph front's vectors (spec/ops.md) -----------------------------------------------------------------------

def every_operation(rng):
    """A graph of every operation, with signed values and every storage: a stream's difference from its own mean
    (i16), scaled (i32), its distance from a mean of itself starting at zero (u16), pooled and summed signed,
    a convolution of the distance, an average pooled mean, a delayed mean and a two-tap resample."""
    def build(x):
        d = ops.sub(x, ops.leaky(x, 2))
        far = ops.absdiff(d, ops.leaky(d, 3, start="zero"))
        weights = rng.integers(-127, 128, (3, 3, 3, 2)).astype(np.int8)
        c = ops.conv2d(far, weights, rng.integers(-4000, 4000, 3), rng.integers(2 ** 30, 2 ** 31, 3),
                       rng.integers(-12, -9, 3), unit=0.5)
        e = 3 * 4 * 2
        index = np.zeros((e, 2), np.uint32)
        for t in range(e):
            index[t] = (t, (t + 1) % e)
        r = ops.resample(d, (3, 4, 2), index, np.ones((e, 2), np.int16), 1)
        a = ops.avgpool2(d)
        small = ops.avgpool2(d)
        delayed = ops.delay(small)
        summary = ops.concat(ops.positive(ops.sum_space(d)), ops.positive(ops.maxpool2(d)), ops.sum_space(c),
                             ops.positive(r), ops.positive(a), ops.positive(delayed))
        return {"summary": summary, "scaled": ops.positive(ops.scale(d, 12)), "conv": c,
                "signed": ops.positive(ops.sub(ops.maxpool2(far), ops.maxpool2(ops.scale(d, 0))))}
    traced = ops.trace(build, (3, 4, 2))                                         # an odd height: maxpool2 drops a row
    assert {v.storage for v in (traced.graph.layout())} >= {"u8", "i16", "u16", "i32"}, "every storage but i8"
    return make_front(GRAPH, traced.graph)


def _luma_index_weight():
    index = np.zeros((28 * 28, 3), np.uint32)
    weight = np.tile(np.array([[77, 150, 29]], np.int16), (28 * 28, 1))
    for y in range(28):
        for x in range(28):
            e = y * 28 + x
            base = (y * 28 + x) * 3
            index[e] = (base, base + 1, base + 2)
    return index, weight


def _logpolar_index_weight():
    out = 14
    index = np.zeros((out * out, 4), np.uint32)
    weight = np.zeros((out * out, 4), np.int16)
    for oy in range(out):
        for ox in range(out):
            e = oy * out + ox
            r = ((oy - 6.5) ** 2 + (ox - 6.5) ** 2) ** 0.5 / (6.5 * 2 ** 0.5)
            scale = 0.5 + 0.5 * r
            sy = 6.5 + (oy - 6.5) * scale
            sx = 6.5 + (ox - 6.5) * scale
            y0 = int(np.clip(np.floor(sy), 0, 12))
            x0 = int(np.clip(np.floor(sx), 0, 12))
            fy = float(np.clip(sy - y0, 0, 1))
            fx = float(np.clip(sx - x0, 0, 1))
            taps = [((y0, x0), (1 - fy) * (1 - fx)), ((y0, x0 + 1), (1 - fy) * fx),
                    ((y0 + 1, x0), fy * (1 - fx)), ((y0 + 1, x0 + 1), fy * fx)]
            for k, ((iy, ix), frac) in enumerate(taps):
                index[e, k] = iy * out + ix
                weight[e, k] = int(round(frac * 256))
            weight[e] = np.clip(weight[e], -32768, 32767)
    return index, weight


def camera_views(rng):
    """A robot camera view: luma by resample, pooled, a frame difference, a log-polar fovea, two convolutions and
    a 1 x 1 convolution to 16 units."""
    def build(x):
        li, lw = _luma_index_weight()
        luma = ops.resample(x, (28, 28, 1), li, lw, 8)
        pooled = ops.avgpool2(luma)
        small = ops.avgpool2(pooled)
        delayed = ops.delay(small)
        diff = ops.sub(small, delayed)
        pi, pw = _logpolar_index_weight()
        fovea = ops.resample(pooled, (14, 14, 1), pi, pw, 8)
        w1 = rng.integers(-20, 21, (4, 3, 3, 1)).astype(np.int8)
        c1 = ops.conv2d(fovea, w1, np.zeros(4, np.int32), np.full(4, 2 ** 30, np.int32),
                        np.full(4, -8, np.int8), unit=1.0)
        p1 = ops.maxpool2(c1)
        w2 = rng.integers(-20, 21, (2, 3, 3, 4)).astype(np.int8)
        c2 = ops.conv2d(p1, w2, np.zeros(2, np.int32), np.full(2, 2 ** 30, np.int32),
                        np.full(2, -8, np.int8), unit=1.0)
        summed = ops.sum_space(c2)
        diff_sum = ops.sum_space(diff)
        cat = ops.concat(summed, ops.positive(diff_sum))
        w3 = rng.integers(-10, 11, (16, 1, 1, 3)).astype(np.int8)
        out = ops.conv2d(cat, w3, np.zeros(16, np.int32), np.full(16, 2 ** 30, np.int32),
                         np.zeros(16, np.int8), unit=1.0)
        return {"out": out}
    traced = ops.trace(build, (28, 28, 3))
    front = make_front(GRAPH, traced.graph)
    return front


def camera_views_inputs(rng, steps=40):
    frames = np.zeros((steps, 28, 28, 3), np.uint8)
    for t in range(steps):
        yy, xx = 8 + t % 12, 8 + (t * 3) % 12
        img = np.zeros((28, 28, 3), np.uint8)
        img[yy:yy + 8, xx:xx + 8, 0] = 200
        img[yy:yy + 8, xx:xx + 8, 1] = 150
        img[yy:yy + 8, xx:xx + 8, 2] = 100
        frames[t] = np.clip(img.astype(int) + rng.integers(0, 16, img.shape), 0, 255)
    return frames


def graph_set(conv_cases, bank_cases):
    """conv_cases and bank_cases hold graph fronts already; the set keeps them under their graph names."""
    rng = np.random.default_rng(5)
    cases = {}
    for name, (front, x) in conv_cases.items():
        cases[f"conv-{name}"] = (front, x)
    for name, (front, x) in bank_cases.items():
        cases[f"leaky-bank-{name}"] = (front, x)
    signed = rng.integers(0, 256, (60, 3, 4, 2)).astype(np.uint8)
    signed[:6], signed[6:12] = 255, 0                                              # the ranges' ends
    cases["every-operation"] = (every_operation(rng), signed)
    cases["camera-views"] = (camera_views(rng), camera_views_inputs(rng))
    write_front_vectors(OUT / "graph_v2", cases)
    units = np.hstack(run_front(*cases["every-operation"]))
    assert units.any() and len(np.unique(units)) > 50
    views_units = np.hstack(run_front(*cases["camera-views"]))
    assert views_units.shape == (40, 16) and views_units.any()
    print(f"graph_v2: {', '.join(f'{n} ({len(x)} inputs)' for n, (_, x) in cases.items())}", flush=True)


def view_state_set():
    rng = np.random.default_rng(5)
    bank, segments = leaky_bank_front(*STATE_SHIFTS)
    experience = light(EXPERIENCE, rng)
    view = build_view(bank, segments, experience)
    parts = assemble_view(view, experience, VIEW_ID, SENDER_VIEW, alarm=VIEW_ALARM, front_version=2)
    parts = replace(parts, alarms=(replace(parts.alarms[0], calibrate=NOVELTY_CALIBRATE),) + parts.alarms[1:])
    inputs = light(TICKS, rng)
    stranger = view_messages(view, inputs, 77, SENDER_VIEW)                          # a view it does not listen to
    heard = slots([m if t % 7 == 3 else b"" for t, m in enumerate(stranger)])[:, None]
    bundles, given = {"view.n3b": to_bundle(parts)}, {"inputs": inputs, "ops": np.zeros(TICKS, np.uint8), "heard": heard}
    settings = {"mute": 77, "device": VIEW_DEVICE}
    write_vectors(OUT / "view_state_v1", "view", given, settings, bundles, provenance(
        data="procedural (tools/make_vectors.py, light)",
        front=f"a graph of the leaky bank (leaky-bank.md), shifts {STATE_SHIFTS[0]}, jitter {STATE_SHIFTS[1]}",
        alarm_rule=f"window 20, hold 10, 3 sd, calibrate 100 (novelty {NOVELTY_CALIBRATE})"))

    report = run_view(bundles, given, settings, RUNTIME)["report"]
    sent = report[:, 0]
    print(f"view_state_v1: bundle {len(bundles['view.n3b']):,} B; sent {int((sent != 0).sum())} ports messages in "
          f"{TICKS} ticks", flush=True)
    assert 0 < (sent != 0).sum() < TICKS // 2                                     # on the light's changes, not every tick


# --- a reader that learns from corrections, by steps (arithmetic.md, 16e) ----------------------------------------

READER_ID, READER_SHIFT, READER_PRESS, READER_DIM, READER_TICKS = 25, 8, 0.2, 100, 600
ONE_DEVICE_THETA = 0.0     # as a project of one device builds its views: every change is sent, so out is all a reader hears


def reader_set():
    rng = np.random.default_rng(7)
    bank, segments = leaky_bank_front(*STATE_SHIFTS)
    experience = light(EXPERIENCE, rng)
    view = build_view(bank, segments, experience)
    view_parts = assemble_view(view, experience, VIEW_ID, SENDER_VIEW, theta=ONE_DEVICE_THETA, alarm=VIEW_ALARM)
    inputs = light(READER_TICKS, rng)
    table = SenderTable(VIEW_ID, 0, *table_of(view_parts.calibration))
    units = len(table.gain)
    parts = ReaderParts(Receiver((table,), np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                          ResolverPolicy(READER_ID, TASK, 20, 20), Learning(READER_SHIFT))
    # The view and its reader on one device, as a project hosts them. The user wants the LED on while the light is dim
    # and presses, with a chance a tick, when it is wrong; the set gives the reader what it heard there (the view's
    # message of the tick, the device's heartbeat of the tick before) and the presses as ops.
    wish, reader = (inputs[:, 0, 0] < READER_DIM).astype(int), RUNTIME.reader(reader_bundle(parts))
    device = RUNTIME.Device(VIEW_DEVICE, views=[RUNTIME.view(to_bundle(view_parts))], readers=[reader])
    ops, messages, beats, decided = np.zeros(READER_TICKS, np.uint8), [], [b""], []
    for t, x in enumerate(inputs):
        if t and reader.decision not in (255, wish[t - 1]) and rng.random() < READER_PRESS:
            ops[t] = OP_WRONG
            reader.wrong()
        tick = device.step({VIEW_ID: x})
        messages.append(tick.views[VIEW_ID].out)
        beats.append(b"".join(tick.heartbeats))
        decided.append(reader.decision)
    heard = np.stack([slots(messages), slots(beats[:-1])], 1)
    bundles, given = {"resolver.n3b": reader_bundle(parts)}, {"ops": ops, "heard": heard}
    settings = {"mute": VIEW_ID, "device": READER_DEVICE}
    write_vectors(OUT / "reader_v1", "resolver", given, settings, bundles, provenance(
        data="procedural (tools/make_vectors.py, light)",
        reader=f"rebase shift {READER_SHIFT}, from an empty readout; presses (op 4) when wrong "
               f"about 'on while dim' (below {READER_DIM}), with a chance of {READER_PRESS} a tick",
        view="a graph of the leaky-bank light view (view_state_v1's bank), theta 0, on the reader's device 40: its ports "
             "messages in slot 0, the device's heartbeat of the tick before in slot 1"))
    decision = run_reader(bundles, given, settings, RUNTIME)["report"][:, 0]
    assert decision.tolist() == decided                       # the replay hears what the reader heard on its device
    right, first, third = decision == wish, int(np.argmax(ops == OP_WRONG)), READER_TICKS // 3
    print(f"reader_v1: bundle {len(bundles['resolver.n3b']):,} B; {int((ops == OP_WRONG).sum())} presses, the first at "
          f"tick {first}; right on {right[-third:].mean():.0%} of the last third", flush=True)
    # It starts empty, reading "off" until a press, and ends following the wish.
    assert first > 0 and not decision[:first].any() and 255 not in decided and right[-third:].mean() > 0.9


# --- a reader that learns from examples, refitted from the statistics it keeps (arithmetic.md, 16f) ---------------

EXAMPLES_NIGHTS, EXAMPLES_MUTE, EXAMPLES_UNMUTE, SECOND_VIEW = (150, 300, 450), 220, 400, 5


def examples_set():
    """The two-lights board's shape: two light sensors, each read by a leaky-bank view on device 40 (senders 4 and 5), and a
    reader of examples of both (two groups). The user wants the LED on while the first sensor's light is dim and presses
    as in reader_v1; the second sensor's view is muted from EXAMPLES_MUTE to EXAMPLES_UNMUTE (decision 38: the reader
    refits without it, then with it), and a night comes at EXAMPLES_NIGHTS."""
    rng = np.random.default_rng(11)
    bank, segments = leaky_bank_front(*STATE_SHIFTS)
    experience = light(EXPERIENCE, rng)
    view = build_view(bank, segments, experience)
    views = [assemble_view(view, experience, sender, SENDER_VIEW, theta=ONE_DEVICE_THETA, alarm=VIEW_ALARM)
             for sender in (VIEW_ID, SECOND_VIEW)]
    first = light(READER_TICKS, rng)
    second = np.clip(first + rng.normal(0, 6, first.shape), 0, 255).astype(first.dtype)   # the same room, its own noise
    tables = tuple(SenderTable(n.policy.sender_id, g, *table_of(n.calibration)) for g, n in enumerate(views))
    units = sum(len(t.gain) for t in tables)
    parts = ReaderParts(Receiver(tables, np.zeros((units, 2), np.int8), np.zeros(2, np.int32)),
                          ResolverPolicy(READER_ID, TASK, 20, 20), Learning.examples(READER_SHIFT))
    wish, reader = (first[:, 0, 0] < READER_DIM).astype(int), RUNTIME.reader(reader_bundle(parts))
    device = RUNTIME.Device(VIEW_DEVICE, views=[RUNTIME.view(to_bundle(n)) for n in views], readers=[reader])
    ops, messages, beats, decided = np.zeros(READER_TICKS, np.uint8), [], [b""], []
    for t in range(READER_TICKS):
        if t in EXAMPLES_NIGHTS:
            ops[t] = OP_NIGHT
            reader.night()
        elif t == EXAMPLES_MUTE:
            ops[t] = OP_MUTE
            reader.mute(SECOND_VIEW)
        elif t == EXAMPLES_UNMUTE:
            ops[t] = OP_UNMUTE
            reader.unmute(SECOND_VIEW)
        elif t and reader.decision not in (255, wish[t - 1]) and rng.random() < READER_PRESS:
            ops[t] = OP_WRONG
            reader.wrong()
        tick = device.step({VIEW_ID: first[t], SECOND_VIEW: second[t]})
        messages.append([tick.views[VIEW_ID].out, tick.views[SECOND_VIEW].out])
        beats.append(b"".join(tick.heartbeats))
        decided.append(reader.decision)
    heard = np.stack([slots([m[0] for m in messages]), slots([m[1] for m in messages]), slots(beats[:-1])], 1)
    bundles, given = {"resolver.n3b": reader_bundle(parts)}, {"ops": ops, "heard": heard}
    settings = {"mute": SECOND_VIEW, "device": READER_DEVICE}
    write_vectors(OUT / "reader_examples_v1", "examples", given, settings, bundles, provenance(
        data="procedural (tools/make_vectors.py, light)",
        reader=f"from examples (arithmetic.md 16f), of two views, rebase shift {READER_SHIFT}, from an empty readout; presses "
               f"(op 4) when wrong about 'on while the first light is dim' (below {READER_DIM}), with a chance of "
               f"{READER_PRESS} a tick; the second view muted (op 1) at {EXAMPLES_MUTE} and unmuted (op 3) at "
               f"{EXAMPLES_UNMUTE}; nights (op 5) at {list(EXAMPLES_NIGHTS)}",
        view="two graphs of the leaky-bank light view (view_state_v1's bank; theta 0; senders 4 and 5, one light each, the "
             "second the first's with its own noise) on the reader's device 40: their ports messages in slots 0 and 1, "
             "the device's heartbeat of the tick before in slot 2"))
    replay = run_reader(bundles, given, settings, RUNTIME)
    decision, readout = replay["report"][:, 0], replay["readout"]
    assert decision.tolist() == decided
    second_weights = readout[:, units // 2 * 2:units * 2]                       # rows of the second group, both classes
    taken_up = not second_weights[EXAMPLES_NIGHTS[1]].any()                      # the night while muted
    back = second_weights[EXAMPLES_NIGHTS[2]].any()                              # the night after the unmute
    right, presses = decision == wish, int((ops == OP_WRONG).sum())
    third = READER_TICKS // 3
    print(f"reader_examples_v1: bundle {len(bundles['resolver.n3b']):,} B; {presses} presses, the first at tick "
          f"{int(np.argmax(ops == OP_WRONG))}; right on {right[-third:].mean():.0%} of the last third; the muted "
          f"view's weights 0 after the night while muted: {taken_up}, back after the unmute: {back}", flush=True)
    assert 0 < presses and taken_up and back and right[-third:].mean() >= 0.8


# --- a reader that acts (arithmetic.md, 16l) ------------------------------------------------------------------------

ACT_ID, ACT_SHIFT, ACT_STEP, ACT_TICKS, ACT_TEACH = 26, 6, 128, 640, 200       # 640 ticks: the board's partition
ACT_DIM, ACT_MUTE, ACT_UNMUTE, ACT_REFERENCE, ACT_REFERENCE_INPUT = (330, 430), 460, 540, 580, 610
ACT = Act(-1000, 1000, 0, 120, 40)


def act_set():
    """Two light views (senders 4 and 5, the leaky-bank light view, each its own light) and a reader that acts on
    their difference, as a robot steers by two cameras round a track: each light repeats a lap of 2^ACT_SHIFT ticks
    (the gate's window, as a simulated robot's is a lap) with fresh noise. A person drives for ACT_TEACH ticks (a target every tick), the
    device is taught, then acts: a correction (a target) now and then where it is far off, a side where it is off;
    both lights dimmed by half over ACT_DIM while the wish is the undimmed scene's (the gate's case); the second view
    muted and unmuted; a reference at ACT_REFERENCE, and at ACT_REFERENCE_INPUT one at the second view's input alone."""
    rng = np.random.default_rng(16)
    bank, segments = leaky_bank_front(*STATE_SHIFTS)
    experience = light(EXPERIENCE, rng)
    view = build_view(bank, segments, experience)
    views = [assemble_view(view, experience, sender, SENDER_VIEW, theta=ONE_DEVICE_THETA, alarm=VIEW_ALARM)
             for sender in (VIEW_ID, SECOND_VIEW)]
    lap = 1 << ACT_SHIFT
    scenes = [np.resize(light(lap, rng)[:, 0, 0].astype(float), ACT_TICKS) + 3 * rng.standard_normal(ACT_TICKS)
              for _ in views]
    wish = np.clip(np.rint(4 * (scenes[0] - scenes[1])), ACT.low, ACT.high).astype(int)
    dim = np.where((np.arange(ACT_TICKS) >= ACT_DIM[0]) & (np.arange(ACT_TICKS) < ACT_DIM[1]), 0.5, 1.0)
    seen = [np.clip(np.rint(s * dim), 0, 255).astype(np.uint8).reshape(-1, 1, 1) for s in scenes]
    tables = tuple(SenderTable(n.policy.sender_id, g, *table_of(n.calibration)) for g, n in enumerate(views))
    units = sum(len(t.gain) for t in tables)
    parts = ReaderParts(Receiver(tables, np.zeros((units, 1), np.int8), np.zeros(1, np.int32)),
                        ResolverPolicy(ACT_ID, TASK, 20, 20), Learning.acts(ACT_SHIFT, ACT_STEP), ACT)
    reader = RUNTIME.reader(reader_bundle(parts))
    device = RUNTIME.Device(VIEW_DEVICE, views=[RUNTIME.view(to_bundle(n)) for n in views], readers=[reader])
    ops, values, messages, beats, acted = np.zeros(ACT_TICKS, np.uint8), np.zeros(ACT_TICKS, np.int32), [], [b""], []
    for t in range(ACT_TICKS):
        last = acted[-1] if acted else ACT.safe
        if t and t < ACT_TEACH:
            ops[t], values[t] = OP_TARGET, wish[t - 1]
        elif t == ACT_TEACH:
            ops[t] = OP_TAUGHT
        elif t in (ACT_MUTE, ACT_UNMUTE):
            ops[t] = OP_MUTE if t == ACT_MUTE else OP_UNMUTE
        elif t == ACT_REFERENCE:
            ops[t] = OP_REFERENCE
        elif t == ACT_REFERENCE_INPUT:
            ops[t], values[t] = OP_REFERENCE_INPUT, 1
        elif t > ACT_TEACH and abs(last - wish[t - 1]) > 200 and rng.random() < 0.15:
            ops[t], values[t] = OP_TARGET, wish[t - 1]
        elif t > ACT_TEACH and abs(last - wish[t - 1]) > 80 and rng.random() < 0.3:
            ops[t], values[t] = OP_SIDE, 1 if last > wish[t - 1] else -1
        {OP_TARGET: reader.target, OP_SIDE: reader.side, OP_TAUGHT: lambda v: reader.taught(),
         OP_REFERENCE: lambda v: reader.reference(), OP_REFERENCE_INPUT: reader.reference,
         OP_MUTE: lambda v: reader.mute(SECOND_VIEW),
         OP_UNMUTE: lambda v: reader.unmute(SECOND_VIEW)}.get(int(ops[t]), lambda v: None)(int(values[t]))
        tick = device.step({VIEW_ID: seen[0][t], SECOND_VIEW: seen[1][t]})
        messages.append([tick.views[VIEW_ID].out, tick.views[SECOND_VIEW].out])
        beats.append(b"".join(tick.heartbeats))
        acted.append(tick.readers[ACT_ID].acting.value)
    heard = np.stack([slots([m[0] for m in messages]), slots([m[1] for m in messages]), slots(beats[:-1])], 1)
    bundles, given = {"resolver.n3b": reader_bundle(parts)}, {"ops": ops, "values": values, "heard": heard}
    settings = {"mute": SECOND_VIEW, "device": READER_DEVICE}
    write_vectors(OUT / "act_v1", "acting", given, settings, bundles, provenance(
        data="procedural (tools/make_vectors.py, light)",
        reader=f"acts (arithmetic.md 16l) on two views, the gate's shift {ACT_SHIFT}, a target's step {ACT_STEP}, "
               f"range {ACT.low} to {ACT.high}, safe {ACT.safe}, slew {ACT.slew}, side step {ACT.side_step}; taught "
               f"(op 8) at {ACT_TEACH} after a target (op 6) every tick, then targets where off by 200 and sides "
               f"(op 7) where off by 80; both lights at half over {list(ACT_DIM)}; the second view muted (op 1) at "
               f"{ACT_MUTE} and unmuted (op 3) at {ACT_UNMUTE}; a reference (op 9) at {ACT_REFERENCE}, its look "
               f"{1 << (ACT_SHIFT - 2)} ticks, and one at the second view's input alone (op 10, its group) at "
               f"{ACT_REFERENCE_INPUT}",
        view="two graphs of the leaky-bank light view (view_state_v1's bank; theta 0; senders 4 and 5, each its own light) on "
             "the reader's device 40: their ports messages in slots 0 and 1, the device's heartbeat of the tick before "
             "in slot 2"))
    replay = run_acting(bundles, given, settings, RUNTIME)
    value = np.frombuffer(replay["acting"].tobytes(), "<i4,u1,u1,u1,u1")
    values_run, phase, gate = value["f0"], value["f1"], value["f2"]
    assert values_run.tolist() == acted
    error = np.abs(values_run - wish)
    calm = slice(ACT_TEACH + 1, ACT_DIM[0])
    baseline = np.abs(wish[calm] - wish[:ACT_TEACH].mean()).mean()
    group1 = replay["readout"][:, units // 2:units]
    print(f"act_v1: bundle {len(bundles['resolver.n3b']):,} B; {int((ops == OP_TARGET).sum())} targets, "
          f"{int((ops == OP_SIDE).sum())} sides; calm error {error[calm].mean():.0f} (a constant's {baseline:.0f}); dim "
          f"{error[ACT_DIM[0]:ACT_DIM[1]].mean():.0f}, the gate open on {gate[ACT_DIM[0]:ACT_DIM[1]].mean():.0%} of dim "
          f"ticks and {gate[calm].mean():.0%} of calm; the muted view's weights 0: "
          f"{not group1[ACT_MUTE].any()}, back: {group1[ACT_UNMUTE].any()}", flush=True)
    assert phase[ACT_TEACH - 1] == 0 and phase[ACT_TEACH] == 1 and error[calm].mean() < baseline
    assert gate[ACT_DIM[0]:ACT_DIM[1]].any() and not gate[calm].any()
    assert not group1[ACT_MUTE].any() and group1[ACT_UNMUTE].any()


# --- health on the device (arithmetic.md, 16g) ----------------------------------------------------------------------

HEALTH_DAY, HEALTH_COMMISSIONING = 600, 2
HEALTH_VIEWS = [(4, 0, "quick"), (5, 0, "slow"), (6, 1, "quick"), (7, 1, "slow")]   # sender, input (sensor), bank
HEALTH_DEAD = {2: (1,), 3: (0, 1), 4: (0, 1)}                                          # day -> the inputs stuck
HEALTH_DAYS, HEALTH_SHORT = 8, 7                                                     # the last day: half as long


def health_set():
    """The two-lights board: two light sensors, each read by a quicker and a slower leaky-bank view. Two nights of
    commissioning; the second sensor sticks on day 2 (named and muted) and the first on days 3 and 4 too (its slower
    means still settle on its first day; named the second night, not muted: nobody would be heard); then two good days
    hear the second again, and a half day scores nothing."""
    rng = np.random.default_rng(12)
    experience = light(EXPERIENCE, rng)
    banks = {"quick": STATE_SHIFTS, "slow": SLOW_SHIFTS}
    built = {name: build_view(*leaky_bank_front(*shifts), experience)
             for name, shifts in banks.items()}
    views = [RUNTIME.view(to_bundle(assemble_view(built[bank], experience, sender, SENDER_VIEW,
                                                  alarm=VIEW_ALARM))) for sender, _, bank in HEALTH_VIEWS]
    units = max(n.units for n in views)
    ops, codes = [], []
    for day in range(HEALTH_DAYS):
        ticks = HEALTH_DAY // 2 if day == HEALTH_SHORT else HEALTH_DAY
        sensors = [light(ticks, rng) for _ in range(2)]
        for t in range(ticks):
            row = np.zeros((len(views), units), np.int64)
            for k, (view, (_, source, _)) in enumerate(zip(views, HEALTH_VIEWS)):
                frame = np.full((1, 1), 128, np.uint8) if source in HEALTH_DEAD.get(day, ()) else sensors[source][t]
                view.sense(frame)
                row[k, :view.units] = view.code
                view.listen()
                view.finish()
            ops.append(0)
            codes.append(row)
        ops.append(OP_NIGHT)
        codes.append(np.zeros((len(views), units), np.int64))
    given = {"ops": np.array(ops, np.uint8), "codes": np.array(codes)}
    settings = {"views": [[s, source, n.units] for (s, source, _), n in zip(HEALTH_VIEWS, views)],
                "day_ticks": HEALTH_DAY, "commissioning_nights": HEALTH_COMMISSIONING, "mute": 1}
    write_vectors(OUT / "health_v1", "health", given, settings, provenance=provenance(
        data="procedural (tools/make_vectors.py, light)",
        health=f"arithmetic.md 16g on a day of {HEALTH_DAY} ticks, {HEALTH_COMMISSIONING} nights of commissioning",
        view=f"four leaky-bank graph views (senders 4-7; 4 and 6 view_state_v1's bank, 5 and 7 a slower one, "
             f"shifts {SLOW_SHIFTS[0]}), two to a sensor (inputs 0 and 1); a stuck sensor reads 128: {HEALTH_DEAD}; day "
             f"{HEALTH_SHORT} is {HEALTH_DAY // 2} ticks"))
    report = run_health({}, given, settings, RUNTIME)["report"]
    flags = report[..., 5]
    named = [sorted({source for (_, source, _), f in zip(HEALTH_VIEWS, night) if f & NAMED}) for night in flags]
    muted = [[s for (s, _, _), f in zip(HEALTH_VIEWS, night) if f & MUTED] for night in flags]
    redundant = int((((flags & FLAGGED) > 0) & ((flags & DAMAGED) == 0)).sum())
    print(f"health_v1: {len(ops)} events; named {named}; muted {muted}; flagged without damage {redundant}", flush=True)
    assert named == [[], [], [1], [], [0], [], [], []] and muted[4] == [6, 7]
    assert muted[5] == [6, 7] and muted[6] == [] and (report[HEALTH_SHORT, :, 0] == -1).all()


HEALTH_DAY_TICKS, HEALTH_DAY_COMMISSION = 1000, 1
HEALTH_DAY_VIEWS = [(4, 0, 8), (5, 0, 8), (6, 1, 8), (7, 1, 8)]  # two sensors, two views each, as health_v1


def _moving(n, units, rng):
    out, state = [], np.zeros(units)
    for _ in range(n):
        state = 0.9 * state + np.sqrt(1 - 0.9 ** 2) * rng.normal(size=units)
        out.append(np.clip(np.round(state * 120), -511, 511).astype(np.int64))
    return np.array(out)


def health_day_set():
    """Two sensors, a day of 1000 ticks (three windows, W = 250, arithmetic.md, 16g), one night of
    commissioning: on day 1 one sensor's codes are constant from early, so it is named in two windows in a row and
    muted within the day; the other sensor's codes are constant for one window's score half only, so it is named in
    one window and not muted. Healthy days until the muted sensor is heard again by the night's rule (16g)."""
    rng = np.random.default_rng(33)
    units = 8
    days = 4
    # day 1's windows close at its counted ticks 250, 500 and 750 (ticks 1 to 999 are counted).
    # window 1 is ticks 251..500; its score half is ticks 376..500.
    const_score = (376, 501)
    ops, codes = [], []
    for day in range(days):
        base = [_moving(HEALTH_DAY_TICKS, units, rng) for _ in HEALTH_DAY_VIEWS]
        for k, (_, inp, _) in enumerate(HEALTH_DAY_VIEWS):
            if day == 1 and inp == 0:
                base[k][10:] = 99
            elif day == 1 and inp == 1:
                base[k][const_score[0]:const_score[1]] = 77
        for t in range(HEALTH_DAY_TICKS):
            row = np.zeros((len(HEALTH_DAY_VIEWS), units), np.int64)
            for k in range(len(HEALTH_DAY_VIEWS)):
                row[k] = base[k][t]
            ops.append(0)
            codes.append(row)
        ops.append(OP_NIGHT)
        codes.append(np.zeros((len(HEALTH_DAY_VIEWS), units), np.int64))
    given = {"ops": np.array(ops, np.uint8), "codes": np.array(codes)}
    settings = {"views": [[s, inp, u] for s, inp, u in HEALTH_DAY_VIEWS],
                "day_ticks": HEALTH_DAY_TICKS, "commissioning_nights": HEALTH_DAY_COMMISSION, "mute": 2}
    write_vectors(OUT / "health_day_v1", "health", given, settings, provenance=provenance(
        data="procedural (tools/make_vectors.py, moving codes)",
        health=f"arithmetic.md 16g on a day of {HEALTH_DAY_TICKS} ticks, {HEALTH_DAY_COMMISSION} night of commissioning",
        view="four views (senders 4-7), two to a sensor (inputs 0 and 1); on day 1 input 0 is constant from tick 10, "
             "input 1 constant over ticks 376-500 (window 1's score half); mute day"))
    out = run_health({}, given, settings, RUNTIME)
    report, windows = out["report"], out["windows"]
    # windows rows: event index (uint32) then flags per input in distinct order [0, 1]
    ev = windows[:, :4].copy().view("<u4")[:, 0] if len(windows) else np.array([], np.uint32)
    fl = windows[:, 4:] if len(windows) else np.zeros((0, 2), np.uint8)
    named0 = [int(f[0] & 1) for f in fl]
    muted0 = [int(f[0] & 2) for f in fl]
    named1 = [int(f[1] & 1) for f in fl]
    muted1 = [int(f[1] & 2) for f in fl]
    first_muted = next((i for i, m in enumerate(muted0) if m), None)
    assert first_muted is not None and first_muted >= 1 and named0[first_muted - 1] and named0[first_muted]
    assert 2 not in muted1 and named1.count(1) == 1
    flags = report[..., 5]
    heard = any((night[0] & 32) != 0 for night in flags)
    print(f"health_day_v1: {len(ops)} events; windows at {ev.tolist()} flags {fl.tolist()}; "
          f"nights {[[int(v) for v in n] for n in flags]}", flush=True)
    assert first_muted is not None
    # the second window's mute is within day 1 (event under 2 days of ticks)
    assert ev[first_muted] < 2 * (HEALTH_DAY_TICKS + 1)
    assert any((night[0] & 4) != 0 or (night[1] & 4) != 0 for night in flags)
    assert heard  # the muted sensor is heard again at night


DEVICE_DAY, DEVICE_DAYS, DEVICE_DEAD = 600, 3, (900, 1500)        # the lamp's sensor reads 0 from tick 900 to 1499
DEVICE_PRESSES = (97, 131)                                          # each button pressed every that many ticks
PROJECT = Path(__file__).resolve().parent / "vector_projects" / "n3.toml"
LABELS = PROJECT.with_name("labels.toml")
SCENE_EDGES = (1000, 2500)                                          # the window's light: dark below, bright from
LABEL_PRESSES = (37, 97, 61)                                        # the scene's buttons, "wrong", "on" while dark


def readings(n, rng):
    """Two light sensors' readings (n, 2), 0-4095: the light() scenes, the lamp's sensor seeing them dimmer."""
    window = light(n, rng).reshape(n).astype(np.int64) * 16
    return np.stack([window, np.clip(window * 3 // 5 + 300, 0, 4095)], 1)


def device_set():
    from n3e.project import build_project
    rng = np.random.default_rng(21)
    recording = readings(2 * DEVICE_DAY, rng)
    (built,) = build_project(PROJECT, recordings={"light-window": recording[:, 0], "light-lamp": recording[:, 1]},
                             day_ticks=DEVICE_DAY)
    ticks = DEVICE_DAYS * DEVICE_DAY + 1
    lived = readings(ticks, rng)
    lived[DEVICE_DEAD[0]:DEVICE_DEAD[1], 1] = 0
    presses = np.stack([(np.arange(ticks) % every) == every - 1 for every in DEVICE_PRESSES], 1).astype(np.uint8)
    bundles = {"device.n3b": built.device_bundle()}
    given = {"readings": lived.astype(np.int32), "presses": presses}
    write_vectors(OUT / "device_v1", "device", given, {}, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"tools/vector_projects/n3.toml built on a day of {DEVICE_DAY} ticks: four leaky-bank graph views, two readers of examples, health "
               f"after two nights; the lamp's sensor reads 0 from tick {DEVICE_DEAD[0]} to {DEVICE_DEAD[1] - 1}; "
               f"button-1 pressed every {DEVICE_PRESSES[0]} ticks, button-2 every {DEVICE_PRESSES[1]}"))
    out = run_device(bundles, given, {}, RUNTIME)
    named = [[k for k, line in enumerate(night) if line[5] & NAMED] for night in out["nights"]]   # view positions
    print(f"device_v1: {ticks} ticks, bundle {len(bundles['device.n3b']):,} B; acted "
          f"{int((out['acted'] != NOT_ACTED).sum())} times; nights {len(out['nights'])}, flags "
          f"{[[int(n[5]) for n in night] for night in out['nights']]}", flush=True)
    assert len(out["nights"]) == DEVICE_DAYS and named == [[], [], [2, 3]]
    return bundles, given, out


# A long set stores no view reports or heartbeats (device_v1 holds them), and one with no output that acts no acting
# reports: they would not fit the board's vectors partition (partitions.csv).
LEFT_OUT = {"empty": ["views", "heartbeat"]}
LEFT_OUT_TIME = {"empty": ["views", "heartbeat", "acting"]}

# Indices of the ticks run (not the device's t): saves before them, a restart before one, skipped ticks before them.
TIME_TICKS, TIME_SAVES, TIME_RESTART = 3600, (601, 1201, 1801, 2000, 3561), 2050
TIME_SKIPPED = {1900: 30, 2050: 20, 2980: 40}      # within day 4; the restart's time off; day 5's end across its night


def device_time_set(bundles, lived, done):
    """device_v1's device lived on (arithmetic.md, 16j and 16k). The restart takes back the local snapshot saved 50
    ticks before it, so the night comes 50 ticks later than it would have, the presses since are lost, and health's day
    before it is lost: the fourth night scores nothing yet keeps the lamp muted with its baseline; the fifth and the
    sixth score it well and hear it again."""
    rng = np.random.default_rng(22)
    more = readings(TIME_TICKS - len(lived["readings"]), rng)
    every = np.arange(TIME_TICKS)
    presses = np.stack([(every % e) == e - 1 for e in DEVICE_PRESSES], 1).astype(np.uint8)
    saves, restarts, skipped = (np.zeros(TIME_TICKS, np.uint8), np.zeros(TIME_TICKS, np.uint8),
                                np.zeros(TIME_TICKS, np.uint32))
    saves[list(TIME_SAVES)] = 1
    restarts[TIME_RESTART] = 1
    skipped[list(TIME_SKIPPED)] = list(TIME_SKIPPED.values())
    given = {"readings": np.concatenate([lived["readings"], more]).astype(np.int32), "presses": presses,
             "saves": saves, "restarts": restarts, "skipped": skipped}
    write_vectors(OUT / "device_time_v1", "device", given, LEFT_OUT_TIME, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"device_v1's bundle and its first {len(lived['readings'])} ticks, then {len(more)} more; saves before "
               f"ticks {list(TIME_SAVES)}, a restart before tick {TIME_RESTART} from the save before tick "
               f"{TIME_SAVES[3]}, skipped ticks {TIME_SKIPPED}"))
    out = run_device(bundles, given, LEFT_OUT_TIME, RUNTIME)
    first = len(lived["readings"])
    assert (out["decisions"][:first] == done["decisions"]).all() and (out["nights"][:DEVICE_DAYS] == done["nights"]).all()
    flags = out["nights"][..., 5]
    lamp = [bool((night[2:] & MUTED).all()) for night in flags]
    print(f"device_time_v1: {TIME_TICKS} ticks, nights {len(flags)}, lamp muted {lamp}, flags "
          f"{[[int(f) for f in night] for night in flags]}, local snapshots {out['local'].shape}", flush=True)
    assert lamp == [False, False, True, True, True, False]
    assert (out["nights"][3, :, 0] == -1).all() and (out["nights"][3, :, 3] >= 0).all()   # no score, the baseline kept
    assert (flags[5, 2:] & UNMUTED_TONIGHT).all()


def device_label_set():
    """Labelled presses (arithmetic.md, 16h; decision 63): every 37 ticks the button of the scene the window's light is
    in (a reader of examples learns nothing from a press on a right decision); "wrong" every 97 ticks; "on" every 61 ticks
    while it is dark, confirmations among them (decision 64)."""
    from n3e.project import build_project
    rng = np.random.default_rng(23)
    recording = readings(2 * DEVICE_DAY, rng)
    (built,) = build_project(LABELS, recordings={"light-window": recording[:, 0], "light-lamp": recording[:, 1]},
                             day_ticks=DEVICE_DAY)
    ticks = 2 * DEVICE_DAY + 1
    lived = readings(ticks, rng)
    scene = np.searchsorted(SCENE_EDGES, lived[:, 0], side="right")
    every = np.arange(ticks)
    scenes, wrong, on = ((every % e) == e - 1 for e in LABEL_PRESSES)
    presses = np.stack([scenes & (scene == c) for c in range(3)] + [wrong, on & (scene == 0)], 1).astype(np.uint8)
    bundles = {"device.n3b": built.device_bundle()}
    given = {"readings": lived.astype(np.int32), "presses": presses}
    write_vectors(OUT / "device_label_v1", "device", given, {}, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"tools/vector_projects/labels.toml built on a day of {DEVICE_DAY} ticks: two leaky-bank graph views; scene (dark, "
               f"dim, bright) on a reader of examples, its button for the window's scene (edges {list(SCENE_EDGES)}) "
               f"pressed every {LABEL_PRESSES[0]} ticks; night-light on a reader of steps that starts with an idea and confirms, "
               f"\"wrong\" every {LABEL_PRESSES[1]} ticks and \"on\" every {LABEL_PRESSES[2]} while dark"))
    out = run_device(bundles, given, {}, RUNTIME)
    decided = out["decisions"][:, 0]
    right = decided[presses[:, :3].any(1)] == scene[presses[:, :3].any(1)]
    print(f"device_label_v1: {ticks} ticks, bundle {len(bundles['device.n3b']):,} B; scene presses "
          f"{int(presses[:, :3].sum())}, on a right decision {int(right.sum())}; scene decided "
          f"{np.bincount(decided[decided != NO_SENDER], minlength=3).tolist()}, right "
          f"{float((decided == scene).mean()):.0%}", flush=True)
    assert set(decided.tolist()) >= {0, 1, 2} and 0 < right.sum() < len(right)
    untaught = slice(0, np.flatnonzero(presses[:, 3:].any(1))[0])
    night, its_scene = out["decisions"][untaught, 1], scene[untaught]
    print(f"  night-light before its first press: on {night[its_scene == 0].mean():.0%} of the dark ticks, "
          f"{night[its_scene == 2].mean():.0%} of the bright ones", flush=True)
    assert night[its_scene == 0].mean() > 0.9 and night[its_scene == 2].mean() < 0.1            # its idea, before anyone taught it


DAY_PROJECT = PROJECT.with_name("day.toml")
DEVICE_DAY_TICKS = 1801
DEVICE_DAY_DEAD = 600


def device_day_set():
    """The two-lights project with `health.mute = "day"` (tools/vector_projects/day.toml), replayed as device_v1 for three days and a
    tick: the lamp's sensor dead from tick 600, so it is muted within day 2 rather than at the third night, and both
    readers take it up at once (arithmetic.md, 16g)."""
    from n3e.project import build_project
    rng = np.random.default_rng(21)
    recording = readings(2 * DEVICE_DAY, rng)
    (built,) = build_project(DAY_PROJECT, recordings={"light-window": recording[:, 0], "light-lamp": recording[:, 1]},
                             day_ticks=DEVICE_DAY)
    ticks = DEVICE_DAY_TICKS
    lived = readings(ticks, rng)
    lived[DEVICE_DAY_DEAD:, 1] = 0
    presses = np.stack([(np.arange(ticks) % every) == every - 1 for every in DEVICE_PRESSES], 1).astype(np.uint8)
    bundles = {"device.n3b": built.device_bundle()}
    given = {"readings": lived.astype(np.int32), "presses": presses}
    write_vectors(OUT / "device_day_v1", "device", given, LEFT_OUT_TIME, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"tools/vector_projects/day.toml built on a day of {DEVICE_DAY} ticks: four leaky-bank graph views, two readers "
               f"of examples, health after two nights with mute day; the lamp's sensor reads 0 from tick "
               f"{DEVICE_DAY_DEAD}; button-1 pressed every {DEVICE_PRESSES[0]} ticks, button-2 every {DEVICE_PRESSES[1]}"))
    out = run_device(bundles, given, LEFT_OUT_TIME, RUNTIME)
    windows = out["windows"]
    ev = windows[:, :4].copy().view("<u4")[:, 0] if len(windows) else np.array([], np.uint32)
    fl = windows[:, 4:] if len(windows) else np.zeros((0, 2), np.uint8)
    lamp = fl[:, 1] if len(fl) else np.array([], np.uint8)
    first_mut = next((i for i, f in enumerate(lamp) if f & 2), None)
    print(f"device_day_v1: {ticks} ticks, bundle {len(bundles['device.n3b']):,} B; windows at {ev.tolist()} "
          f"flags {fl.tolist()}; nights {[[int(n[5]) for n in night] for night in out['nights']]}", flush=True)
    assert first_mut is not None and 2 * DEVICE_DAY <= ev[first_mut] < 3 * DEVICE_DAY
    t = int(ev[first_mut])
    assert all(out["readers"][t][:, 2] < out["readers"][t - 1][:, 2])      # both readers take the mute up at once


PACE_PROJECT = PROJECT.with_name("pace.toml")
PACE_DAY, PACE_TICKS, PACE_DEAD, PACE_SKIPPED = 2400, 2401, 400, {300: 7, 811: 2}        # its lamp's sensor reads 0 from tick 400


def device_pace_set():
    """The two-lights board with a slower sensor by the lamp (tools/vector_projects/pace.toml; arithmetic.md, 16j), looked at on one tick in two, ticks skipped
    around its looks: its windows of 250 looks last twice as long as the window's sensor's, and two of them after it dies mute it
    within the day."""
    from n3e.project import build_project
    rng = np.random.default_rng(27)
    recording = readings(2 * DEVICE_DAY, rng)
    (built,) = build_project(PACE_PROJECT, recordings={"light-window": recording[:, 0], "light-lamp": recording[::2, 1]},
                             day_ticks=PACE_DAY)
    lived = readings(PACE_TICKS, rng)
    lived[PACE_DEAD:, 1] = 0
    presses = np.stack([(np.arange(PACE_TICKS) % every) == every - 1 for every in DEVICE_PRESSES], 1).astype(np.uint8)
    skipped = np.zeros(PACE_TICKS, np.uint32)
    skipped[list(PACE_SKIPPED)] = list(PACE_SKIPPED.values())
    bundles = {"device.n3b": built.device_bundle()}
    given = {"readings": lived.astype(np.int32), "presses": presses, "skipped": skipped}
    write_vectors(OUT / "device_pace_v1", "device", given, LEFT_OUT_TIME, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"tools/vector_projects/pace.toml built on a day of {PACE_DAY} ticks: device_day_v1's project with the lamp's sensor looked at every "
               f"2 ticks; it reads 0 from tick {PACE_DEAD}; skipped ticks {PACE_SKIPPED}; button-1 pressed every {DEVICE_PRESSES[0]} "
               f"ticks, button-2 every {DEVICE_PRESSES[1]}"))
    out = run_device(bundles, given, LEFT_OUT_TIME, RUNTIME)
    at, flags = out["windows"][:, :4].copy().view("<u4")[:, 0], out["windows"][:, 4:]
    muted = [int(t) for t, line in zip(at, flags) if line[1] & 2]
    print(f"device_pace_v1: {PACE_TICKS} ticks, bundle {len(bundles['device.n3b']):,} B; windows at {at.tolist()} "
          f"flags {flags.tolist()}; nights {[[int(n[5]) for n in night] for night in out['nights']]}", flush=True)
    assert len(muted) == 1 and PACE_DEAD < muted[0] < PACE_DAY and not (flags[:, 0] & 2).any()


ACT_DEVICE = PROJECT.with_name("act.toml")
ACT_DEVICE_TICKS, ACT_DEVICE_TEACH, ACT_DEVICE_DIM = 2820, 200, (700, 800)       # a person drives until 200
ACT_DEVICE_DIMMED = 0.4                                                           # the lights' share while dim
ACT_DEVICE_SAVES, ACT_DEVICE_RESTART = (601, 1001, 1201), 1050                    # the restart from the save at 1001
ACT_DEVICE_DEAD, ACT_DEVICE_COPY = (1300, 2100), 2100                             # the right light reads 0; the copy
ACT_DEVICE_GAIN = (0.85, 150)                                                     # the copy's right sensor: a x + b
ACT_DEVICE_PRESSES = 97                                                           # button-1, every that many ticks
ACT_DEVICE_NIGHT = 3 * DEVICE_DAY + ACT_DEVICE_RESTART - ACT_DEVICE_SAVES[1]       # the restart puts it 49 ticks later


def act_readings(scenes, dim, copy_from):
    """Two light sensors' readings (n, 2), 0-4095, from their scenes (light units) and the dimming; from `copy_from`
    on, another unit's: its right sensor reads otherwise (ACT_DEVICE_GAIN)."""
    seen = np.clip(np.rint(np.stack(scenes, 1) * dim[:, None] * 16), 0, 4095)
    a, b = ACT_DEVICE_GAIN
    seen[copy_from:, 1] = np.clip(np.rint(seen[copy_from:, 1] * a + b), 0, 4095)
    return seen.astype(np.int64)


def drive_device_act(bundles, given, steer, wish, hand, line, rng):
    """The device lived as the replay will run it (conformance.run_device), the corrections chosen from what it
    acts: a target where it is more than 200 off at a chance of 0.15 a tick, else a side where more than 80 (0.3).
    Fills the corrections into `given` and gives what steer was acted on at every tick."""
    bundle, now, value = bundles["device.n3b"], [0], [ACT.safe]

    def opened():
        loop = RUNTIME.device_loop(bundle)
        for k, name in enumerate(loop.bundle.inputs):
            loop.input(name, lambda k=k: int(given["readings"][now[0], k]))
        loop.output(loop.bundle.outputs[steer], value.append)
        return loop

    loop, steered, local, copy = opened(), [], None, None
    kinds = [source.kind for source in loop.bundle.feedback]
    presses, values = given["presses"], given["values"]
    for t in range(len(given["readings"])):
        now[0] = t
        if given["saves"][t]:
            local, copy = loop.snapshot("local"), loop.snapshot("copy")
        if given["restarts"][t]:
            loop = opened()
            loop.load(copy if given["restarts"][t] == RESTART_COPY else local)
        if t > ACT_DEVICE_TEACH:
            off = value[-1] - wish[t - 1]
            if abs(off) > 200 and rng.random() < 0.15:
                presses[t, hand], values[t, hand] = 1, wish[t - 1]
            elif abs(off) > 80 and rng.random() < 0.3:
                presses[t, line], values[t, line] = 1, 1 if off > 0 else -1
        for k, kind in enumerate(kinds):                  # a source's handle is its place in the DEVICE section
            if presses[t, k]:
                loop.press(k) if kind == "press" else getattr(loop, kind)(k, int(values[t, k]))
        if given["calls"][t, steer] & CALL_TAUGHT:
            loop.taught(loop.bundle.outputs[steer])
        if given["calls"][t, steer] & CALL_REFERENCE:
            loop.reference(loop.bundle.outputs[steer])
        loop.tick()
        steered.append(value[-1])
    return steered


def device_act_set():
    """An output that acts on the device loop (arithmetic.md, 16h, 16i and 16l): act_v1's track on the two-lights board,
    as tools/vector_projects/act.toml states it, its corrections as act_v1's, its lights dimmed to ACT_DEVICE_DIMMED rather than
    half (at half the gate stays shut on this board: decision 89); a restart on its last local snapshot; a dead sensor
    named and muted at the third night and taken up at once by the reader that acts; then a copy on another unit,
    from the copy saved after day 1, with its reference."""
    from n3e.project import build_project
    rng = np.random.default_rng(24)
    lap, n = 1 << 6, ACT_DEVICE_TICKS
    laps = lambda count: [np.resize(light(lap, rng)[:, 0, 0].astype(float), count) + 3 * rng.standard_normal(count)
                          for _ in range(2)]                                                       # noqa: E731
    recording = act_readings(laps(2 * DEVICE_DAY), np.ones(2 * DEVICE_DAY), 2 * DEVICE_DAY)
    (built,) = build_project(ACT_DEVICE, recordings={"light-left": recording[:, 0], "light-right": recording[:, 1]},
                             day_ticks=DEVICE_DAY)
    scenes = laps(n)
    every = np.arange(n)
    dim = np.where((every >= ACT_DEVICE_DIM[0]) & (every < ACT_DEVICE_DIM[1]), ACT_DEVICE_DIMMED, 1.0)
    lived = act_readings(scenes, dim, ACT_DEVICE_COPY)
    lived[ACT_DEVICE_DEAD[0]:ACT_DEVICE_DEAD[1], 1] = 0
    wish = np.clip(np.rint(4 * (scenes[0] - scenes[1])), ACT.low, ACT.high).astype(int)
    bundles = {"device.n3b": built.device_bundle()}
    device = read_device_bundle(bundles["device.n3b"])
    steer, light_out = device.outputs.index("steer"), device.outputs.index("night-light")
    source = {name: k for k, (name, *_) in enumerate(device.feedback)}
    presses, values = np.zeros((n, len(source)), np.uint8), np.zeros((n, len(source)), np.int32)
    calls, saves, restarts = np.zeros((n, 2), np.uint8), np.zeros(n, np.uint8), np.zeros(n, np.uint8)
    calls[ACT_DEVICE_TEACH, steer], calls[ACT_DEVICE_COPY, steer] = CALL_TAUGHT, CALL_REFERENCE
    saves[list(ACT_DEVICE_SAVES)] = 1
    restarts[ACT_DEVICE_RESTART], restarts[ACT_DEVICE_COPY] = RESTART_OWN, RESTART_COPY
    presses[every % ACT_DEVICE_PRESSES == ACT_DEVICE_PRESSES - 1, source["button-1"]] = 1
    given = {"readings": lived.astype(np.int32), "presses": presses, "values": values, "calls": calls, "saves": saves,
             "restarts": restarts}
    hand, line = source["hand"], source["line"]
    presses[1:ACT_DEVICE_TEACH, hand], values[1:ACT_DEVICE_TEACH, hand] = 1, wish[:ACT_DEVICE_TEACH - 1]
    acted = drive_device_act(bundles, given, steer, wish, hand, line, rng)
    write_vectors(OUT / "device_act_v1", "device", given, LEFT_OUT, bundles, provenance(
        data="procedural (tools/make_vectors.py, light)",
        device=f"tools/vector_projects/act.toml built on a day of {DEVICE_DAY} ticks: four leaky-bank graph views, steer "
               f"acting on the quicker two (range {ACT.low} to {ACT.high}), night-light on a reader of examples, health after two nights; each light a "
               f"lap of {lap} ticks with fresh noise, steer's wish four times the left less the right; a target every "
               f"tick until {ACT_DEVICE_TEACH}, taught then, targets where off by 200 and sides where off by 80; both "
               f"lights at {ACT_DEVICE_DIMMED:.0%} over {list(ACT_DEVICE_DIM)}; saves before {list(ACT_DEVICE_SAVES)}, "
               f"a restart before {ACT_DEVICE_RESTART}; the right light reads 0 over {list(ACT_DEVICE_DEAD)}; "
               f"a copy on another unit before {ACT_DEVICE_COPY} from the last snapshot, its right sensor "
               f"{ACT_DEVICE_GAIN[0]} x + {ACT_DEVICE_GAIN[1]}, a reference at once; button-1 every "
               f"{ACT_DEVICE_PRESSES} ticks"))
    out = run_device(bundles, given, LEFT_OUT)
    assert out["acted"][:, steer].tolist() == acted                        # the replay acts as the live device did
    value = out["acting"][:, steer, :4].copy().view("<i4")[:, 0]
    phase, gate = out["acting"][:, steer, 4], out["acting"][:, steer, 5]
    error = np.abs(value - wish)
    calm, copied = slice(ACT_DEVICE_TEACH + 1, ACT_DEVICE_DIM[0]), slice(ACT_DEVICE_COPY, n)
    after_reference = slice(ACT_DEVICE_COPY + DEVICE_DAY + 1, n)
    baseline = lambda part: np.abs(wish[part] - wish[:ACT_DEVICE_TEACH].mean()).mean()   # noqa: E731
    named = [[k for k, line in enumerate(night) if line[5] & NAMED] for night in out["nights"]]
    readers = sorted(p.sender_id for p in device.parts if p.kind == "reader")
    steer_at = readers.index(next(p.sender_id for p in device.parts if p.kind == "reader" and p.index == steer))
    used = out["readers"][:, steer_at, 2]
    print(f"device_act_v1: {n} ticks, bundle {len(bundles['device.n3b']):,} B; {int(presses[:, hand].sum())} targets, "
          f"{int(presses[:, line].sum())} sides; error calm {error[calm].mean():.0f} (a constant's "
          f"{baseline(calm):.0f}), dim {error[slice(*ACT_DEVICE_DIM)].mean():.0f}, the copy "
          f"{error[copied].mean():.0f} (a constant's {baseline(copied):.0f}); the gate open on "
          f"{gate[slice(*ACT_DEVICE_DIM)].mean():.0%} of dim ticks, {gate[calm].mean():.0%} of calm, "
          f"{gate[after_reference].mean():.0%} after the copy's reference; named {named}; steer's senders used "
          f"before the third night {used[ACT_DEVICE_NIGHT - 1]}, after {used[ACT_DEVICE_NIGHT]}, on the copy "
          f"{used[ACT_DEVICE_COPY]}; local snapshot {out['local'].shape[1]} B, copy "
          f"{out['copy'].shape[1]} B, light acted {int((out['acted'][:, light_out] != NOT_ACTED).sum())} "
          f"times", flush=True)
    assert (phase[:ACT_DEVICE_TEACH] == 0).all() and (phase[ACT_DEVICE_TEACH:] == 1).all()
    assert error[calm].mean() < baseline(calm) and error[copied].mean() < baseline(copied)
    assert gate[slice(*ACT_DEVICE_DIM)].any() and not gate[calm].any()
    assert not gate[ACT_DEVICE_COPY:ACT_DEVICE_COPY + DEVICE_DAY].any()      # the copy's look and its first day: closed
    assert named[2] == [2, 3] and used[ACT_DEVICE_NIGHT] < used[ACT_DEVICE_NIGHT - 1] == used[ACT_DEVICE_COPY]
    assert out["taken"][ACT_DEVICE_COPY, 7] == 1 << steer


FRAME_PROJECT = PROJECT.with_name("frame.toml")
FRAME_TICKS = 601
FRAME_SIZE = 8 * 8 * 3
LARGE_PROJECT, LARGE_SHAPE, LARGE_TICKS, LARGE_HALF = PROJECT.with_name("large.toml"), (8, 16), 121, 15


def frame_pattern(n, rng):
    """8 x 8 x 3 frames: a bright 3 x 3 patch that moves, with noise; the camera sometimes black."""
    frames = np.zeros((n, 8, 8, 3), np.uint8)
    for t in range(n):
        x = (t * 3) % 6
        frames[t, 2:5, x:x + 3, 0] = 200
        frames[t, 2:5, x:x + 3, 1] = 150
        frames[t, 2:5, x:x + 3, 2] = 100
    frames = frames.astype(int) + rng.integers(0, 16, frames.shape)
    return np.clip(frames, 0, 255).astype(np.uint8)


def device_frame_set():
    """A frame input and a reading input through the device loop (arithmetic.md, 16h; decision 71):
    tools/vector_projects/frame.toml built on a day of 600 ticks: two graph views of the frame (avgpool then sum, and maxpool,
    avgpool then sum), a leaky-bank view of the light, and a reader of examples over all three; the frame's pattern
    moves, and button-1 is pressed every 61 ticks."""
    from n3e.project import build_project
    rng = np.random.default_rng(25)
    recording = frame_pattern(2 * DEVICE_DAY, rng)
    light_recording = readings(2 * DEVICE_DAY, rng)[:, 0]
    (built,) = build_project(FRAME_PROJECT, recordings={"camera": recording, "light": light_recording},
                             day_ticks=DEVICE_DAY)
    ticks = FRAME_TICKS
    frames = frame_pattern(ticks, rng)
    light = readings(ticks, rng)[:, 0]
    presses = np.zeros((ticks, 1), np.uint8)
    presses[np.arange(ticks) % 61 == 60, 0] = 1
    readings_arr = np.stack([np.zeros(ticks, np.int32), light.astype(np.int32)], 1)
    bundles = {"device.n3b": built.device_bundle()}
    given = {"readings": readings_arr, "presses": presses, "frames": frames.reshape(ticks, FRAME_SIZE)}
    write_vectors(OUT / "device_frame_v1", "device", given, {"empty": ["views", "heartbeat"]}, bundles, provenance(
        data="procedural (tools/make_vectors.py, frame_pattern)",
        device=f"tools/vector_projects/frame.toml built on a day of {DEVICE_DAY} ticks: one frame input 8 x 8 x 3 (a "
               f"moving 3 x 3 patch with noise), two graph views of it, a leaky-bank view of one light sensor, "
               f"a reader of examples of all three; button-1 pressed every 61 ticks"))
    out = run_device(bundles, given, {"empty": ["views", "heartbeat"]})
    sent = out["views"][:, :, 0]
    print(f"device_frame_v1: {ticks} ticks, bundle {len(bundles['device.n3b']):,} B; acted "
          f"{int((out['acted'] != NOT_ACTED).sum())} times; the frame views sent on {int((sent[:, :2] != 0).sum())} "
          f"of {ticks * 2} ticks", flush=True)
    assert int((out["acted"] != NOT_ACTED).sum()) > 0 and int((sent[:, :2] != 0).sum()) > 0


def sides(n, rng):
    """8 x 16 frames: a bright 3 x 3 patch that jumps about one half for LARGE_HALF ticks, then about the other, over
    noise; and the half it is in (1: right)."""
    height, width = LARGE_SHAPE
    frames, right = rng.integers(0, 24, (n, height, width)), np.arange(n) // LARGE_HALF % 2
    for t in range(n):
        x, y = rng.integers(0, width // 2 - 2) + width // 2 * right[t], rng.integers(0, height - 2)
        frames[t, y:y + 3, x:x + 3] += 200
    return frames.astype(np.uint8), right


def presses_on_mistakes(bundle, inputs, wish, source):
    """A tick's press (0 or 1) after each decision that was not the wish's: `inputs` wires a loop to the tick it is given."""
    now, presses, decided = [0], np.zeros((len(wish), 1), np.uint8), NO_DECISION
    loop = RUNTIME.device_loop(bundle)
    inputs(loop, now)
    for t in range(len(wish)):
        now[0], presses[t, 0] = t, decided not in (NO_DECISION, wish[t - 1])
        if presses[t, 0]:
            loop.press(loop.feedback(source))
        decided = loop.tick().decisions[0]
    return presses


def device_large_set():
    """A view larger than one radio frame through the device loop (arithmetic.md, 11 and 16h; decision 93):
    tools/vector_projects/large.toml, its reader pressed "wrong" on the tick after each mistake about the half the patch is in."""
    from n3e.project import build_project
    rng = np.random.default_rng(26)
    recording, light_recording = sides(2 * DEVICE_DAY, rng)[0], readings(2 * DEVICE_DAY, rng)[:, 0]
    (built,) = build_project(LARGE_PROJECT, recordings={"camera": recording[..., None], "light": light_recording},
                             day_ticks=DEVICE_DAY)
    bundles, left_out = {"device.n3b": built.device_bundle()}, {"empty": ["views", "heartbeat", "acting"]}
    frames, right = sides(LARGE_TICKS, rng)
    light = readings(LARGE_TICKS, rng)[:, 0]

    def wired(loop, now):
        loop.frame("camera", lambda: frames[now[0]].reshape(-1))
        loop.input("light", lambda: int(light[now[0]]))
        loop.output("side", lambda value: None)

    presses = presses_on_mistakes(bundles["device.n3b"], wired, right, "button-1")
    given = {"readings": np.stack([np.zeros(LARGE_TICKS, np.int32), light.astype(np.int32)], 1), "presses": presses,
             "frames": frames.reshape(LARGE_TICKS, -1)}
    write_vectors(OUT / "device_large_v1", "device", given, left_out, bundles, provenance(
        data="procedural (tools/make_vectors.py, sides)",
        device=f"tools/vector_projects/large.toml built on a day of {DEVICE_DAY} ticks: a camera of 8 x 16 (a 3 x 3 patch that jumps "
               f"about one half for {LARGE_HALF} ticks, then the other) read by a view of 512 units in one port, a "
               "leaky-bank view of one light sensor, a reader of steps over both; button-1 pressed on the tick after "
               "each mistake"))
    out, last = run_device(bundles, given, left_out), 4 * LARGE_HALF
    sent, good = out["views"][:, :, 0], out["decisions"][:, 0] == right
    print(f"device_large_v1: {LARGE_TICKS} ticks, bundle {len(bundles['device.n3b']):,} B, block "
          f"{limits.block_bytes(bundles['device.n3b']):,} B; {int(presses.sum())} presses, right on {good[:last].mean():.0%} of "
          f"the first {last} ticks and {good[-last:].mean():.0%} of the last; the views sent on {(sent != 0).sum(0).tolist()}",
          flush=True)
    assert good[-last:].mean() > 0.8 and presses.sum() > 5            # always "left" would be right on half
    assert not sent[:, 0].any() and sent[:, 1].any()


OUTCOME_PROJECT = PROJECT.with_name("outcome.toml")
OUTCOME_TICKS, OUTCOME_LATE, OUTCOME_FELT = 1201, 2, 8
OUTCOME_SAVES, OUTCOME_RESTARTS = (500, 800, 1090), {840: RESTART_OWN, 1100: RESTART_COPY}
OUTCOME_SKIPPED, OUTCOME_CONTRADICTED = {700: 2, 900: 40}, 1000            # from here on "off" is said where full is liked


def outcome_life(bundle, light, liked, rng):
    """What a lamp is given as conformance.run_device gives it, and what it decides: busy on half its ticks, doing another class on
    one in twenty, liked or not two ticks after what it did."""
    ticks = len(light)
    given = {"readings": light[:, None].astype(np.int32), "presses": np.zeros((ticks, 2), np.uint8),
             "felt": np.zeros((ticks, 1), np.int32), "done": np.zeros((ticks, 1), np.uint8), "would": np.zeros((ticks, 1, 2), np.int32),
             **{name: np.zeros(ticks, dtype) for name, dtype in (("saves", np.uint8), ("restarts", np.uint8), ("skipped", np.uint32))}}
    given["saves"][list(OUTCOME_SAVES)] = 1
    for name, at in (("restarts", OUTCOME_RESTARTS), ("skipped", OUTCOME_SKIPPED)):
        given[name][list(at)] = list(at.values())
    did, decided, now, kept = np.full(ticks, NO_DECISION), np.full(ticks, NO_DECISION), [0], {}

    def opened():
        loop = RUNTIME.device_loop(bundle)
        loop.input("light-window", lambda: int(light[now[0]]))
        loop.output("lamp", lambda value: None)
        return loop

    loop = opened()
    for t in range(ticks):
        now[0] = t
        if given["saves"][t]:
            kept = {RESTART_OWN: loop.snapshot("local"), RESTART_COPY: loop.snapshot("copy")}
        if given["restarts"][t]:
            loop = opened()
            loop.load(kept[given["restarts"][t]])
        if given["skipped"][t]:
            loop.missed(int(given["skipped"][t]))
        if t > 0 and not given["restarts"][t]:
            _outcome_told(given, t, liked[t - 1], rng)
            said = given["done"][t, 0]
            did[t - 1] = decided[t - 1] if said == 0 else NO_DECISION if said == NO_DECISION else said - 1
        if t >= OUTCOME_LATE and did[t - OUTCOME_LATE] != NO_DECISION:
            given["felt"][t, 0] = OUTCOME_FELT if did[t - OUTCOME_LATE] == liked[t - OUTCOME_LATE] else -OUTCOME_FELT
        for source in np.flatnonzero(given["presses"][t]):
            loop.press(int(source))
        give_outcomes(loop, given, t)
        decided[t] = loop.tick().decisions[0]
    return given, decided


def _outcome_told(given, t, liked, rng):
    """What is said before tick t of what it decided on the last one, where `liked` was the class to choose."""
    chance = rng.random()
    given["done"][t, 0] = NO_DECISION if chance < 0.5 else 1 + rng.integers(3) if chance < 0.55 else 0
    if given["done"][t, 0] == 0 and rng.random() < 0.05:
        given["would"][t, 0] = 1 + liked, OUTCOME_FELT
    if t >= OUTCOME_CONTRADICTED:
        given["presses"][t, 0] = liked == 2 and rng.random() < 0.1
    elif liked != 1 and rng.random() < 0.02:
        given["presses"][t, liked // 2] = 1


def device_outcome_set():
    """A reward for an output that decides through the device loop (arithmetic.md, 16n): the lamp full while the window is dark, dim
    between and off while it is bright is what is liked; nobody has to say so, and what the buttons say, near the end that full
    is wrong, weighs more than what is felt."""
    from n3e.project import build_project
    rng = np.random.default_rng(27)
    (built,) = build_project(OUTCOME_PROJECT, recordings={"light-window": readings(2 * DEVICE_DAY, rng)[:, 0]}, day_ticks=DEVICE_DAY)
    bundles, light = {"device.n3b": built.device_bundle()}, readings(OUTCOME_TICKS, rng)[:, 0]
    liked = 2 - np.searchsorted(SCENE_EDGES, light, side="right")
    given, decided = outcome_life(bundles["device.n3b"], light, liked, rng)
    write_vectors(OUT / "device_outcome_v1", "device", given, LEFT_OUT_TIME, bundles, provenance(
        data="procedural (tools/make_vectors.py, readings)",
        device=f"tools/vector_projects/outcome.toml built on a day of {DEVICE_DAY} ticks: a leaky-bank graph view of one light sensor and a lamp "
               f"of three classes on a reader of steps with a reward; {OUTCOME_FELT} felt {OUTCOME_LATE} ticks after a liked class "
               f"was done, -{OUTCOME_FELT} after another; from tick {OUTCOME_CONTRADICTED} \"off\" is said where full is liked"))
    out = run_device(bundles, given, LEFT_OUT_TIME)
    assert (out["decisions"][:, 0] == decided).all()
    right, before, dark = decided == liked, slice(OUTCOME_SAVES[0], OUTCOME_CONTRADICTED), liked == 2
    always = max(np.bincount(liked[before], minlength=3)) / (before.stop - before.start)
    late = np.arange(OUTCOME_TICKS) >= OUTCOME_TICKS - 100
    print(f"device_outcome_v1: {OUTCOME_TICKS} ticks, bundle {len(bundles['device.n3b']):,} B, local snapshots {out['local'].shape}; "
          f"{int(given['presses'].sum())} presses; the liked class on {right[:100].mean():.0%} of the first 100 ticks and on "
          f"{right[before].mean():.0%} of {before.start} to {before.stop - 1}, where one class always would be right on {always:.0%}; "
          f"in the dark at the end, off on {(decided[late & dark] == 0).mean():.0%}", flush=True)
    assert right[before].mean() > always + 0.1


# --- the reward critic's vectors (spec/critics/reward.md) ------------------------------------------------------------

REWARD_MAX, READING_MAX = 255, 2 ** 21 - 1


def reward_world(settings, ticks, seed):
    """A creature's ticks: readings drifting, acts now and then that lower what they touch, the first act good and the
    others bad, felt a few ticks late."""
    rng = np.random.default_rng(seed)
    r, k = settings.readings, settings.acts
    level = rng.integers(500, 3000, r).astype(float)
    pending, rows = {}, []
    for t in range(ticks):
        level = np.clip(level + rng.normal(0, 40, r), 0, 4095)
        counts = (rng.random(k) < 0.08).astype(int) * rng.choice([1, 1, 1, 2], k)
        readings = level.copy()
        for act in np.flatnonzero(counts):
            touched = settings.declared[act] if settings.declared else range(act % max(r, 1), r, max(k, 1))
            for i in touched:
                readings[i] *= 0.6
            due = t + int(rng.integers(0, 4))
            pending[due] = pending.get(due, 0) + (60 if act == 0 else -40) * int(counts[act])
        reward = int(np.clip(pending.pop(t, 0), -REWARD_MAX, REWARD_MAX))
        directions = rng.integers(-1, 2, k)
        rows.append([reward, *np.round(readings).astype(int), *counts, *directions, 0])
    return np.array(rows, int)


def with_gaps(rows, seed):
    """The same ticks, one in eight told of ticks skipped just before it: a few, a sleep, or a time without end."""
    rng = np.random.default_rng(seed)
    lengths = rng.choice([1, 2, 3, 20, 200, 2 ** 31 - 1], len(rows), p=[0.3, 0.2, 0.2, 0.15, 0.1, 0.05])
    rows[:, -1] = np.where(rng.random(len(rows)) < 1 / 8, lengths, 0)
    return rows


def reward_extremes(settings, ticks, seed):
    """Every input at its bounds or jumping across them, in blocks of 50 ticks."""
    rng = np.random.default_rng(seed)
    r, k = settings.readings, settings.acts
    rows = []
    for t in range(ticks):
        wild = (t // 50) % 2
        readings = (rng.choice([-READING_MAX, READING_MAX], r) if wild
                    else rng.integers(-READING_MAX, READING_MAX + 1, r))
        counts = rng.choice([0, 255], k) if wild else (rng.random(k) < 0.2).astype(int)
        reward = int(rng.choice([-REWARD_MAX, REWARD_MAX])) if wild else int(rng.integers(-REWARD_MAX, REWARD_MAX + 1))
        rows.append([reward, *readings, *counts, *rng.integers(-1, 2, k), 0])
    return np.array(rows, int)


def reward_set():
    declared = RewardSettings(3, 2, 2, "declared", ((0, 1), (2,)))
    learned = RewardSettings(4, 3, 3, "learned")
    alone = RewardSettings(0, 1, 1, "declared", ((),))
    widest = RewardSettings(30, 1, 12, "declared", (tuple(range(30)),))
    edges = RewardSettings(2, 2, 1, "learned")
    cases = [("declared", declared, reward_world(declared, 1200, 1)),
             ("learned", learned, reward_world(learned, 1500, 2)),
             ("no-readings", alone, reward_world(alone, 400, 3)),
             ("widest", widest, reward_extremes(widest, 200, 4)),
             ("edges", edges, reward_extremes(edges, 600, 5)),
             ("gaps", learned, with_gaps(reward_world(learned, 1500, 6), 7)),
             ("gaps-edges", edges, with_gaps(reward_extremes(edges, 600, 8), 9))]
    write_reward_vectors(OUT / "reward_v1", cases, provenance(
        data="procedural (tools/make_vectors.py, reward_world, reward_extremes and with_gaps)",
        arithmetic="spec/critics/reward.md"))
    print(f"reward_v1: {', '.join(f'{name} ({len(given)} ticks)' for name, _, given in cases)}", flush=True)


if __name__ == "__main__":
    images, sounds = data.images(), data.sound()
    slice_set(images)
    view_set(images, sounds)
    liveness_set()
    graph_set(conv_set(images, sounds), leaky_bank_set())
    view_state_set()
    reader_set()
    examples_set()
    act_set()
    health_set()
    health_day_set()
    device_time_set(*device_set())
    device_label_set()
    device_day_set()
    device_pace_set()
    device_act_set()
    device_frame_set()
    device_large_set()
    device_outcome_set()
    reward_set()
