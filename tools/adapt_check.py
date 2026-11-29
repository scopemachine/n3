"""Does n3's protected adaptation reproduce E1c, and what does it leave the network? (fold 0: speaker george)

    tools/run.sh adapt_check python tools/adapt_check.py

The developed imagery front (seed 0) adapts to spoken digits (filled log-mel, 2,500 clips of the other speakers;
test: george's 500), 1,000 steps at lr 3e-4, with all layers or conv2 only plastic, without protection or with
self-distillation (strength 1, temperature 2). Measured:
  float     sound accuracy of the new head; the old heads (digits, Latin, shapes) before and after, as E1c did
  integer   the adapted front quantised with the old activation scales: the old heads' accuracy, and the canary
            drift (5 canaries per old task) against the alarm threshold
  receiver  a digits receiver fitted on the old front's messages, reading the adapted front's: without a shim, with
            the affine shim fitted on 5 anchors (the digits canaries) folded into its table, with the same shim sent
            as the node's calibration update (fragments, then the table rebuilt from them), and refitted (the
            reference E2c used)
E1c fold 0 at 1,000 steps (full plasticity): sound 53.0 / 50.0 %, mean old-head loss 1.6 / 56.3 points
(self-distillation / none). E1c's old-task test sets were held out from development; the fixtures' Latin and shapes
items are a random sample, some of which the front developed on, so losses here can only be smaller.
"""
import json
import os
import time
from pathlib import Path

import numpy as np

import data
from n3.adapt import adapt, init_head, protected_adapt
from n3.plugins.conv import adaptation_calibration, adapted_node, export_node, fit_adaptation_shim, float_ports
from n3.head import quantise_head
from n3.maintain import DRIFT_THRESHOLD, canary_drift, record_canaries
from n3.calibration import apply_fragment, fragments, parse_fragment
from n3.message import KIND_CALIBRATION, SENDER_NODE, Header
from n3.node import node_codes
from n3.receiver import Receiver, SenderTable, decide, fit_readout, quantise_readout, sender_table, standardise
from n3.shim import shim_table

OUT = Path(os.environ.get("N3_OUT", "/work/n3/out"))
OLD_TASKS, CANARIES, EXPERIENCE, RECEIVER_TRAIN, SEED = ("digits", "latin", "shapes"), 5, 2000, 5000, 0
E1C_FOLD0 = {"self-distillation": {"sound": 53.0, "loss": 1.6}, "none": {"sound": 50.0, "loss": 56.3}}


def old_test_sets(img):
    return {"digits": (img["digits_test_X"], img["digits_test_y"]), "latin": (img["latin_X"], img["latin_y"]),
            "shapes": (img["shapes_X"], img["shapes_y"])}


def float_accuracy(trunk, head, x, y):
    col, _ = float_ports(trunk, x / 255.0)
    return float(np.mean((col @ head[0] + head[1]).argmax(1) == y))


def integer_accuracy(node, head, x, y):
    from n3.front import run_front
    from n3.head import head_logits
    return float(np.mean(head_logits(head, run_front(node.front, x)[0]).argmax(1) == y))


def receiver_check(old, new, img, anchors):
    """A digits receiver fitted on the old front's messages, reading the adapted front's."""
    table = sender_table(1, 0, old.calibrations)
    x_tr, y_tr = img["digits_X"][:RECEIVER_TRAIN], img["digits_y"][:RECEIVER_TRAIN]
    x_te, y_te = img["digits_test_X"], img["digits_test_y"]

    def receiver(node, t):
        return Receiver((t,), *quantise_readout(*fit_readout(standardise(t, node_codes(node, x_tr)), y_tr, 10)))

    def accuracy(r, node, t):
        return float(np.mean(decide(r, standardise(t, node_codes(node, x_te)))[0] == y_te))
    fitted = receiver(old, table)
    shimmed = shim_table(table, fit_adaptation_shim(old, new, anchors))
    update = fragments(Header(1, SENDER_NODE, 0, 0, KIND_CALIBRATION, 0), 2, adaptation_calibration(old, new, anchors))
    heard = table
    for data in update:
        heard = apply_fragment(heard, *parse_fragment(data)[1:])
    return {"old front": accuracy(fitted, old, table), "adapted, no shim": accuracy(fitted, new, table),
            "adapted, shim in the table": accuracy(fitted, new, shimmed),
            "adapted, shim as calibration update": accuracy(fitted, new, heard),
            "adapted, receiver refitted": accuracy(receiver(new, table), new, table)}


def main():
    img, snd = data.images(), data.sound()
    trunk, heads = data.imagery_core_and_heads()
    test_sets = old_test_sets(img)
    held_out = snd["speakers"] == "george"
    x_tr, y_tr, x_te, y_te = snd["X"][~held_out], snd["y"][~held_out], snd["X"][held_out], snd["y"][held_out]
    old = export_node(trunk, img["digits_X"][:EXPERIENCE])
    int_heads = {t: quantise_head(*heads[t], old.plugin_data[-1]) for t in OLD_TASKS}
    canaries = {t: record_canaries(old.front, int_heads[t], test_sets[t][0][-CANARIES:]) for t in OLD_TASKS}
    before = {t: float_accuracy(trunk, heads[t], *test_sets[t]) for t in OLD_TASKS}
    before_int = {t: integer_accuracy(old, int_heads[t], *test_sets[t]) for t in OLD_TASKS}
    print(f"before: float {before}, integer {before_int}", flush=True)
    rows = {}
    for plasticity in ("all", "conv2"):
        for method in ("self-distillation", "none"):
            start = time.time()
            if method == "none":
                moved, head = adapt(trunk, init_head(10, SEED), x_tr, y_tr, plasticity=plasticity, seed=SEED)
            else:
                moved, head = protected_adapt(trunk, heads, x_tr, y_tr, 10, plasticity=plasticity, seed=SEED)
            seconds = time.time() - start
            new = adapted_node(old, moved)
            after = {t: float_accuracy(moved, heads[t], *test_sets[t]) for t in OLD_TASKS}
            after_int = {t: integer_accuracy(new, int_heads[t], *test_sets[t]) for t in OLD_TASKS}
            row = {"sound": float_accuracy(moved, head, x_te, y_te), "seconds": seconds,
                   "loss": {t: before[t] - after[t] for t in OLD_TASKS},
                   "loss integer": {t: before_int[t] - after_int[t] for t in OLD_TASKS},
                   "canary drift": {t: canary_drift(new.front, int_heads[t], canaries[t]) for t in OLD_TASKS},
                   "receiver": receiver_check(old, new, img, canaries["digits"].inputs)}
            rows[f"{plasticity} / {method}"] = row
            print(f"{plasticity} / {method} ({seconds:.0f} s): {json.dumps(row)}", flush=True)
    write_report(rows, before, before_int)


def pct(v):
    return f"{100 * v:.1f}"


def write_report(rows, before, before_int):
    lines = ["# Protected adaptation: n3 against E1c (fold 0, speaker george)", "",
             f"Old heads before adapting (float / integer): " + ", ".join(f"{t} {pct(before[t])} / {pct(before_int[t])}" for t in OLD_TASKS) + ".", "",
             "| plasticity / protection | sound % | old-head loss, float (digits / Latin / shapes) | mean | E1c fold 0 mean | "
             "old-head loss, integer | mean | canary drift /255 (alarm > 26) |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, r in rows.items():
        method = name.split(" / ")[1]
        ref = E1C_FOLD0[method]["loss"] if name.startswith("all") else "–"
        lines.append(f"| {name} | {pct(r['sound'])} | " + " / ".join(pct(v) for v in r["loss"].values())
                     + f" | {pct(np.mean(list(r['loss'].values())))} | {ref} | " + " / ".join(pct(v) for v in r["loss integer"].values())
                     + f" | {pct(np.mean(list(r['loss integer'].values())))} | " + " / ".join(str(v) for v in r["canary drift"].values()) + " |")
    keys = list(next(iter(rows.values()))["receiver"])
    lines += ["", "Digits receiver fitted on the old front's messages (integer, accuracy %):", "",
              "| plasticity / protection | " + " | ".join(keys) + " |", "|" + " --- |" * (len(keys) + 1)]
    lines += [f"| {name} | " + " | ".join(pct(r["receiver"][k]) for k in keys) + " |" for name, r in rows.items()]
    lines += ["", f"E1c fold 0 sound: {E1C_FOLD0['self-distillation']['sound']} % (self-distillation), "
              f"{E1C_FOLD0['none']['sound']} % (none). Canary alarm threshold {DRIFT_THRESHOLD} (E1c, float)."]
    (OUT / "adapt_check.md").write_text("\n".join(lines) + "\n")
    (OUT / "adapt_check.json").write_text(json.dumps({"before": before, "before_integer": before_int, "runs": rows}, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
