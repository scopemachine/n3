"""Write the slice's golden vectors from the developed imagery core (seed 0) and MNIST digits.

    tools/run.sh make_vectors python tools/make_vectors.py      # writes out/vectors/slice_v1; copy it to spec/vectors/

Two imagery senders run the same node bundle: sender 1 sees the digit, sender 2 sees it shifted one pixel with
sensor noise. The receiver averages them and reads the digit. 64 events: 56 test digits, then edge inputs (black,
white, checkerboard, noise); senders drop out in a fixed pattern so every pooling case occurs.
"""
import datetime
import os
from pathlib import Path

import numpy as np

from n3.bundle import write_bundle
from n3.conformance import run_slice, write_vectors
from n3.node import build_node, node_codes
from n3.receiver import Receiver, fit_readout, pool, quantise_readout, sender_table

EVIDENCE = Path(os.environ.get("N3_EVIDENCE_DIR", "/work/evidence"))
OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "vectors" / "slice_v1"
EXPERIENCE, TRAIN, DIGITS, NOISE, SENDERS = 2000, 5000, 56, 0.1, (1, 2)


def second_view(x_u8, rng):
    """The same scene through another camera: one pixel to the right, with sensor noise."""
    shifted = np.pad(x_u8, ((0, 0), (0, 0), (1, 0)))[:, :, :-1] / 255.0
    return np.rint(255 * np.clip(shifted + NOISE * rng.standard_normal(shifted.shape), 0, 1)).astype(np.uint8)


def edge_inputs(rng):
    checker = (255 * (np.indices((14, 14)).sum(0) % 2)).astype(np.uint8)
    return np.stack([np.zeros((14, 14), np.uint8), np.full((14, 14), 255, np.uint8), checker, 255 - checker]
                    + [rng.integers(0, 256, (14, 14)).astype(np.uint8) for _ in range(4)])


def main():
    rng = np.random.default_rng(0)
    t = np.load(EVIDENCE / "tasks.npz")
    to_u8 = lambda x: np.rint(np.clip(x, 0, 1) * 255).astype(np.uint8)  # noqa: E731
    pick = rng.choice(len(t["digits_X"]), EXPERIENCE + TRAIN, replace=False)
    experience, x_train, y_train = to_u8(t["digits_X"][pick[:EXPERIENCE]]), to_u8(t["digits_X"][pick[EXPERIENCE:]]), t["digits_Y"][pick[EXPERIENCE:]]
    trunk = list(np.load(EVIDENCE / "e0" / "developed" / "trunk_seed0.npy", allow_pickle=True))
    node = build_node(trunk, experience)
    tables = tuple(sender_table(s, 0, node.calibrations) for s in SENDERS)
    blank = Receiver(tables, np.zeros((252, 10), np.int8), np.zeros(10, np.int32))
    codes = {1: node_codes(node, x_train), 2: node_codes(node, second_view(x_train, rng))}
    receiver = Receiver(tables, *quantise_readout(*fit_readout(pool(blank, codes), y_train, 10)))

    first = np.concatenate([to_u8(t["digits_Xte"][:DIGITS]), edge_inputs(rng)])
    inputs = np.stack([first, second_view(first, rng)], 1)
    present = np.ones((len(inputs), 2), bool)
    present[3::8, 1], present[5::8, 0] = False, False
    present[7::16] = False
    node_bundle, receiver_bundle = write_bundle(core=node.core, ports=node.ports), write_bundle(receiver=receiver)
    write_vectors(OUT, node_bundle, receiver_bundle, inputs, present, SENDERS, provenance={
        "generator": "tools/make_vectors.py", "date": datetime.date.today().isoformat(), "arithmetic": "spec/arithmetic.md draft 1",
        "core": "experiments outputs/e0/developed/trunk_seed0.npy", "inputs": "tasks.npz digits_Xte[:56] + 8 edge inputs",
        "activation scale": "maximum over 2,000 training digits", "pipeline": "int8"})
    out = run_slice(node_bundle, receiver_bundle, inputs, present, SENDERS)
    both = present.all(1)[:DIGITS]
    print(f"wrote {OUT}: node bundle {len(node_bundle):,} B, receiver bundle {len(receiver_bundle):,} B, {len(inputs)} events")
    print(f"digits right: {np.mean(out['decisions'][:DIGITS] == t['digits_yte'][:DIGITS]) * 100:.1f}% of {DIGITS} "
          f"({np.mean(out['decisions'][:DIGITS][both] == t['digits_yte'][:DIGITS][both]) * 100:.1f}% with both senders present)")


if __name__ == "__main__":
    main()
