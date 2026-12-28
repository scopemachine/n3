"""The demo: n³'s adopted architecture on one device, built from a project's files (tools/demo/).

    tools/run.sh demo python tools/demo.py        # seeds 1-4: out/demo/summary.md; seed 1: trace.json, trace.js
    tools/run.sh demo python tools/demo.py --seeds 8

One board in a room: two light sensors (by the window, by the lamp), each read by two leaky-bank views (a quicker and
a slower bank), and two LEDs, a night light (on when the room is dark) and a reading light (on when it is too dim to
read), each decided by a reader of examples of all four views and corrected by a button. n³ builds the views, the readers
and the device's health from the project's files: tools/demo/n3.toml names the four views, each an instance of
n³'s own leaky bank (spec/deployment.md, "The intakes n³ ships"); the demo hands the build its recording.

Days are compressed: DAY ticks of the board's 100 ms stand for one day, with dawn, clouds, dusk and a lamp switched on
in the evening. Someone presses an LED's button when it has been wrong for NOTICE ticks (a light that lags a switch by
a second or two goes unnoticed), at most PRESSES a day.

    day 0-1       commissioning: the readers learn from the presses; health records each view's worth
    day DEATH     the lamp sensor breaks at midday: its wire open, it reads 0 from then on, which its views' stuck
                  rule takes for a dark room (0 is its resting reading); or shorted, it reads full scale (`bright`)
    that night    or the next (its slower view's means still settle through the scored half of that day), health
                  names the sensor and the device mutes its two views in both readers, which refit without them:
                  the LEDs read the window sensor alone
    day REPAIR    the wire is fixed at dawn; after two good nights the views are heard again

The same days are lived twice from each seed, with health and without, so what health saves shows as LED errors and
presses; a day's weather moves them as much, so the summary is over several seeds. Each night the readers refit
(decision 44) in both.
"""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from n3e.runtime import Device, View, Reader
from n3e.project import build_project
from n3e.runtime import NO_DECISION, SENT_NOTHING

HERE = Path(__file__).resolve().parent
DEPLOYMENT = HERE / "demo" / "n3.toml"
OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "demo"

DAY, DAYS, DEATH, REPAIR = 6000, 12, 4, 8              # ticks a day; days lived; the sensor dies, and is repaired
DEATH_AT = 0.55                                        # of the day: midday, after the morning's clouds
FAULTS = {"dark": 0, "bright": 4095}                   # the broken sensor's reading: its wire open, or shorted
NOTICE, PRESSES = 100, 8                               # a wrong LED noticed after 10 s; presses a day at most per LED
DARK, DIM = 0.12, 0.3                                  # the room's level below which each LED should be on
SENSORS = ("light-window", "light-lamp")
OUTPUTS = ("night-light", "reading-light")
RECORDING_DAYS, EVERY = 2, 10                          # the project's recording; the trace keeps every 10th tick


# --- the room -------------------------------------------------------------------------------------------------------

def room(days, rng):
    """Per tick: the room's level (0-1), each sensor's reading (0-4095) and whether the lamp is on."""
    n = days * DAY
    phase = np.arange(n) % DAY / DAY
    daylight = np.clip(np.sin(np.pi * (phase - 0.25) / 0.5), 0, None) ** 0.7
    clouds = np.empty(n)
    c, follow = 0.0, np.exp(-1 / (DAY / 30))
    for t in range(n):
        c = follow * c + np.sqrt(1 - follow ** 2) * rng.normal()
        clouds[t] = c
    sky = daylight * (0.78 + 0.22 * np.tanh(clouds))
    lamp = np.zeros(n, bool)
    for day in range(days):
        on, off = day * DAY + int(DAY * rng.uniform(0.70, 0.76)), day * DAY + int(DAY * rng.uniform(0.90, 0.95))
        lamp[on:off] = True
    level = np.clip(0.02 + 0.85 * sky + 0.35 * lamp, 0, 1)
    window = 0.01 + 0.95 * sky + 0.10 * lamp + 0.004 * rng.normal(size=n)
    by_lamp = 0.01 + 0.45 * sky + 0.60 * lamp + 0.004 * rng.normal(size=n)
    readings = np.rint(np.clip(np.stack([window, by_lamp], 1), 0, 1) * 4095).astype(np.int64)
    return level, readings, lamp


def wishes(level):
    return np.stack([level < DARK, level < DIM], 1).astype(np.int64)


# --- the device, built from the file --------------------------------------------------------------------------------

def build_device(recording, with_health):
    """The device built from the project's files, fitted on `recording` (ticks x sensors), from its bundles, and its
    views' parts."""
    (built,) = build_project(DEPLOYMENT, recordings={s: recording[:, k] for k, s in enumerate(SENSORS)}, day_ticks=DAY)
    bundles = built.bundles()
    device = Device(built.device_id, [View(bundles[p.name]) for p in built.views],
                    [Reader(bundles[p.name]) for p in built.readers], built.health if with_health else None, DAY)
    return device, built.views


# --- a life ---------------------------------------------------------------------------------------------------------

def live(with_health, seed=1, fault="dark"):
    """The days lived once: per tick the LEDs' decisions and presses (both every tick, kept every EVERY-th), per day
    the errors and presses, per night health's report; per view, its code every EVERY-th tick and the ticks it sent."""
    recording = room(RECORDING_DAYS, np.random.default_rng(seed + 1000))[1]
    device, views = build_device(recording, with_health)
    level, readings, lamp = room(DAYS, np.random.default_rng(seed))
    dead = DEATH * DAY + int(DEATH_AT * DAY)
    readings[dead:REPAIR * DAY, SENSORS.index("light-lamp")] = FAULTS[fault]
    wish = wishes(level)
    readers = list(device.readers.values())
    decided = np.zeros((len(level), len(OUTPUTS)), np.int64)
    pressed, nights = [], []
    codes, sent = {p.sender_id: [] for p in views}, {p.sender_id: [] for p in views}
    streak, today = [0] * len(OUTPUTS), [0] * len(OUTPUTS)
    for t in range(len(level)):
        frames = {p.sender_id: np.full((1, 1), p.parts.sampler.sample(readings[t, SENSORS.index(p.input)]), np.uint8)
                  for p in views}
        tick = device.step(frames)
        if tick.night:
            nights.append(night(tick.night.health, t // DAY - 1))
            today = [0] * len(OUTPUTS)
        for s in codes:
            if tick.views[s].sent != SENT_NOTHING:
                sent[s].append(t)
            if t % EVERY == 0:
                codes[s].append(device.views[s].code)
        for k, reader in enumerate(readers):
            decision = reader.decision
            decided[t, k] = 0 if decision == NO_DECISION else decision
            streak[k] = streak[k] + 1 if decided[t, k] != wish[t, k] else 0
            if streak[k] >= NOTICE and today[k] < PRESSES:
                streak[k] = 0
                if reader.wrong():
                    today[k] += 1
                    pressed.append((t, k))
    nights.append(night(device.step(frames).night.health, DAYS - 1))     # the last night, at the next dawn
    return {"health": with_health, "fault": fault, "level": level, "readings": readings, "lamp": lamp, "wish": wish,
            "decided": decided, "pressed": pressed, "nights": nights, "dead": dead, "codes": codes, "sent": sent,
            "views": [{"sender": p.sender_id, "input": p.input, "bank": p.name.rsplit("-", 1)[1]} for p in views]}


def night(report, day):
    if report is None:
        return {"day": day, "views": [], "named": [], "muted": [], "unmuted": []}
    return {"day": day, "named": list(report.named), "muted": list(report.muted), "unmuted": list(report.unmuted),
            "views": [{"sender": n.sender, "input": n.input, "worth": n.worth, "inward": n.inward,
                       "between": n.between, "flagged": n.flagged, "damaged": n.damaged, "muted": n.muted,
                       "baseline": n.baseline, "severity": n.severity} for n in report.views]}


# --- what it shows --------------------------------------------------------------------------------------------------

def daily(life):
    """Per day and LED: the share of ticks it was wrong (%), and the presses."""
    wrong = (life["decided"] != life["wish"]).reshape(DAYS, DAY, len(OUTPUTS)).mean(1) * 100
    presses = np.zeros((DAYS, len(OUTPUTS)), np.int64)
    for t, k in life["pressed"]:
        presses[t // DAY, k] += 1
    return wrong, presses


def checks(with_health, without):
    """The story, as checks: named the night it died or the next; muted, then heard again after the repair; the LEDs
    keep working (from the mute until the repair, wrong no more than in the days before the death, and less than
    without health); no false name before the death or after the repair."""
    named = [n["day"] for n in with_health["nights"] if "light-lamp" in n["named"]]
    muted = [n["day"] for n in with_health["nights"] if n["muted"]]
    unmuted = [n["day"] for n in with_health["nights"] if n["unmuted"]]
    falsely = [n["day"] for n in with_health["nights"] if n["named"] and not DEATH <= n["day"] < REPAIR]
    wrong, _ = daily(with_health)
    wrong_without, _ = daily(without)
    first_mute = muted[0] if muted else DAYS
    before = wrong[2:DEATH].mean()
    muted_days = slice(first_mute + 1, REPAIR)
    return {
        "named within a night of the death": bool(named) and named[0] in (DEATH, DEATH + 1),
        "its two views muted when named": muted[:1] == named[:1],
        "heard again after the repair": bool(unmuted) and REPAIR + 1 <= unmuted[0] <= REPAIR + 3,
        "no sensor named falsely": not falsely,
        "the LEDs keep working while it is muted": bool(wrong[muted_days].size)
                                                   and wrong[muted_days].mean() <= max(2 * before, before + 1),
        "health spares errors while it is dead": bool(wrong[muted_days].size)
                                                 and wrong[muted_days].mean() < wrong_without[muted_days].mean(),
    }


def summary(by_seed, fault):
    """`by_seed`: per seed, its two lives (with health, without). The days' means over the seeds, and each check's seeds."""
    seeds = sorted(by_seed)
    days = [[daily(life) for life in by_seed[seed]] for seed in seeds]
    wrong = np.array([[d[0] for d in pair] for pair in days])           # seed, arm, day, output
    presses = np.array([[d[1] for d in pair] for pair in days])
    lines = [f"## The lamp sensor fails {fault} (reads {FAULTS[fault]})", "",
             f"{DAYS} days of {DAY} ticks, seeds {seeds[0]}-{seeds[-1]}; the lamp sensor dies on day {DEATH} at "
             f"{DEATH_AT:.0%} of the day and is repaired at dawn of day {REPAIR}. Wrong: the share of the day's ticks "
             "an LED was wrong (%), the mean over the seeds; presses: the mean a day, both LEDs.", "",
             "| day | " + " | ".join(f"{o} wrong (health / none)" for o in OUTPUTS) + " | presses (health / none) | "
             f"seed {seeds[0]}: health that night |", "| --- |" + " --- |" * (len(OUTPUTS) + 2)]
    for day in range(DAYS):
        n = by_seed[seeds[0]][0]["nights"][day]
        said = "; ".join([f"named {', '.join(n['named'])}"] * bool(n["named"]) +
                         [f"muted {n['muted']}"] * bool(n["muted"]) + [f"heard again {n['unmuted']}"] * bool(n["unmuted"]))
        worth = ", ".join(f"{x['sender']}: {x['worth'] / 65536:.2f}" if x["worth"] is not None else f"{x['sender']}: -"
                          for x in n["views"])
        mean_wrong, mean_presses = wrong[:, :, day].mean(0), presses[:, :, day].sum(-1).mean(0)
        lines.append(f"| {day} | " + " | ".join(f"{mean_wrong[0, k]:.2f} / {mean_wrong[1, k]:.2f}"
                                                 for k in range(len(OUTPUTS)))
                     + f" | {mean_presses[0]:.1f} / {mean_presses[1]:.1f} | {said or 'nothing'} (worth {worth}) |")
    spans = {"before the death (days 2-3)": slice(2, DEATH), f"dead, before the mute (days {DEATH}-{DEATH + 1})":
             slice(DEATH, DEATH + 2), f"muted (days {DEATH + 2}-{REPAIR - 1})": slice(DEATH + 2, REPAIR),
             f"repaired (days {REPAIR}-{DAYS - 1})": slice(REPAIR, DAYS)}
    lines += ["", "| span | wrong, health | wrong, none | presses a day, health | presses a day, none |",
              "| --- | --- | --- | --- | --- |"]
    for name, span in spans.items():
        w, p = wrong[:, :, span].mean((0, 2, 3)), presses[:, :, span].sum(-1).mean((0, 2))
        lines.append(f"| {name} | {w[0]:.2f} | {w[1]:.2f} | {p[0]:.1f} | {p[1]:.1f} |")
    results = {seed: checks(*by_seed[seed]) for seed in seeds}
    lines += ["", "Checks (the seeds each holds in):", ""]
    for name in results[seeds[0]]:
        held = [seed for seed in seeds if results[seed][name]]
        lines.append(f"- {len(held)} of {len(seeds)}: {name}" + (f" (not seeds {sorted(set(seeds) - set(held))})"
                                                                  if len(held) < len(seeds) else ""))
    return "\n".join(lines) + "\n"


def trace(lives):
    """What the viewer draws (tools/viewer/demo.html): every EVERY-th tick of both lives, the presses and the nights."""
    keep = slice(None, None, EVERY)
    first = lives[0]
    return {"day": DAY, "days": DAYS, "every": EVERY, "death": first["dead"], "repair": REPAIR * DAY,
            "sensors": list(SENSORS), "outputs": list(OUTPUTS),
            "views": [{**n, "codes": np.array(first["codes"][n["sender"]]).T.tolist(), "sent": first["sent"][n["sender"]]}
                      for n in first["views"]],
            "level": np.round(first["level"][keep], 3).tolist(), "readings": first["readings"][keep].T.tolist(),
            "lamp": first["lamp"][keep].astype(int).tolist(), "wish": first["wish"][keep].T.tolist(),
            "lives": [{"health": life["health"], "decided": life["decided"][keep].T.tolist(),
                       "pressed": life["pressed"], "nights": life["nights"]} for life in lives]}


def main(seeds):
    runs = [(arm, seed, fault) for fault in FAULTS for seed in seeds for arm in (True, False)]
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        lives = list(pool.map(live, *zip(*runs)))
    by_fault = {fault: {seed: [life for (_, s, f), life in zip(runs, lives) if (s, f) == (seed, fault)]
                        for seed in seeds} for fault in FAULTS}
    OUT.mkdir(parents=True, exist_ok=True)
    text = "# n³ demo: one board, two light sensors, two LEDs\n\n" + "\n".join(
        summary(by_fault[fault], fault) for fault in FAULTS)
    (OUT / "summary.md").write_text(text)
    data = json.dumps({fault: trace(by_fault[fault][seeds[0]]) for fault in FAULTS}, separators=(",", ":"))
    (OUT / "trace.json").write_text(data)
    (OUT / "trace.js").write_text(f"window.N3_DEMO = {data};\n")
    print(text)
    print(f"wrote {OUT}/summary.md, and seed {seeds[0]}'s trace.json ({len(data) / 1e6:.1f} MB) and trace.js")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seeds", type=int, default=4, help="seeds 1 to N")
    args = parser.parse_args()
    main(range(1, args.seeds + 1))
