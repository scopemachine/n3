"""Golden vectors: written once from the reference, then every implementation must reproduce them."""
import json
from pathlib import Path

import numpy as np
import pytest

from n3.bundle import write_bundle
from n3.conformance import FILES, check_vectors, run_slice, write_vectors
from n3.node import build_node
from n3.receiver import Receiver, fit_readout, pool, quantise_readout, sender_table
from n3.node import node_codes
from tests.test_core import random_trunk, smooth_images

COMMITTED = Path(__file__).resolve().parents[2] / "spec" / "vectors" / "slice_v1"


def small_case(n=12):
    experience = smooth_images(300)
    node = build_node(random_trunk(), experience)
    tables = (sender_table(1, 0, node.calibrations), sender_table(2, 0, node.calibrations))
    codes = node_codes(node, experience)
    y = np.arange(len(experience)) % 3
    blank = Receiver(tables, np.zeros((252, 3), np.int8), np.zeros(3, np.int32))
    receiver = Receiver(tables, *quantise_readout(*fit_readout(pool(blank, {1: codes, 2: codes}), y, 3)))
    inputs = np.stack([smooth_images(n, seed=5), smooth_images(n, seed=6)], 1)
    present = np.ones((n, 2), bool)
    present[1], present[2], present[3] = (True, False), (False, True), (False, False)
    return write_bundle(core=node.core, ports=node.ports), write_bundle(receiver=receiver), inputs, present


def test_run_slice_gives_every_stage_in_its_wire_type():
    node, receiver, inputs, present = small_case()
    out = run_slice(node, receiver, inputs, present, sender_ids=(1, 2))
    assert set(out) == set(FILES) - {"inputs", "present"}
    assert out["columnar"].shape == (12, 2, 216) and out["wide"].shape == (12, 2, 36) and out["messages"].shape == (12, 2, 138)
    assert out["features"].shape == (12, 252) and out["logits"].shape == (12, 3) and out["decisions"].shape == (12,)
    assert not out["features"][3].any()                                  # nobody present: the usual level
    assert (out["messages"][:, 1, 0] == 2).all()                         # sender id leads each message


def test_written_vectors_check_clean_and_any_changed_byte_is_caught(tmp_path):
    node, receiver, inputs, present = small_case()
    write_vectors(tmp_path, node, receiver, inputs, present, sender_ids=(1, 2), provenance={"source": "test"})
    assert check_vectors(tmp_path) == []
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["events"] == 12 and manifest["files"]["wide"]["dtype"] == "<i4"
    logits = bytearray((tmp_path / "logits.bin").read_bytes())
    logits[0] ^= 1
    (tmp_path / "logits.bin").write_bytes(bytes(logits))
    assert check_vectors(tmp_path) == ["logits"]


def test_the_committed_slice_vectors_still_hold():
    if not COMMITTED.exists():
        pytest.skip("spec/vectors/slice_v1 not generated yet")
    assert check_vectors(COMMITTED) == []
