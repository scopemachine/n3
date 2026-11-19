"""How much the scenario's results depend on the settings that are fixed numbers (spec/defaults.md): each setting at
about half and twice its default, the others at theirs, over seeds 1..N. A setting whose results stay within the
seeds' own spread is robust here; one that loses checks or moves the numbers far is fitted to this setup and has to
be derived or set per deployment (docs/N3_Beyond.md, section 10, step 3). With --held-out, the defaults instead run
on scenarios they were not tuned on: scenes much slower or faster than the 3 to 12 ticks of the scenario (step 4).

  tools/run.sh sweep python tools/sweep.py --seeds 5            (N3_CPUS sets the workers)
  tools/run.sh held_out python tools/sweep.py --seeds 5 --held-out

Writes out/sim/sweep.md and sweep.json (held_out.md and held_out.json with --held-out).
"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np

from n3.derive import alarm_for_reaction
from n3.sim import TICK_MS
from simulate import OUT, PHASES, SCENE_TICKS, Tuning, measure, simulate

BASE = Tuning()
# (setting, low, high): about ×0.5 and ×2; the alarm window stops at the spec's limit (32), k_sd is an integer.
SETTINGS = (
    ("send threshold θ", replace(BASE, theta=BASE.theta / 2), replace(BASE, theta=BASE.theta * 2)),
    ("heartbeat ticks", replace(BASE, heartbeat_ticks=BASE.heartbeat_ticks // 2), replace(BASE, heartbeat_ticks=BASE.heartbeat_ticks * 2)),
    ("alarm window", replace(BASE, alarm=replace(BASE.alarm, window=BASE.alarm.window // 2)), replace(BASE, alarm=replace(BASE.alarm, window=32))),
    ("alarm hold", replace(BASE, alarm=replace(BASE.alarm, hold=BASE.alarm.hold // 2)), replace(BASE, alarm=replace(BASE.alarm, hold=BASE.alarm.hold * 2))),
    ("alarm k sd", replace(BASE, alarm=replace(BASE.alarm, k_sd=2)), replace(BASE, alarm=replace(BASE.alarm, k_sd=6))),
    ("alarm calibrate", replace(BASE, alarm=replace(BASE.alarm, calibrate=BASE.alarm.calibrate // 2)),
     replace(BASE, alarm=replace(BASE.alarm, calibrate=BASE.alarm.calibrate * 2))),
    ("canary threshold", replace(BASE, canary_threshold=BASE.canary_threshold // 2), replace(BASE, canary_threshold=BASE.canary_threshold * 2)),
    ("liveness Φ", replace(BASE, phi_q8=BASE.phi_q8 // 2), replace(BASE, phi_q8=BASE.phi_q8 * 2)),
    ("link quiet periods", replace(BASE, quiet_periods=BASE.quiet_periods / 2), replace(BASE, quiet_periods=BASE.quiet_periods * 2)),
)
HELD_OUT = (("slow scenes", (20, 60)), ("fast scenes", (1, 3)))      # scene lengths in ticks; the default is SCENE_TICKS
REACTION_S = 25             # the tuned scenario's own reaction: its fitted window and hold take about 22 s of events


def event_rate(scene_ticks):
    """Values per second of a node's alarms on these scenes: one per scene change (a lower bound: θ gives 1.1 to 1.2
    ports messages per scene), as a deployment would measure during calibration."""
    return 1000 / (TICK_MS * (scene_ticks[0] + scene_ticks[1]) / 2)


def derived(scene_ticks):
    """The default settings with the alarm's window and hold derived for these scenes (spec/defaults.md)."""
    return replace(BASE, alarm=alarm_for_reaction(BASE.alarm, event_rate(scene_ticks), REACTION_S)[0])
EVENTS = ("camera 2 quarantined at", "camera 2 released at", "camera 4 suspected at", "first link alarm at", "camera 3 takes over at")
ACCURACY_MARGIN = 3.0       # points of mean receiver accuracy: about the seeds' own spread over 5 seeds


def value_of(setting, tuning):
    return {"send threshold θ": tuning.theta, "heartbeat ticks": tuning.heartbeat_ticks, "alarm window": tuning.alarm.window,
            "alarm hold": tuning.alarm.hold, "alarm k sd": tuning.alarm.k_sd, "alarm calibrate": tuning.alarm.calibrate,
            "canary threshold": tuning.canary_threshold, "liveness Φ": round(tuning.phi_q8 / 256 / np.log(10), 2),
            "link quiet periods": tuning.quiet_periods}[setting]


def one_run(job):
    label, seed, tuning, scene_ticks = job
    numbers, checks = measure(simulate(seed, quiet=True, tuning=tuning, scene_ticks=scene_ticks)[0], tuning)
    return label, seed, numbers, checks


def mean_accuracy(numbers):
    return float(np.mean([numbers[f"receiver accuracy, ticks {a}-{b}"] for a, b in PHASES]))


def aggregate(runs):
    """runs: [(numbers, checks)] of one variant -> its summary."""
    events = {}
    for name in EVENTS:
        values = [n[name] for n, _ in runs if n[name] is not None]
        events[name] = (float(np.mean(values)), len(values)) if values else (None, 0)
    failed = {}
    for _, checks in runs:
        for name, ok in checks.items():
            failed[name] = failed.get(name, 0) + (not ok)
    accuracy = [mean_accuracy(n) for n, _ in runs]
    return {"accuracy": float(np.mean(accuracy)), "accuracy_sd": float(np.std(accuracy)), "events": events, "failed": failed}


def verdict(variant, base):
    lost = [name for name, n in variant["failed"].items() if n > base["failed"][name]]
    worse = base["accuracy"] - variant["accuracy"] > ACCURACY_MARGIN
    return lost, ("sensitive" if lost or worse else "robust")


def cell(event, n_runs):
    """An event's mean tick; how many runs saw it when not all did."""
    mean, n = event
    return "never" if mean is None else f"{mean:.0f}" + ("" if n == n_runs else f" ({n} runs)")


def header(first_column, second_column):
    return ["| " + first_column + " | " + second_column + " | Verdict | Checks lost (runs failing / default's) | Accuracy % | "
            + " | ".join(e.replace(" at", "") for e in EVENTS) + " |",
            "| --- | --- | --- | --- | --- | " + " | ".join("---" for _ in EVENTS) + " |"]


def row(name, value, variant, base, n_runs):
    """One table row; variant is base itself for the reference row."""
    if variant is base:
        word, lost_text = "-", "-"
    else:
        lost, word = verdict(variant, base)
        lost_text = "; ".join(f"{c} ({variant['failed'][c]}/{base['failed'][c]})" for c in lost) or "-"
    return (f"| {name} | {value} | {word} | {lost_text} | {variant['accuracy']:.1f} ± {variant['accuracy_sd']:.1f} | "
            + " | ".join(cell(variant["events"][e], n_runs) for e in EVENTS) + " |")


def footer(base):
    failing = {name: n for name, n in base["failed"].items() if n}
    return ["", f"Checks the defaults already fail in some runs: {failing or 'none'}."]


def sweep_report(results, seeds):
    base, n = results["default"], len(seeds)
    lines = [f"Sensitivity sweep over seeds {seeds[0]}-{seeds[-1]}: each setting at about ×0.5 and ×2, the others at "
             f"their defaults. Robust: no check lost against the defaults and mean receiver accuracy within "
             f"{ACCURACY_MARGIN:.0f} points.", ""] + header("Setting", "Value") + [row("defaults", "-", base, base, n)]
    for setting, low, high in SETTINGS:
        lines += [row(setting, value_of(setting, low), results[f"{setting} low"], base, n),
                  row(setting, value_of(setting, high), results[f"{setting} high"], base, n)]
    return "\n".join(lines + footer(base)) + "\n"


def held_out_report(results, seeds):
    base, n = results["default"], len(seeds)
    lines = [f"The default settings on scenarios they were not tuned on, seeds {seeds[0]}-{seeds[-1]}. Same verdict rule "
             f"as the sweep, against the scenario they were tuned on.", ""] + header("Scenario", "Scene ticks")
    lines.append(row("tuned on", f"{SCENE_TICKS[0]}-{SCENE_TICKS[1]}", base, base, n))
    for name, (lo, hi) in HELD_OUT:
        alarm = derived((lo, hi)).alarm
        lines += [row(name, f"{lo}-{hi}", results[name], base, n),
                  row(f"{name}, alarm derived (window {alarm.window}, hold {alarm.hold})", f"{lo}-{hi}",
                      results[f"{name}, derived"], base, n)]
    return "\n".join(lines + footer(base)) + "\n"


def run_variants(variants, seeds):
    """variants: label -> (tuning, scene ticks); returns label -> aggregate over the seeds."""
    jobs = [(label, seed, tuning, scenes) for label, (tuning, scenes) in variants.items() for seed in seeds]
    runs = {label: [] for label in variants}
    with ProcessPoolExecutor(max_workers=int(os.environ.get("N3_CPUS", os.cpu_count() or 1))) as pool:
        for k, (label, seed, numbers, checks) in enumerate(pool.map(one_run, jobs), 1):
            runs[label].append((numbers, checks))
            print(f"  {k}/{len(jobs)} {label}, seed {seed}", flush=True)
    return {label: aggregate(r) for label, r in runs.items()}


def main(n_seeds, held_out):
    seeds = list(range(1, n_seeds + 1))
    variants = {"default": (BASE, SCENE_TICKS)}
    if held_out:
        for name, scenes in HELD_OUT:
            variants[name], variants[f"{name}, derived"] = (BASE, scenes), (derived(scenes), scenes)
    else:
        for setting, low, high in SETTINGS:
            variants[f"{setting} low"], variants[f"{setting} high"] = (low, SCENE_TICKS), (high, SCENE_TICKS)
    results = run_variants(variants, seeds)
    text = (held_out_report if held_out else sweep_report)(results, seeds)
    print(text)
    name = "held_out" if held_out else "sweep"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.md").write_text(text)
    (OUT / f"{name}.json").write_text(json.dumps({"seeds": seeds, "results": results}, indent=1))
    print(f"wrote {OUT / (name + '.md')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sensitivity of the scenario to its fixed settings.")
    parser.add_argument("--seeds", type=int, default=5, help="seeds 1..N per setting (default 5)")
    parser.add_argument("--held-out", action="store_true", help="the defaults on scenarios they were not tuned on")
    args = parser.parse_args()
    main(args.seeds, args.held_out)
