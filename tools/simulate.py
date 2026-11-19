"""A one-minute scenario of a small n³ network, for the viewer (tools/viewer/index.html).

    tools/run.sh simulate python tools/simulate.py          # writes out/sim/trace.json and out/sim/trace.js
    tools/run.sh simulate python tools/simulate.py --skew   # nodes tick at random phases (out/sim/skew/)
    tools/run.sh simulate python tools/simulate.py --seeds 5   # seeds 1-5 in parallel: statistics (out/sim/seeds.md)
    add --standout for the "standout" blame rule instead of E7b's first alarm (out/sim/standout/, out/sim/standout_skew/)

Four cameras (ids 1-4) watch the same scene, a handwritten digit; a microphone (id 9) hears the same digit spoken
(a speaker none of the nodes was fitted on). A receiver reads the digit from what they send. Cameras 1-2 share
link 0; cameras 3-4 and the microphone share link 1. Every node is the integer pipeline of the fixtures' cores.

    tick 150  camera 2 is covered                   -> peer deviation, quarantine
    tick 330  camera 2 is uncovered                 -> probation, released
    tick 260  camera 4 dies                         -> the receiver's liveness suspects it
    tick 360  camera 1 receives a bad core update   -> the node checks it before using it and rolls back
    405-445   the scene stays still (sensor noise)  -> the nodes fall silent and send heartbeats
    405-460   camera 3's driver freezes             -> its input repeats exactly: the stuck flag
    tick 460  the microphone hears something else   -> cross-modal distance at the cameras
    (a TV in the room: other spoken digits)
    630-710   link 0 is down                        -> link alarm, not two dead cameras; camera 3 takes over as
                                                       resolver while it cannot hear camera 1, and steps back after

Every member is a device (arithmetic.md, section 16c) with its node. The devices of cameras 1 and 3 also host a
resolver each (ids 21 and 23, section 16b): it carries the receiver's readout, decides for the network from what it
hears (its own camera's messages at once), and the lower id acts.

The novelty and cross-modal alarms are preset, as if calibrated in place: on digits no node was fitted on, spoken by
the speaker of the room (the one no node was fitted on either), one value per scene. Both take about one value per
scene (novelty only when the node sends), so calibrating on the device would take most of the run. The alarm rule is
the vectors' short one (window 20, hold 10), counted in values, not ticks.

With --skew every node ticks at its own random phase and the radio adds a small delay, so a message often reaches a
peer one tick late, as on real hardware.
"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

import data
from make_vectors import EXPERIENCE, NODE_ALARM, PAIRS, adapted_core, second_view, to_u8
from n3.alarm import fit_level
from n3.alarm import AlarmParams
from n3.core import real_ports, run_core
from n3.liveness import FACTOR_Q8, QUIET_PERIODS
from n3.maintain import DRIFT_THRESHOLD
from n3.message import KIND_HEARTBEAT, NODE_IMAGERY, NODE_SOUND
from n3.node import assemble_node, build_node, node_codes
from n3.monitor import novelty, project, squared_distance
from n3.policy import DEFAULT_HEARTBEAT_TICKS, DEFAULT_THETA, ResolverPolicy
from n3.receiver import Receiver, fit_readout, pool, quantise_readout, sender_table, standardise
from n3.resolver import NO_DECISION, ROLE_ACTIVE, ResolverParts
from n3.sim import TICK_MS, Member, Network, Trace, same_kind, summarise_runs

OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "sim"
TICKS, TRAIN, PRESET, CANARY_EVERY = 720, 5000, 1000, 50
SCENE_TICKS = (3, 12)                                       # shortest and longest scene
CAMERAS, MICROPHONE = (1, 2, 3, 4), 9
LINK = {1: 0, 2: 0, 3: 1, 4: 1, MICROPHONE: 1}
POSITION = {1: (0.16, 0.22), 2: (0.84, 0.22), 3: (0.16, 0.62), 4: (0.84, 0.62), MICROPHONE: (0.5, 0.13)}
RECEIVER_POSITION, VIEW_NOISE = (0.5, 0.88), 0.05
COVERED, DEAD_CAMERA, BAD_UPDATE, STILL, WRONG_SOUND, OUTAGE = (150, 2), (260, 4), (360, 1), (405, 445), 460, (630, 710)
UNCOVERED = 330
FROZEN = (3, 405, 460)                                      # camera, first and last tick of its frozen driver
RESOLVERS = (1, 3)                                          # cameras whose device hosts a resolver; the lower id acts
RESOLVER_ID, TASK = {1: 21, 3: 23}, 1                        # the resolvers' sender ids; the task they serve
SKEW_JITTER = 0.02                                          # mean radio delay with --skew: 2 ms



@dataclass(frozen=True)
class Tuning:
    """The settings that were fixed numbers in the scenario (spec/defaults.md), so tools/sweep.py can vary them."""
    theta: float = DEFAULT_THETA
    heartbeat_ticks: int = DEFAULT_HEARTBEAT_TICKS
    alarm: AlarmParams = field(default_factory=lambda: NODE_ALARM)
    canary_threshold: int = DRIFT_THRESHOLD
    phi_q8: int = FACTOR_Q8
    quiet_periods: float = QUIET_PERIODS
    preset_peer_levels: bool = True        # False: the peer-deviation alarm calibrates on the device's own values

    @property
    def period_tenths(self):
        """The heartbeat period on the cards, in tenths of a second."""
        return self.heartbeat_ticks * TICK_MS // 100


def views(scenes_u8, rng):
    """What each camera sees of the scenes: (n, cameras, h, w), each with its own sensor noise."""
    return np.stack([second_view(scenes_u8, rng, VIEW_NOISE) for _ in CAMERAS], 1)


def sound_head(sound_node, clips, digits):
    """A digits head for the microphone, fitted on its own real columnar values (host side, like any head)."""
    columnar = real_ports(sound_node.core, sound_node.act_scales, *run_core(sound_node.core, clips))[0]
    return fit_readout(columnar * 64, digits, 10)


def preset(parts, which, scores):
    """The node's alarm `which` with the level a device would reach on these scores (calibrated in place)."""
    params = parts.alarms[which]
    alarms = list(parts.alarms)
    alarms[which] = replace(params, levels=(fit_level(scores, params),))
    return replace(parts, alarms=tuple(alarms))


def preset_in_place(parts, node, partner, own_inputs, partner_inputs):
    """Novelty and (with a partner) cross-modal levels from co-occurring events no node was fitted on."""
    own = standardise(sender_table(0, 0, node.calibrations), node_codes(node, own_inputs))
    parts = preset(parts, 0, [novelty(parts.novelty, z) for z in own])
    if partner is None:
        return parts
    heard = standardise(sender_table(0, 1, partner.calibrations), node_codes(partner, partner_inputs))
    mine, theirs = parts.projections
    return preset(parts, 2, [squared_distance(project(mine, a), project(theirs, b)) for a, b in zip(own, heard)])


def build(img, snd, rng, tuning):
    """(members, receiver, the bad core for BAD_UPDATE, digits and clips to draw scenes from)."""
    held_out = snd["speakers"] == sorted(set(snd["speakers"]))[0]
    clips, clip_digit = snd["X"], snd["y"]

    def clips_for(digits, pool_mask):
        return clips[[rng.choice(np.flatnonzero(pool_mask & (clip_digit == d))) for d in digits]]

    trunk, head = data.imagery_core()
    experience = img["digits_X"][:EXPERIENCE]
    camera = build_node(trunk, experience)
    microphone = build_node(data.sound_core(), clips[~held_out])
    pairs, pair_digits = img["digits_X"][-PAIRS:], img["digits_y"][-PAIRS:]
    policy = dict(theta=tuning.theta, heartbeat_ticks=tuning.heartbeat_ticks, period_tenths=tuning.period_tenths)
    first = assemble_node(camera, experience, head, CAMERAS[0], NODE_IMAGERY, **policy,
                          peers=[(c, camera) for c in CAMERAS[1:]], peer_views=views(experience, rng)[:, 1:],
                          partner=(MICROPHONE, microphone, pairs, clips_for(pair_digits, ~held_out)), alarm=tuning.alarm,
                          preset_peer_levels=tuning.preset_peer_levels, canary_inputs=img["digits_test_X"][500:505], versions=(2, 1))
    unseen = slice(EXPERIENCE + TRAIN, EXPERIENCE + TRAIN + PRESET)
    unseen_clips = clips_for(img["digits_y"][unseen], held_out)
    first = preset_in_place(first, camera, microphone, views(img["digits_X"][unseen], rng)[:, 0], unseen_clips)
    sound = assemble_node(microphone, clips[~held_out], sound_head(microphone, clips[~held_out], clip_digit[~held_out]),
                          MICROPHONE, NODE_SOUND, alarm=tuning.alarm, **policy)
    sound = preset_in_place(sound, microphone, None, unseen_clips, None)
    receiver = fit_receiver(img, camera, microphone, clips_for, held_out, rng)
    bad_core = adapted_core(trunk, camera, first.head, first.canaries, experience, rng)[0]   # chosen under the default threshold
    first = replace(first, canaries=replace(first.canaries, threshold=tuning.canary_threshold))
    members = [Member(f"câmera {c}", first if c == CAMERAS[0] else same_kind(first, c), LINK[c], POSITION[c],
                      resolver=resolver_for(c, receiver, tuning)) for c in CAMERAS]
    members.append(Member("microfone", sound, LINK[MICROPHONE], POSITION[MICROPHONE]))
    return members, receiver, bad_core, clips_for, held_out


def resolver_for(camera, receiver, tuning):
    """The resolver on the camera's device, if it has one: the receiver's tables and readout, its own settings."""
    if camera not in RESOLVERS:
        return None
    return ResolverParts(receiver, ResolverPolicy(RESOLVER_ID[camera], TASK, tuning.heartbeat_ticks, tuning.period_tenths))


def fit_receiver(img, camera, microphone, clips_for, held_out, rng):
    """The receiver's readout, fitted on its own labels with senders randomly missing (as they will be)."""
    tables = tuple(sender_table(c, 0, camera.calibrations) for c in CAMERAS) + (sender_table(MICROPHONE, 1, microphone.calibrations),)
    x, y = img["digits_X"][EXPERIENCE:EXPERIENCE + TRAIN], img["digits_y"][EXPERIENCE:EXPERIENCE + TRAIN]
    seen = views(x, rng)
    codes = {c: node_codes(camera, seen[:, k]) for k, c in enumerate(CAMERAS)}
    codes[MICROPHONE] = node_codes(microphone, clips_for(y, ~held_out))
    present = {s: rng.random(len(y)) < (0.7 if s == MICROPHONE else 0.8) for s in codes}
    present[CAMERAS[0]] |= ~np.any([present[c] for c in CAMERAS], 0)                 # at least one camera
    blank = Receiver(tables, np.zeros((2 * len(tables[0].gain), 10), np.int8), np.zeros(10, np.int32))
    return Receiver(tables, *quantise_readout(*fit_readout(pool(blank, codes, present), y, 10)))


def scenario(img, rng, scene_ticks=SCENE_TICKS):
    """(digit shown at each tick, its test image index): each scene stays scene_ticks[0] to scene_ticks[1] ticks."""
    lengths = rng.integers(scene_ticks[0], scene_ticks[1] + 1, TICKS)
    index = np.repeat(rng.choice(len(img["digits_test_y"]), TICKS, replace=False), lengths)[:TICKS]
    index[STILL[0]:STILL[1]] = index[STILL[0]]
    return img["digits_test_y"][index], index


def heard_digits(digits, index, rng):
    """What the microphone hears: the scene's digit, then from WRONG_SOUND another one (one per scene)."""
    heard = digits.copy()
    for k in range(WRONG_SOUND, TICKS):
        heard[k] = heard[k - 1] if index[k] == index[k - 1] else (digits[k] + rng.integers(1, 10)) % 10
    return heard


def flicker(x_u8, rng):
    """A live sensor's least significant bit never stays put: ±1 at random."""
    return np.clip(x_u8.astype(np.int16) + rng.integers(-1, 2, x_u8.shape), 0, 255).astype(np.uint8)


def inputs_at(tick, shown, clip, rng):
    seen = {c: second_view(shown[None], rng, VIEW_NOISE)[0] for c in CAMERAS}
    if COVERED[0] <= tick < UNCOVERED:
        seen[COVERED[1]] = to_u8(0.08 * seen[COVERED[1]] / 255.0 + 0.03 * rng.standard_normal(shown.shape))
    return {**seen, MICROPHONE: flicker(clip, rng)}


def run(net, trace, img, digits, index, clips, bad_core, rng, quiet=False):
    for tick in range(TICKS):
        if tick == BAD_UPDATE[0]:
            net.corrupt(BAD_UPDATE[1], bad_core)
        down = {DEAD_CAMERA[1]} if tick >= DEAD_CAMERA[0] else set()
        links_down = {LINK[1]} if OUTAGE[0] <= tick < OUTAGE[1] else set()
        frozen = x[FROZEN[0]] if FROZEN[1] < tick <= FROZEN[2] else None
        x = inputs_at(tick, img["digits_test_X"][index[tick]], clips[tick], rng)
        if frozen is not None:                                 # camera 3's driver hands over the same frame again
            x[FROZEN[0]] = frozen
        record = net.step({s: v for s, v in x.items() if s not in down}, down=down, links_down=links_down,
                          check_canaries=tick > 0 and tick % CANARY_EVERY == 0)
        trace.add(record, {s: v for s, v in x.items() if s not in down}, truth=digits[tick])
        if tick % 100 == 0 and not quiet:
            print(f"  tick {tick}", flush=True)


def resolver_decision(tick):
    """The decision that reaches the network: the lowest-id active resolver on a link that is up."""
    for camera in RESOLVERS:
        resolver = tick["resolvers"][RESOLVER_ID[camera]]
        if resolver and resolver["role"] & ROLE_ACTIVE and LINK[camera] not in tick["links_down"]:
            return None if resolver["decision"] == NO_DECISION else resolver["decision"]
    return None


PHASES = ((0, COVERED[0]), (COVERED[0], UNCOVERED), (UNCOVERED, BAD_UPDATE[0]), (BAD_UPDATE[0], WRONG_SOUND),
          (WRONG_SOUND, TICKS))


def first_action(actions, action, sender):
    return next((a["tick"] for a in actions if a["action"] == action and a["sender"] == sender), None)


def measure(trace, tuning=Tuning()):
    """A run's numbers (accuracy in % per phase, event ticks) and checks, under names that stay the same across seeds."""
    ticks = trace.ticks
    actions = [a for t in ticks for a in t["actions"]]
    acting = [resolver_decision(t) for t in ticks]
    numbers = {}
    for a, b in PHASES:
        numbers[f"receiver accuracy, ticks {a}-{b}"] = 100 * float(np.mean([t["receiver"]["decision"] == t["truth"] for t in ticks[a:b]]))
    for a, b in PHASES:
        decided = [d == t["truth"] for d, t in zip(acting[a:b], ticks[a:b]) if d is not None]
        numbers[f"acting resolver's accuracy, ticks {a}-{b}"] = 100 * float(np.mean(decided)) if decided else None
    standby = RESOLVER_ID[RESOLVERS[1]]
    takeover = next((t["tick"] for t in ticks[OUTAGE[0]:OUTAGE[1]] if t["resolvers"][standby]["role"] & ROLE_ACTIVE), None)
    step_back = next((t["tick"] for t in ticks[OUTAGE[1]:]
                      if not any(u["resolvers"][standby]["role"] & ROLE_ACTIVE for u in ticks[t["tick"]:])), None)
    link = next((t["tick"] for t in ticks if t["receiver"]["link_alarm"]), None)
    numbers.update({
        "camera 2 quarantined at": first_action(actions, "quarantine", COVERED[1]),
        "camera 2 released at": first_action(actions, "release", COVERED[1]),
        "camera 1 rolled back at": first_action(actions, "rollback", BAD_UPDATE[1]),
        "camera 4 suspected at": next((t["tick"] for t in ticks if DEAD_CAMERA[1] in t["receiver"]["suspected"]), None),
        "first link alarm at": link,
        "camera 3 takes over at": takeover,
        "camera 3 steps back at": step_back})
    stuck = {s for t in ticks for s, n in t["nodes"].items() if n and n["card"]["flags"]["stuck"]}
    cross = [t["tick"] for t in ticks for c in CAMERAS if "cross" in (t["nodes"][c] or {}).get("fired", [])]
    checks = {
        "camera 2 quarantined": numbers["camera 2 quarantined at"] is not None,
        "no quarantine of a healthy camera": all(a["sender"] in (COVERED[1], FROZEN[0]) for a in actions if a["action"] == "quarantine"),
        "stuck input reported by camera 3 only": stuck == {FROZEN[0]},
        "camera 2 released after it is uncovered": (numbers["camera 2 released at"] or 0) > UNCOVERED,
        "camera 1 rolls back at once after the bad update": (numbers["camera 1 rolled back at"] or TICKS) <= BAD_UPDATE[0] + 1,
        "camera 4 suspected": numbers["camera 4 suspected at"] is not None,
        "link alarm for link 0 during its outage": any(set(t["receiver"]["link_alarm"]) & {c for c in CAMERAS if LINK[c] == 0}
                                                       for t in ticks[OUTAGE[0]:OUTAGE[1]]),
        "no link alarm before the outage": link is None or link >= OUTAGE[0],
        "heartbeats while the scene stays still": any(t["nodes"][c]["sent"] == KIND_HEARTBEAT
                                                       for t in ticks[STILL[0]:STILL[1]] for c in (1, 2)),
        "cross-modal alarm after the microphone hears something else": any(k >= WRONG_SOUND for k in cross),
        "camera 3 takes over as resolver during the link outage, and steps back within a heartbeat period after "
        "(when the run lasts that long)":
            takeover is not None and (step_back <= OUTAGE[1] + tuning.heartbeat_ticks if step_back is not None
                                      else len(ticks) <= OUTAGE[1] + tuning.heartbeat_ticks),
        "no cross-modal alarm before camera 3 freezes": not any(k < FROZEN[1] for k in cross)}
    return numbers, checks


def summary(trace, index):
    ticks = trace.ticks
    numbers, checks = measure(trace)
    scenes = len(set(index[:COVERED[0]].tolist()))
    sends = {c: sum(1 for t in ticks[:COVERED[0]] if t["nodes"][c]["sent"] == 1) for c in CAMERAS}
    print(f"send threshold: ports messages per scene before the first fault ({scenes} scenes): "
          + ", ".join(f"camera {c} {n / scenes:.1f}" for c, n in sends.items()))
    early = {s: [name for t in ticks[:COVERED[0]] for name in t["nodes"][s]["fired"]] for s in CAMERAS + (MICROPHONE,)}
    print("alarms before the first fault (none expected): " + ", ".join(f"node {s} {v or '-'}" for s, v in early.items()))
    for who in ("receiver", "acting resolver's"):
        print(f"{who} accuracy: " + ", ".join(f"ticks {a}-{b} " + ("-" if numbers[f'{who} accuracy, ticks {a}-{b}'] is None else
                                                                  f"{numbers[f'{who} accuracy, ticks {a}-{b}']:.0f}%")
                                              for a, b in PHASES))
    changes = [(t["tick"], r, t["resolvers"][r]["role"]) for k, t in enumerate(ticks) for r in RESOLVER_ID.values()
               if t["resolvers"][r] and k and ticks[k - 1]["resolvers"][r] and t["resolvers"][r]["role"] != ticks[k - 1]["resolvers"][r]["role"]]
    print("resolver role changes: " + "; ".join(f"{tick} resolver {r} {'active' if role & ROLE_ACTIVE else 'standby'}" for tick, r, role in changes))
    print("actions: " + "; ".join(f"{a['tick']} {a['action']} {a['sender']}" for t in ticks for a in t["actions"]))
    for s in CAMERAS + (MICROPHONE,):
        fired = {name: [t["tick"] for t in ticks if t["nodes"][s] and name in t["nodes"][s]["fired"]]
                 for name in ("novelty", "peer", "cross")}
        print(f"node {s}: first alarms " + ", ".join(f"{k} {v[0] if v else '-'}" for k, v in fired.items())
              + f"; sent {sum(1 for t in ticks if t['nodes'][s] and t['nodes'][s]['sent'] == 1)} ports, "
              f"{sum(1 for t in ticks if t['nodes'][s] and t['nodes'][s]['sent'] == 2)} heartbeats")
    print("events: " + ", ".join(f"{k} {v}" for k, v in numbers.items() if "accuracy" not in k))
    for name, ok in checks.items():
        print(f"  [{'ok' if ok else 'MISSING'}] {name}")


def simulate(seed, skew=False, standout=False, quiet=False, tuning=Tuning(), scene_ticks=SCENE_TICKS):
    """One run of the scenario: (trace, scene index per tick)."""
    rng = np.random.default_rng(seed)
    img, snd = data.images(), data.sound()
    members, receiver, bad_core, clips_for, held_out = build(img, snd, rng, tuning)
    phases = {m.id: float(r) for m, r in zip(members, np.random.default_rng(seed + 2).random(len(members)))} if skew else None
    net = Network(members, receiver, phases=phases, jitter=SKEW_JITTER if skew else 0.0, rng=np.random.default_rng(seed + 1),
                  blame_rule="standout" if standout else "first alarm",
                  liveness={"factor_q8": tuning.phi_q8, "quiet_periods": tuning.quiet_periods,
                            "expected_period_ms": tuning.heartbeat_ticks * TICK_MS})
    trace = Trace(net, classes=[str(d) for d in range(10)], receiver_position=RECEIVER_POSITION)
    digits, index = scenario(img, rng, scene_ticks)
    clips = clips_for(heard_digits(digits, index, rng), held_out)
    for k in range(1, TICKS):                                   # one utterance per scene, heard for as long as it stays
        if index[k] == index[k - 1]:
            clips[k] = clips[k - 1]
    for tick, text in ((COVERED[0], "câmera 2 tapada"), (UNCOVERED, "câmera 2 destapada"), (DEAD_CAMERA[0], "câmera 4 morre"),
                       (BAD_UPDATE[0], "câmera 1 recebe uma atualização de core defeituosa"),
                       (STILL[0], "a cena fica parada"), (STILL[1], "a cena volta a mudar"),
                       (FROZEN[1], "o driver da câmera 3 congela (a mesma imagem)"), (FROZEN[2], "câmera 3 volta a ver"),
                       (WRONG_SOUND, "microfone passa a ouvir outra coisa (TV na sala)"),
                       (OUTAGE[0], "link 0 cai"), (OUTAGE[1], "link 0 volta")):
        trace.event(tick, text)
    trace.event(0, "início: alarmes pré-calibrados no local (um valor por cena)")
    run(net, trace, img, digits, index, clips, bad_core, rng, quiet)
    return trace, index


def variant_name(skew, standout):
    return "_".join((["standout"] if standout else []) + (["skew"] if skew else []))


def main(seed=5, skew=False, standout=False):
    trace, index = simulate(seed, skew, standout)
    summary(trace, index)
    name = variant_name(skew, standout)
    out = OUT / name if name else OUT
    out.mkdir(parents=True, exist_ok=True)
    text = trace.to_json()
    (out / "trace.json").write_text(text)
    (out / "trace.js").write_text(f"window.N3_TRACE = {text};\n")
    print(f"wrote {out / 'trace.json'} ({len(text) / 1e6:.1f} MB) and trace.js")


def measured(args):
    seed, skew, standout = args
    return seed, measure(simulate(seed, skew, standout, quiet=True)[0])


def main_seeds(seeds, skew=False, standout=False):
    """The scenario over several seeds, in parallel: each measure's mean, spread and range, and how many seeds pass
    each check. One seed's phase accuracies move by about one scene (5 points), so comparisons need several."""
    with ProcessPoolExecutor(max_workers=min(len(seeds), os.cpu_count() or 1)) as pool:
        results = sorted(pool.map(measured, [(s, skew, standout) for s in seeds]))
    stats = summarise_runs([numbers for _, (numbers, _) in results])
    passed = {name: [s for s, (_, checks) in results if checks[name]] for name in results[0][1][1]}
    lines = [f"Scenario over seeds {seeds[0]}-{seeds[-1]} ({len(seeds)} runs" + (", skew" if skew else "")
             + (", standout blame" if standout else "") + ")", "", "| Measure | Mean | SD | Min | Max | Runs |", "| --- | --- | --- | --- | --- | --- |"]
    for key, st in stats.items():
        cells = ["-"] * 4 if st["n"] == 0 else [f"{st['mean']:.1f}", f"{st['sd']:.1f}", f"{st['min']:.0f}", f"{st['max']:.0f}"]
        lines.append(f"| {key} | " + " | ".join(cells) + f" | {st['n']} |")
    lines += ["", "| Check | Seeds that pass |", "| --- | --- |"]
    lines += [f"| {name} | {len(ok)} of {len(seeds)}" + ("" if len(ok) == len(seeds) else
                                                        f" (fails: {sorted(set(seeds) - set(ok))})") + " |" for name, ok in passed.items()]
    text = "\n".join(lines) + "\n"
    print(text)
    name = variant_name(skew, standout)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"seeds{'_' + name if name else ''}.md").write_text(text)
    (OUT / f"seeds{'_' + name if name else ''}.json").write_text(json.dumps({"seeds": list(seeds), "stats": stats, "passed": passed}, indent=1))
    print(f"wrote {OUT / ('seeds' + ('_' + name if name else '') + '.md')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="A one-minute scenario of a small N³ network (see the module docstring).")
    parser.add_argument("--skew", action="store_true", help="every node ticks at its own random phase")
    parser.add_argument("--standout", action="store_true", help='the "standout" blame rule instead of the first alarm')
    parser.add_argument("--seed", type=int, default=5, help="the seed of a single run (default 5); writes its trace")
    parser.add_argument("--seeds", type=int, metavar="N", help="run seeds 1..N in parallel and report statistics instead")
    args = parser.parse_args()
    if args.seeds:
        main_seeds(list(range(1, args.seeds + 1)), args.skew, args.standout)
    else:
        main(args.seed, args.skew, args.standout)
