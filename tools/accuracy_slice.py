"""Milestone 2: what do the integer conv front and the integer receiver cost against float?

    tools/run.sh accuracy_slice python tools/accuracy_slice.py

One view, one receiver reading its 252 values, per task. The same unsigned-byte inputs go through four pipelines:
  float            float core -> float port values -> standardise -> float readout
  float + v0       float core -> int4 codes by the real rule -> float readout        (what the experiments ran)
  int8 core        integer core -> integer codes -> integer standardisation -> float readout
  all integer      as above with the int8 readout: what a device computes (spec/arithmetic.md)
Data: the fixtures. Digits: 10,000 training digits, the 1,000 test digits; Latin, shapes, Greek and counting: a
random 80/20 split of their 5,000 items; spoken digits on the sound core, with the first speaker held out. These
are not the experiments' protocols (no held-out fonts, no few-shot budgets); only the differences between columns
matter.
"""
import json
import os
from pathlib import Path

import numpy as np

import data
from n3e.intakes.conv import export_view, float_ports
from n3e.message import CODE_MAX, fit_calibration
from n3e.view import view_codes
from n3e.receiver import Receiver, decide, fit_readout, quantise_readout, sender_table, standardise

OUT = Path(os.environ.get("N3_OUT", "/work/n3/out"))
EXPERIENCE, TEST_SHARE = 2000, 0.2
ACT_PERCENTILES = (100.0, 99.99)
PIPELINES = ("float", "float + v0", "int8 core") + tuple(f"all integer (act {p:g})" for p in ACT_PERCENTILES)


def image_tasks():
    img = data.images()
    rng = np.random.default_rng(0)
    tasks = {"digits": (img["digits_X"], img["digits_y"], img["digits_test_X"], img["digits_test_y"])}
    for name in ("latin", "shapes", "greek", "counting"):
        x, y = img[f"{name}_X"], img[f"{name}_y"]
        order = rng.permutation(len(x))
        cut = int(len(x) * TEST_SHARE)
        tasks[name] = (x[order[cut:]], y[order[cut:]], x[order[:cut]], y[order[:cut]])
    return data.imagery_core()[0], img["digits_X"][:EXPERIENCE], tasks


def sound_task():
    snd = data.sound()
    held_out = sorted(set(snd["speakers"]))[0]
    test = snd["speakers"] == held_out
    return data.sound_core(), snd["X"][~test], {
        f"spoken digits ({held_out} held out)": (snd["X"][~test], snd["y"][~test], snd["X"][test], snd["y"][test])}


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
    views = {p: export_view(trunk, experience, act_percentile=p) for p in ACT_PERCENTILES}
    tables = {p: sender_table(1, 0, view.calibrations) for p, view in views.items()}
    rows = {}
    for name, (x_tr, y_tr, x_te, y_te) in tasks.items():
        classes = int(y_tr.max()) + 1
        row = {"float": accuracy(plain(x_tr), y_tr, plain(x_te), y_te, classes)[0],
               "float + v0": accuracy(coded(x_tr)[0], y_tr, coded(x_te)[0], y_te, classes)[0]}
        for p, view in views.items():
            z_tr, codes_te = standardise(tables[p], view_codes(view, x_tr)), view_codes(view, x_te)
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
    lines = ["# Slice accuracy: float against integer (accuracy %, one view, one receiver)", "",
             "| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for name, r in rows.items():
        lines.append(f"| {name} | {r['classes']} | {r['test']:,} | " + " | ".join(f"{100 * r[k]:.1f}" for k in head[3:]) + " |")
    (OUT / "accuracy_slice.md").write_text("\n".join(lines) + "\n")
    (OUT / "accuracy_slice.json").write_text(json.dumps(rows, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
