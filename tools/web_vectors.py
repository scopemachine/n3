"""The names a page's device needs (n3e.seen) for the golden vectors' devices, whose bundles have no build to take them from:
out/web/vectors/<set>.json, for tools/web_vectors.mjs. A node goes by its sender id."""
import json
from pathlib import Path

from n3e.bundle import read_bundle, read_device_bundle
from n3e.seen import FORMAT

ROOT = Path(__file__).resolve().parents[1]
SETS, OUT = ROOT / "spec" / "vectors", ROOT / "out" / "web" / "vectors"


def names(device):
    parts = [(part, read_bundle(part.bundle)) for part in device.parts]
    outputs = {device.outputs[part.index]: _output(device.outputs[part.index], parts_)
               for part, parts_ in parts if part.kind == "reader"}
    return {"format": FORMAT, "device": f"device-{device.device_id}", "tick_us": device.tick_us,
            "inputs": [{"name": name, "shape": list(shape) if kind else None, "every": every}
                       for name, kind, shape, every in zip(device.inputs, device.inputs_kinds, device.inputs_shapes, device.inputs_every)],
            "nodes": [{"name": _node(part.sender_id), "sender": part.sender_id, "input": device.inputs[part.index],
                       "gives": [["units", sum(port.count for port in parts_.ports)]], "keeps": []}
                      for part, parts_ in parts if part.kind == "node"],
            "outputs": [outputs[name] for name in device.outputs],
            "feedback": [{"name": f.name, "kind": f.kind, "output": device.outputs[f.output]} for f in device.feedback],
            "acts": [], "rewards": []}


def _node(sender_id):
    return f"node-{sender_id}"


def _output(name, parts):
    groups = {}
    for table in parts.receiver.senders:
        groups.setdefault(table.group, []).append(table)
    return {"name": name, "acts": parts.act is not None, "columns": [str(c) for c in range(parts.receiver.weights.shape[1])],
            "hears": [{"nodes": [_node(t.sender_id) for t in tables], "gives": [["units", len(tables[0].gain)]]}
                      for _, tables in sorted(groups.items())]}


OUT.mkdir(parents=True, exist_ok=True)
for folder in sorted(SETS.glob("device_*")):
    device = read_device_bundle((folder / "device.n3b").read_bytes())
    (OUT / f"{folder.name}.json").write_text(json.dumps(names(device)))
