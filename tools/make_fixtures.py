"""Copy into fixtures/ the small part of the experiments' outputs that n3's tools need, so the repository depends
on nothing outside itself. Run once (and again only if the experiments change):

    tools/run.sh make_fixtures python tools/make_fixtures.py     # needs the evidence folder; writes out/fixtures/

Then copy out/fixtures/* to fixtures/. Everything is plain arrays (no pickle); images and spectrograms are stored
as the unsigned bytes a device's front end would deliver (round(255 × value)).
"""
import os
from pathlib import Path

import numpy as np

EVIDENCE = Path(os.environ.get("N3_EVIDENCE_DIR", "/work/evidence"))
OUT = Path(os.environ.get("N3_OUT", "/work/n3/out")) / "fixtures"
DIGITS_TRAIN, PER_TASK = 10_000, 5_000
TASKS = (("latin", "latin"), ("shapes", "shapes"), ("greek", "greek"), ("counting", "count"))


def to_u8(x):
    return np.rint(np.clip(x, 0.0, 1.0) * 255).astype(np.uint8)


def cores():
    """The developed imagery core (seed 0) with its three development heads, and the sound core of fold 0 (float32)."""
    trunk = np.load(EVIDENCE / "e0" / "developed" / "trunk_seed0.npy", allow_pickle=True)   # our own output: trusted
    heads = np.load(EVIDENCE / "e0" / "developed" / "heads_seed0.npy", allow_pickle=True).item()
    out = {f"imagery_conv{i + 1}_{k}": np.asarray(layer[k], np.float32) for i, layer in enumerate(trunk) for k in ("w", "b")}
    for task in ("digits", "latin", "shapes"):
        out.update({f"imagery_{task}_head_{k}": np.asarray(heads[task][k], np.float32) for k in ("w", "b")})
    with np.load(EVIDENCE / "e1b" / "cores" / "fold0_native.npz", allow_pickle=False) as f:
        out.update({f"sound_{name}": f[name].astype(np.float32) for name in ("conv1_w", "conv1_b", "conv2_w", "conv2_b")})
    return out


def images():
    """MNIST digits (a random 10,000 of the training pool, all 1,000 test digits) and up to 5,000 items of each
    other image task, at 14 × 14."""
    t = np.load(EVIDENCE / "tasks.npz", allow_pickle=False)
    rng = np.random.default_rng(0)
    pick = np.sort(rng.choice(len(t["digits_X"]), DIGITS_TRAIN, replace=False))
    out = {"digits_X": to_u8(t["digits_X"][pick]), "digits_y": t["digits_Y"][pick].astype(np.uint8),
           "digits_test_X": to_u8(t["digits_Xte"]), "digits_test_y": t["digits_yte"].astype(np.uint8)}
    for name, key in TASKS:
        x, y = t[f"{key}_X"], np.unique(t[f"{key}_Y"], return_inverse=True)[1]
        keep = np.sort(rng.choice(len(x), min(PER_TASK, len(x)), replace=False))
        out[f"{name}_X"], out[f"{name}_y"] = to_u8(x[keep]), y[keep].astype(np.uint8)
    return out


def sound():
    """FSDD spoken digits as the experiments' filled log-mel images (14 × 14), with labels and speakers."""
    with np.load(EVIDENCE / "e1b" / "sound_filled.npz", allow_pickle=False) as f:
        return {"X": to_u8(f["X"]), "y": f["y"].astype(np.uint8), "speakers": f["speakers"]}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, arrays in (("cores", cores()), ("images", images()), ("sound", sound())):
        np.savez_compressed(OUT / f"{name}.npz", **arrays)
        print(f"{name}.npz: {(OUT / f'{name}.npz').stat().st_size:,} bytes; " +
              ", ".join(f"{k} {v.shape}" for k, v in arrays.items()), flush=True)
