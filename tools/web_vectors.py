"""What tools/web_vectors.mjs needs of this side, in out/web/: the names a page's device has (n3e.seen) for the golden vectors'
devices, whose bundles have no build to take them from (vectors/<set>.json; a node goes by its sender id); and what n3e.seen
reads in weighings at random (readings.json), more classes and more ties than the projects here have."""
import json
from pathlib import Path

import numpy as np

from n3e.bundle import read_bundle, read_device_bundle
from n3e.seen import FORMAT, changed, taught, why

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
            "acts": [], "rewards": [{"name": r.name, "output": device.outputs[r.output]} for r in device.rewards]}


def _node(sender_id):
    return f"node-{sender_id}"


def _output(name, parts):
    groups = {}
    for table in parts.receiver.senders:
        groups.setdefault(table.group, []).append(table)
    return {"name": name, "acts": parts.act is not None, "columns": [str(c) for c in range(parts.receiver.weights.shape[1])],
            "hears": [{"nodes": [_node(t.sender_id) for t in tables], "gives": [["units", len(tables[0].gain)]]}
                      for _, tables in sorted(groups.items())]}


def readings(count=400):
    """Classes that look like numbers, out of their order, which a JavaScript object would put in order."""
    rng, read = np.random.default_rng(16), []
    for k in range(count):
        columns = ["value"] if k % 10 == 0 else ["10", "2", "still", "1"][:rng.integers(2, 5)]
        before, after = (_weighing(columns, np.random.default_rng((k, moment))) for moment in (0, 1))
        word = {"was": before["decided"], "named": str(rng.choice(columns)), "before": before, "after": after}
        felt = {"judged": k % 7, "felt": k - 200, "chosen": before["decided"], "before": before, "after": after}
        said = before | {"said": {of: after[of] for of in ("weighed", "always", "sums")}}
        read.append({"word": word, "why": why(before), "changed": changed(word) if len(columns) > 1 else None,
                     "said": said, "why_said": why(said), "felt": felt, "taught": taught(felt)})
    return read


def _weighing(columns, rng):
    """Small numbers, so that many are alike; one in five as large as weights get."""
    most, shape = (1 << 40 if rng.random() < 0.2 else 2), {"2": {"b": 1, "a": 2}, "1": {"a": 1}}
    rows = {node: {name: rng.integers(-most, most, (n, len(columns)), endpoint=True).tolist() for name, n in gives.items()}
            for node, gives in shape.items()}
    always = rng.integers(-most, most, len(columns), endpoint=True).tolist()
    sums = [a + sum(row[c] for gives in rows.values() for units in gives.values() for row in units) for c, a in enumerate(always)]
    return {"columns": columns, "decided": columns[sums.index(max(sums))], "weighed": rows, "always": dict(zip(columns, always)),
            "sums": dict(zip(columns, sums))}


OUT.mkdir(parents=True, exist_ok=True)
(OUT.parent / "readings.json").write_text(json.dumps(readings()))
for folder in sorted(SETS.glob("device_*")):
    device = read_device_bundle((folder / "device.n3b").read_bytes())
    (OUT / f"{folder.name}.json").write_text(json.dumps(names(device)))
