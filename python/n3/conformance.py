"""Golden vectors: each set is a folder with bundles, raw little-endian arrays and a manifest
(spec/vectors/README.md). The reference computes every output from the bundles and the given arrays alone, so a
runtime that reproduces the files has matched it at every step.

  slice     input bytes -> ports -> message bytes -> receiver decision
  node      a node's ticks on a device of its own: what it sends, what its checks say, its node card
  resolver  a resolver's ticks on a device of its own: its decisions, its role, its card
  liveness  arrivals -> who is suspected, and whether it looks like the link
  health    a device's nodes' codes and its nights -> the night's report on each node
"""
import hashlib
import json
import struct
from pathlib import Path

import numpy as np

from n3.bundle import read_bundle
from n3.calibration import apply_fragment, fragments, parse_fragment
from n3.front import run_front
from n3.liveness import Liveness
from n3.message import KIND_CALIBRATION, KIND_PORTS, SENDER_NODE, Header, build_message, encode_codes, parse_message
from n3.receiver import SenderTable, decide, pool
from n3.device import Device
from n3.health import Health
from n3.resolver import REPORT_BYTES as RESOLVER_REPORT_BYTES, Resolver, from_bundle as resolver_from_bundle
from n3.runtime import REPORT_BYTES, NodeRuntime, from_bundle
import n3.plugins  # noqa: F401  (the standard front plug-ins the vectors use)

MANIFEST = "manifest.json"
SEQUENCE_START, TRACE_STEP = 65530, 257        # slice: the sequence number wraps and both trace id bytes get used
SLOT_BYTES = 140                               # node: one message slot = its length, the bytes, zero padding
FRAGMENT_SLOT = 250                            # slice: a calibration fragment's slot
OP_STEP, OP_CANARIES, OP_ROLLBACK, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE, OP_WRONG, OP_NIGHT = 0, 1, 2, 3, 4, 5, 6, 7
NO_SENDER = 255
_EVENT = struct.Struct("<IBB2x")               # liveness: time (ms), sender index or NO_SENDER, card period or 0


# --- slice ---------------------------------------------------------------------------------------------------

def run_slice(bundles, given, settings):
    """inputs: (events, senders, h, w); present: (events, senders). Every sender runs the node bundle on its own
    input; the receiver hears the senders present."""
    node, receiver = read_bundle(bundles["node.n3b"]), read_bundle(bundles["receiver.n3b"]).receiver
    inputs, present, sender_ids = given["inputs"], given["present"].astype(bool), settings["senders"]
    columnar, wide, messages, heard = [], [], [], {}
    for k, sender_id in enumerate(sender_ids):
        units = run_front(node.front, inputs[:, k])
        codes = [encode_codes(port, u) for port, u in zip(node.ports, units)]
        sent = [build_message(Header(sender_id, SENDER_NODE, (SEQUENCE_START + e) % 65536, 0, KIND_PORTS, (e * TRACE_STEP) % 65536),
                              [(p.port_id, c[e]) for p, c in zip(node.ports, codes)]) for e in range(len(inputs))]
        parsed = [parse_message(m)[1] for m in sent]
        heard[sender_id] = np.stack([np.concatenate([ports[p.port_id] for p in node.ports]) for ports in parsed])
        columnar.append(units[0])
        wide.append(units[1])
        messages.append(np.frombuffer(b"".join(sent), np.uint8).reshape(len(sent), -1))
    features = pool(receiver, heard, {s: present[:, k] for k, s in enumerate(sender_ids)})
    decisions, logits = decide(receiver, features)
    return {"columnar": np.stack(columnar, 1), "wide": np.stack(wide, 1), "messages": np.stack(messages, 1),
            "features": features, "logits": logits, "decisions": decisions,
            **calibration_update(node.calibration, sender_ids, len(inputs), settings["version"])}


def calibration_update(published, sender_ids, events, version):
    """Each sender's calibration update after its messages, and the tables a receiver rebuilds from it."""
    sent, gains, offsets = [], [], []
    for sender_id in sender_ids:
        header = Header(sender_id, SENDER_NODE, 0, 0, KIND_CALIBRATION, events % 65536)
        parts = fragments(header, version, published, first_sequence=(SEQUENCE_START + events) % 65536)
        table = SenderTable(sender_id, 0, np.zeros(len(published.mean), np.uint16), np.zeros(len(published.mean), np.int16))
        for data in parts:
            table = apply_fragment(table, *parse_fragment(data)[1:])
        sent.append(slots(parts, FRAGMENT_SLOT))
        gains.append(table.gain)
        offsets.append(table.offset)
    return {"calibration": np.stack(sent), "gain": np.stack(gains), "offset": np.stack(offsets)}


# --- node ------------------------------------------------------------------------------------------------------

def slots(messages, width=SLOT_BYTES):
    """Messages (bytes, at most width − 1 each; b"" = none) -> an array of slots: length byte, bytes, zero padding."""
    out = np.zeros((len(messages), width), np.uint8)
    for k, m in enumerate(messages):
        out[k, 0] = len(m)
        out[k, 1:1 + len(m)] = np.frombuffer(m, np.uint8)
    return out


def heard_messages(arrived):
    return [bytes(slot[1:1 + slot[0]]) for slot in arrived if slot[0]]


def only_frame(tick):
    """The one transmission of a device that hosts one sender (b"" if none): it never sends two in a tick."""
    if len(tick.frames) > 1:
        raise AssertionError("a device with one sender sent two frames in a tick")
    return tick.frames[0] if tick.frames else b""


def run_node(bundles, given, settings):
    """One node on a device of its own (device id in settings). inputs: (events, h, w); ops: (events,) what happens
    before each tick (OP_*); heard: (events, k, SLOT_BYTES) the messages that arrive for each tick. Outputs: the
    device's transmission slot (a ports message or a heartbeat) and the node's packed report of each tick."""
    runtime = NodeRuntime(from_bundle(bundles["node.n3b"]))
    device, sender = Device(settings["device"], nodes=[runtime]), runtime.parts.policy.sender_id
    out, report = [], []
    for x, op, arrived in zip(given["inputs"], given["ops"], given["heard"]):
        if op == OP_CANARIES:
            runtime.check_canaries()
        elif op == OP_ROLLBACK:
            runtime.rollback()
        elif op == OP_MUTE:
            runtime.mute(settings["mute"])
        elif op == OP_RECALIBRATE:
            runtime.recalibrate()
        elif op == OP_UNMUTE:
            runtime.unmute(settings["mute"])
        tick = device.step({sender: x}, heard_messages(arrived))
        out.append(only_frame(tick))
        report.append(np.frombuffer(tick.nodes[sender].pack(), np.uint8))
    return {"out": slots(out), "report": np.stack(report)}


# --- resolver ----------------------------------------------------------------------------------------------------

def run_resolver(bundles, given, settings):
    """One resolver on a device of its own (device id in settings). ops: (events,) before the tick, OP_MUTE or
    OP_UNMUTE of the sender in `mute`, OP_WRONG (a press: the last decision was wrong, arithmetic.md 16e), OP_NIGHT
    (a natural reader's nightly refit, 16f), else 0; heard: (events, k, SLOT_BYTES). Outputs: the device's
    transmission slot (a decision or a heartbeat) and the resolver's packed report of each tick; for a natural reader
    also its readout after each tick (the weights, features x classes, then the biases, int32)."""
    resolver = Resolver(resolver_from_bundle(bundles["resolver.n3b"]))
    device, sender = Device(settings["device"], resolvers=[resolver]), resolver.parts.policy.sender_id
    natural = resolver.readout is not None and resolver.readout.stats is not None
    out, report, readout = [], [], []
    for op, arrived in zip(given["ops"], given["heard"]):
        if op == OP_MUTE:
            resolver.mute(settings["mute"])
        elif op == OP_UNMUTE:
            resolver.unmute(settings["mute"])
        elif op == OP_WRONG:
            resolver.wrong()
        elif op == OP_NIGHT:
            resolver.night()
        tick = device.step({}, heard_messages(arrived))
        out.append(only_frame(tick))
        report.append(np.frombuffer(tick.resolvers[sender].pack(), np.uint8))
        if natural:
            readout.append(np.concatenate([resolver.readout.weights.ravel(), resolver.readout.bias]).astype(np.int32))
    outputs = {"out": slots(out), "report": np.stack(report)}
    return outputs | ({"readout": np.stack(readout)} if natural else {})


# --- liveness --------------------------------------------------------------------------------------------------

def liveness_events(events):
    """[(time ms, sender index or NO_SENDER, card period in tenths or 0)] -> the events array."""
    return np.frombuffer(b"".join(_EVENT.pack(*e) for e in events), np.uint8).reshape(len(events), _EVENT.size)


def run_liveness(bundles, given, settings):
    """After each event: a bit per sender for "suspected" and for "link alarm"."""
    liveness, state = Liveness(settings["links"]), []
    for row in given["events"]:
        now, sender, period = _EVENT.unpack(row.tobytes())
        if sender != NO_SENDER:
            liveness.heard(sender, now, period or None)
        senders = range(len(settings["links"]))
        state.append([sum(liveness.suspected(i, now) << i for i in senders), sum(liveness.link_alarm(i, now) << i for i in senders)])
    return {"state": np.array(state)}


HEALTH_FIELDS = 6                              # health: worth, inward, between, baseline, severity, flags; -1 = none
FLAGGED, DAMAGED, MUTED, NAMED, MUTED_TONIGHT, UNMUTED_TONIGHT = 1, 2, 4, 8, 16, 32


def run_health(bundles, given, settings):
    """codes: (events, nodes, units) int16, a node's first `units` entries its z; ops: (events,) OP_STEP observes the
    event's codes, OP_NIGHT is a night. Settings: nodes [[sender, input, units]], day_ticks, commissioning_nights."""
    nodes = [tuple(n) for n in settings["nodes"]]
    health, report = Health(nodes, settings["day_ticks"], settings["commissioning_nights"]), []
    for op, codes in zip(given["ops"], given["codes"]):
        if op == OP_NIGHT:
            report.append(_health_lines(health.night()))
        else:
            health.observe({s: codes[k, :u] for k, (s, _, u) in enumerate(nodes)})
    return {"report": np.array(report, np.int64).reshape(len(report), len(nodes), HEALTH_FIELDS)}


def _none(value):
    return -1 if value is None else value


def _health_lines(night):
    lines = []
    for n in night.nodes:
        flags = (FLAGGED * n.flagged | DAMAGED * n.damaged | MUTED * n.muted | NAMED * (n.input in night.named)
                 | MUTED_TONIGHT * (n.sender in night.muted) | UNMUTED_TONIGHT * (n.sender in night.unmuted))
        lines.append([_none(n.worth), _none(n.inward), _none(n.between), _none(n.baseline), _none(n.severity), flags])
    return lines


# --- writing and checking ----------------------------------------------------------------------------------------

# kind -> (run, dtypes of the given arrays, dtypes of the outputs)
KINDS = {"slice": (run_slice, {"inputs": "u1", "present": "u1"},
                   {"columnar": "u1", "wide": "<i4", "messages": "u1", "features": "<i2", "logits": "<i4", "decisions": "u1",
                    "calibration": "u1", "gain": "<u2", "offset": "<i2"}),
         "node": (run_node, {"inputs": "u1", "ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1"}),
         "resolver": (run_resolver, {"ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1"}),
         "natural": (run_resolver, {"ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1", "readout": "<i4"}),
         "liveness": (run_liveness, {"events": "u1"}, {"state": "u1"}),
         "health": (run_health, {"ops": "u1", "codes": "<i2"}, {"report": "<i4"})}
assert REPORT_BYTES % 4 == 0 and RESOLVER_REPORT_BYTES % 4 == 0


def _as_bytes(array, dtype):
    dtype, array = np.dtype(dtype), np.asarray(array)
    if array.size and (array.min() < np.iinfo(dtype).min or array.max() > np.iinfo(dtype).max):
        raise OverflowError(f"values do not fit {dtype}")
    return np.ascontiguousarray(array, dtype).tobytes()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def write_vectors(folder, kind, given, settings=None, bundles=None, provenance=None):
    run, given_types, output_types = KINDS[kind]
    folder, bundles, settings = Path(folder), bundles or {}, settings or {}
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {**{name: np.asarray(given[name]) for name in given_types}, **run(bundles, given, settings)}
    manifest = {"format": 2, "kind": kind, "settings": settings, "provenance": provenance or {},
                "bundles": {name: _sha(data) for name, data in bundles.items()}, "files": {}}
    for name, dtype in {**given_types, **output_types}.items():
        data = _as_bytes(arrays[name], dtype)
        (folder / f"{name}.bin").write_bytes(data)
        manifest["files"][name] = {"dtype": dtype, "shape": list(arrays[name].shape), "sha256": _sha(data)}
    for name, data in bundles.items():
        (folder / name).write_bytes(data)
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")


def check_vectors(folder):
    """Names of the files that are damaged or that the reference no longer reproduces ([] = all good)."""
    folder = Path(folder)
    manifest = json.loads((folder / MANIFEST).read_text())
    run, given_types, output_types = KINDS[manifest["kind"]]
    stored, wrong = {}, []
    for name, info in manifest["files"].items():
        data = (folder / f"{name}.bin").read_bytes()
        if _sha(data) != info["sha256"]:
            wrong.append(name)
        stored[name] = np.frombuffer(data, info["dtype"]).reshape(info["shape"])
    bundles = {name: (folder / name).read_bytes() for name in manifest["bundles"]}
    wrong += [name for name, data in bundles.items() if _sha(data) != manifest["bundles"][name]]
    fresh = run(bundles, {name: stored[name] for name in given_types}, manifest["settings"])
    wrong += [name for name, dtype in output_types.items()
              if name not in wrong and _as_bytes(fresh[name], dtype) != stored[name].tobytes()]
    return wrong
