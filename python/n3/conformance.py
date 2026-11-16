"""Golden vectors for the vertical slice: the whole chain from input bytes to the receiver's decision.

A vector set is a folder with two bundles, raw little-endian arrays and a manifest (spec/vectors/README.md).
run_slice computes every stage from the bundles and the inputs alone, going through the message bytes, so a
runtime that reproduces the files has matched the reference at every step.
"""
import hashlib
import json
from pathlib import Path

import numpy as np

from n3.bundle import read_bundle
from n3.core import run_core
from n3.message import KIND_PORTS, NODE_IMAGERY, Header, build_message, encode_codes, parse_message
from n3.receiver import decide, pool

FILES = {"inputs": "u1", "present": "u1", "columnar": "u1", "wide": "<i4", "messages": "u1",
         "features": "<i2", "logits": "<i4", "decisions": "u1"}
SEQUENCE_START, TRACE_STEP = 65530, 257        # the sequence number wraps and both trace id bytes get used
NODE_BUNDLE, RECEIVER_BUNDLE, MANIFEST = "node.n3b", "receiver.n3b", "manifest.json"


def _header(sender_id, event):
    return Header(sender_id, NODE_IMAGERY, (SEQUENCE_START + event) % 65536, 0, KIND_PORTS, (event * TRACE_STEP) % 65536)


def run_slice(node_bundle, receiver_bundle, inputs, present, sender_ids):
    """inputs: (events, senders, h, w) unsigned bytes; present: (events, senders) bool. Every sender runs the node
    bundle on its own input; the receiver hears the senders present. Returns stage name -> array."""
    node, receiver = read_bundle(node_bundle), read_bundle(receiver_bundle).receiver
    columnar, wide, messages, heard = [], [], [], {}
    for k, sender_id in enumerate(sender_ids):
        units = run_core(node.core, inputs[:, k])
        codes = [encode_codes(port, u) for port, u in zip(node.ports, units)]
        sent = [build_message(_header(sender_id, e), [(p.port_id, c[e]) for p, c in zip(node.ports, codes)])
                for e in range(len(inputs))]
        parsed = [parse_message(m)[1] for m in sent]
        heard[sender_id] = np.stack([np.concatenate([ports[p.port_id] for p in node.ports]) for ports in parsed])
        columnar.append(units[0]); wide.append(units[1]); messages.append(np.frombuffer(b"".join(sent), np.uint8).reshape(len(sent), -1))
    features = pool(receiver, heard, {s: present[:, k] for k, s in enumerate(sender_ids)})
    decisions, logits = decide(receiver, features)
    return {"columnar": np.stack(columnar, 1), "wide": np.stack(wide, 1), "messages": np.stack(messages, 1),
            "features": features, "logits": logits, "decisions": decisions}


def _as_bytes(name, array):
    dtype = np.dtype(FILES[name])
    if np.asarray(array).min() < np.iinfo(dtype).min or np.asarray(array).max() > np.iinfo(dtype).max:
        raise OverflowError(f"{name} does not fit {dtype}")
    return np.ascontiguousarray(array, dtype).tobytes()


def write_vectors(folder, node_bundle, receiver_bundle, inputs, present, sender_ids, provenance):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {"inputs": inputs, "present": present, **run_slice(node_bundle, receiver_bundle, inputs, present, sender_ids)}
    blobs = {NODE_BUNDLE: node_bundle, RECEIVER_BUNDLE: receiver_bundle}
    manifest = {"format": 1, "events": len(inputs), "senders": list(sender_ids), "provenance": provenance, "files": {},
                "bundles": {name: hashlib.sha256(data).hexdigest() for name, data in blobs.items()}}
    for name in FILES:
        blobs[f"{name}.bin"] = _as_bytes(name, arrays[name])
        manifest["files"][name] = {"dtype": FILES[name], "shape": list(np.shape(arrays[name])),
                                   "sha256": hashlib.sha256(blobs[f"{name}.bin"]).hexdigest()}
    for name, data in blobs.items():
        (folder / name).write_bytes(data)
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")


def check_vectors(folder):
    """Names of the files that are damaged or that the reference no longer reproduces ([] = all good)."""
    folder = Path(folder)
    manifest = json.loads((folder / MANIFEST).read_text())
    stored, wrong = {}, []
    for name, info in manifest["files"].items():
        data = (folder / f"{name}.bin").read_bytes()
        if hashlib.sha256(data).hexdigest() != info["sha256"]:
            wrong.append(name)
        stored[name] = np.frombuffer(data, info["dtype"]).reshape(info["shape"])
    node, receiver = (folder / NODE_BUNDLE).read_bytes(), (folder / RECEIVER_BUNDLE).read_bytes()
    wrong += [name for name, data in ((NODE_BUNDLE, node), (RECEIVER_BUNDLE, receiver))
              if hashlib.sha256(data).hexdigest() != manifest["bundles"][name]]
    fresh = run_slice(node, receiver, stored["inputs"], stored["present"].astype(bool), manifest["senders"])
    wrong += [name for name, array in fresh.items() if name not in wrong and _as_bytes(name, array) != stored[name].tobytes()]
    return wrong
