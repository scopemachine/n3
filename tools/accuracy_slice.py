"""Milestone 2: what do the integer core and the integer receiver cost against float?

    tools/run.sh accuracy_slice python tools/accuracy_slice.py

One node, one receiver reading its 252 values, per task. The same unsigned-byte inputs go through four pipelines:
  float            float core -> float port values -> standardise -> float readout
  float + v0       float core -> int4 codes by the real rule -> float readout        (what the experiments ran)
  int8 core        integer core -> integer codes -> integer standardisation -> float readout
  all integer      as above with the int8 readout: what a device computes (spec/arithmetic.md)
Tasks: the E0 image tasks on the developed core of seed 0 (digits: its own test set; Latin, shapes, Greek and
counting: a random 80/20 split), and spoken digits on the sound core of fold 0 (held-out speaker). These are not
the experiments' protocols (no held-out fonts, no few-shot budgets); only the differences between columns matter.
"""
import json
import os
from pathlib import Path

import numpy as np

from n3.core import float_ports, load_trunk
from n3.message import CODE_MAX, fit_calibration
from n3.node import build_node, node_codes
from n3.receiver import Receiver, decide, fit_readout, quantise_readout, sender_table, standardise

EVIDENCE = Path(os.environ.get("N3_EVIDENCE_DIR", "/work/evidence"))
OUT = Path(os.environ.get("N3_OUT", "/work/n3/out"))
EXPERIENCE, MAX_TRAIN, TEST_SHARE = 2000, 20000, 0.2
ACT_PERCENTILES = (100.0, 99.99)
PIPELINES = ("float", "float + v0", "int8 core") + tuple(f"all integer (act {p:g})" for p in ACT_PERCENTILES)


def to_u8(x):
    return np.rint(np.clip(x, 0.0, 1.0) * 255).astype(np.uint8)


def image_tasks():
    t = np.load(EVIDENCE / "tasks.npz")
    rng = np.random.default_rng(0)
    tasks = {"digits": (to_u8(t["digits_X"]), t["digits_Y"], to_u8(t["digits_Xte"]), t["digits_yte"])}
    for name, key in (("Latin", "latin"), ("shapes", "shapes"), ("Greek", "greek"), ("counting", "count")):
        x, y = to_u8(t[f"{key}_X"]), t[f"{key}_Y"]
        y = np.unique(y, return_inverse=True)[1]
        order = rng.permutation(len(x))
        cut = int(len(x) * TEST_SHARE)
        tasks[name] = (x[order[cut:]], y[order[cut:]], x[order[:cut]], y[order[:cut]])
    experience = tasks["digits"][0][rng.choice(len(tasks["digits"][0]), EXPERIENCE, replace=False)]
    trunk = list(np.load(EVIDENCE / "e0" / "developed" / "trunk_seed0.npy", allow_pickle=True))
    return trunk, experience, tasks


def sound_task():
    d = np.load(EVIDENCE / "e1b" / "sound_filled.npz")
    held_out = sorted(set(d["speakers"]))[0]
    test = d["speakers"] == held_out
    x = to_u8(d["X"])
    return load_trunk(EVIDENCE / "e1b" / "cores" / "fold0_native.npz"), x[~test], {
        f"spoken digits ({held_out} held out)": (x[~test], d["y"][~test], x[test], d["y"][test])}


def accuracy(z_train, y_train, z_test, y_test, n_classes):
    w, b = fit_readout(z_train, y_train, n_classes)
    return float(np.mean((z_test / 64 @ w + b).argmax(1) == y_test)), (w, b)


def float_features(trunk, experience):
    """(plain, through v0 codes): functions from inputs to standardised features in 1/64."""
    cals = [fit_calibration(v) for v in float_ports(trunk, experience / 255.0)]

    def plain(x):
        return 64 * np.hstack([(v - c.mean) / c.spread for v, c in zip(float_ports(trunk, x / 255.0), cals)])

    def coded(x):
        codes = [np.clip(np.rint(v / c.scale * CODE_MAX), 0, CODE_MAX) for v, c in zip(float_ports(trunk, x / 255.0), cals)]
        return 64 * np.hstack([(k * c.scale / CODE_MAX - c.mean) / c.spread for k, c in zip(codes, cals)]), np.hstack(codes)
    return plain, coded


def evaluate(trunk, experience, tasks):
    plain, coded = float_features(trunk, experience)
    nodes = {p: build_node(trunk, experience, act_percentile=p) for p in ACT_PERCENTILES}
    tables = {p: sender_table(1, 0, node.calibrations) for p, node in nodes.items()}
    rows = {}
    for name, (x_tr, y_tr, x_te, y_te) in tasks.items():
        if len(x_tr) > MAX_TRAIN:
            keep = np.random.default_rng(1).choice(len(x_tr), MAX_TRAIN, replace=False)
            x_tr, y_tr = x_tr[keep], y_tr[keep]
        classes = int(y_tr.max()) + 1
        row = {"float": accuracy(plain(x_tr), y_tr, plain(x_te), y_te, classes)[0],
               "float + v0": accuracy(coded(x_tr)[0], y_tr, coded(x_te)[0], y_te, classes)[0]}
        for p, node in nodes.items():
            z_tr, codes_te = standardise(tables[p], node_codes(node, x_tr)), node_codes(node, x_te)
            z_te = standardise(tables[p], codes_te)
            acc, (w, b) = accuracy(z_tr, y_tr, z_te, y_te, classes)
            if p == ACT_PERCENTILES[0]:
                row["int8 core"] = acc
                row["codes equal to float + v0"] = float(np.mean(codes_te == coded(x_te)[1]))
                row["codes within 1"] = float(np.mean(np.abs(codes_te - coded(x_te)[1]) <= 1))
            receiver = Receiver((tables[p],), *quantise_readout(w, b))
            row[f"all integer (act {p:g})"] = float(np.mean(decide(receiver, z_te)[0] == y_te))
        rows[name] = {**row, "train": len(x_tr), "test": len(x_te), "classes": classes}
        print(f"{name}: " + ", ".join(f"{k} {100 * row[k]:.1f}" for k in PIPELINES), flush=True)
    return rows


def main():
    rows = {**evaluate(*image_tasks()), **evaluate(*sound_task())}
    head = ["task", "classes", "test items"] + list(PIPELINES) + ["codes equal to float + v0", "codes within 1"]
    lines = ["# Slice accuracy: float against integer (accuracy %, one node, one receiver)", "",
             "| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for name, r in rows.items():
        lines.append(f"| {name} | {r['classes']} | {r['test']:,} | " + " | ".join(f"{100 * r[k]:.1f}" for k in head[3:]) + " |")
    (OUT / "accuracy_slice.md").write_text("\n".join(lines) + "\n")
    (OUT / "accuracy_slice.json").write_text(json.dumps(rows, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
