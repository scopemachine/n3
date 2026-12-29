"""Golden vectors: each set is a folder with bundles, raw little-endian arrays and a manifest
(spec/vectors/README.md). The runtime computes every output from the bundles and the given arrays alone, so a
runtime that reproduces the files has matched it at every step.

  slice     input bytes -> ports -> message bytes -> receiver decision
  view      a view's ticks on a device of its own: what it sends, what its checks say, its view card
  resolver  a reader's ticks on a device of its own: its decisions, its role, its card
  liveness  arrivals -> who is suspected, and whether it looks like the link
  health    a device's views' codes and its nights -> the night's report on each view
  device    a device bundle, its readings, presses and calls, and optionally saves, restarts and skipped ticks -> every
            tick of its device loop and every snapshot it wrote (16h, 16i, 16j, 16k, 16l)
  reward    the reward critic n³ ships (spec/critics/reward.md): per case, its settings and each tick's reward,
            readings, counts and directions -> each tick's report, from a fresh critic

A set's settings may list `empty` outputs: the harness still computes them, but the set stores none of their rows, to
keep a long set within the board's partition, and checking skips them.

A front's own set (front.md, 5) goes through the same check_vectors, case by case.

The harness replays a set on the C runtime, reached through n3e.runtime; `runtime` is that binding's RUNTIME, which
offers front, slice, view, reader, device_loop, Device, Health and Liveness.
"""
import hashlib
import json
import struct
from pathlib import Path

import numpy as np

from n3e.bundle import read_device_bundle
from n3e.runtime import NO_DECISION, RUNTIME
from n3e.front import vector_file
from n3e.message import KIND_CALIBRATION, KIND_PORTS, SENDER_VIEW, Header
import n3e.graph  # noqa: F401  (the operations the vectors' fronts run on)
from n3e.critics.reward import OWN_EFFECTS, Critic, Settings

MANIFEST = "manifest.json"
SEQUENCE_START, TRACE_STEP = 65530, 257        # slice: the sequence number wraps and both trace id bytes get used
SLOT_BYTES = 140                               # view: one message slot = its length, the bytes, zero padding
FRAGMENT_SLOT = 250                            # slice: a calibration fragment's slot
OP_STEP, OP_MUTE, OP_RECALIBRATE, OP_UNMUTE, OP_WRONG, OP_NIGHT = 0, 1, 2, 3, 4, 5
OP_TARGET, OP_SIDE, OP_TAUGHT, OP_REFERENCE, OP_REFERENCE_INPUT = 6, 7, 8, 9, 10      # a reader that acts (16l)
_ACTING = struct.Struct("<iBBBx")              # acting: the value, the phase, the gate open, the tick usable
NO_SENDER = 255
_EVENT = struct.Struct("<IBB2x")               # liveness: time (ms), sender index or NO_SENDER, card period or 0


# --- slice ---------------------------------------------------------------------------------------------------

def run_slice(bundles, given, settings, runtime=RUNTIME):
    """inputs: (events, senders, h, w); present: (events, senders). Every sender runs the view bundle on its own
    input; the receiver hears the senders present."""
    path = runtime.slice(bundles["view.n3b"], bundles["receiver.n3b"])
    inputs, present, sender_ids = given["inputs"], given["present"].astype(bool), settings["senders"]
    events = len(inputs)
    columnar, wide, messages = [], [], []
    for k, sender_id in enumerate(sender_ids):
        units = path.front(inputs[:, k])
        joined = np.hstack(units)
        messages.append([path.message(Header(sender_id, SENDER_VIEW, (SEQUENCE_START + e) % 65536, KIND_PORTS,
                                             (e * TRACE_STEP) % 65536), joined[e]) for e in range(events)])
        columnar.append(units[0])
        wide.append(units[1])
    rounds = [path.decide([messages[k][e] for k in range(len(sender_ids)) if present[e, k]]) for e in range(events)]
    features, logits, decisions = (np.stack(column) for column in zip(*rounds))
    sent = np.stack([np.frombuffer(b"".join(m), np.uint8).reshape(events, -1) for m in messages], 1)
    return {"columnar": np.stack(columnar, 1), "wide": np.stack(wide, 1), "messages": sent,
            "features": features, "logits": logits, "decisions": decisions,
            **calibration_update(path, sender_ids, events, settings["version"])}


def calibration_update(path, sender_ids, events, version):
    """Each sender's calibration update after its messages, and the tables a receiver rebuilds from it."""
    sent, gains, offsets = [], [], []
    for sender_id in sender_ids:
        header = Header(sender_id, SENDER_VIEW, 0, KIND_CALIBRATION, events % 65536)
        parts = path.fragments(header, version, (SEQUENCE_START + events) % 65536)
        gain, offset = path.table(parts)
        sent.append(slots(parts, FRAGMENT_SLOT))
        gains.append(gain)
        offsets.append(offset)
    return {"calibration": np.stack(sent), "gain": np.stack(gains), "offset": np.stack(offsets)}


# --- view ------------------------------------------------------------------------------------------------------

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


def run_view(bundles, given, settings, runtime=RUNTIME):
    """One view on a device of its own (device id in settings). inputs: (events, h, w); ops: (events,) what happens
    before each tick (OP_*); heard: (events, k, SLOT_BYTES) the messages that arrive for each tick. Outputs: the
    device's transmission slot (a ports message or a heartbeat) and the view's packed report of each tick."""
    view = runtime.view(bundles["view.n3b"])
    device = runtime.Device(settings["device"], views=[view])
    sender = next(iter(device.views))
    out, report = [], []
    for x, op, arrived in zip(given["inputs"], given["ops"], given["heard"]):
        if op == OP_MUTE:
            view.mute(settings["mute"])
        elif op == OP_RECALIBRATE:
            view.recalibrate()
        elif op == OP_UNMUTE:
            view.unmute(settings["mute"])
        tick = device.step({sender: x}, heard_messages(arrived))
        out.append(only_frame(tick))
        report.append(np.frombuffer(tick.views[sender].pack(), np.uint8))
    return {"out": slots(out), "report": np.stack(report)}


# --- reader ----------------------------------------------------------------------------------------------------

def run_reader(bundles, given, settings, runtime=RUNTIME):
    """One reader on a device of its own (device id in settings). ops: (events,) before the tick, OP_MUTE or
    OP_UNMUTE of the sender in `mute`, OP_WRONG (a press: the last decision was wrong, arithmetic.md 16e), OP_NIGHT
    (the nightly refit of a reader of examples, 16f), else 0; heard: (events, k, SLOT_BYTES). Outputs: the device's
    transmission slot (a decision or a heartbeat) and the reader's packed report of each tick; for a reader of examples
    also its readout after each tick (the weights, features x classes, then the biases, int32)."""
    reader = runtime.reader(bundles["resolver.n3b"])
    device = runtime.Device(settings["device"], readers=[reader])
    sender = next(iter(device.readers))
    out, report, readout = [], [], []
    for op, arrived in zip(given["ops"], given["heard"]):
        if op == OP_MUTE:
            reader.mute(settings["mute"])
        elif op == OP_UNMUTE:
            reader.unmute(settings["mute"])
        elif op == OP_WRONG:
            reader.wrong()
        elif op == OP_NIGHT:
            reader.night()
        tick = device.step({}, heard_messages(arrived))
        out.append(only_frame(tick))
        report.append(np.frombuffer(tick.readers[sender].pack(), np.uint8))
        if reader.keeps_examples:
            readout.append(np.concatenate([reader.readout.weights.ravel(), reader.readout.bias]).astype(np.int32))
    outputs = {"out": slots(out), "report": np.stack(report)}
    return outputs | ({"readout": np.stack(readout)} if reader.keeps_examples else {})


def run_acting(bundles, given, settings, runtime=RUNTIME):
    """One reader that acts on a device of its own (arithmetic.md, 16l). ops: (events,) before the tick: OP_MUTE or
    OP_UNMUTE of the sender in `mute`, OP_TARGET (a target, `values`), OP_SIDE (a side, `values`: +1 or -1),
    OP_TAUGHT, OP_REFERENCE, OP_REFERENCE_INPUT (at the input group `values` hears); heard as for a reader. Outputs: the
    transmission
    slot and the packed report as run_reader's, the acting report (value int32, phase, gate open, usable) and the
    readout after each tick (the weights, then the bias, int64)."""
    reader = runtime.reader(bundles["resolver.n3b"])
    device = runtime.Device(settings["device"], readers=[reader])
    sender = next(iter(device.readers))
    calls = {OP_MUTE: lambda v: reader.mute(settings["mute"]), OP_UNMUTE: lambda v: reader.unmute(settings["mute"]),
             OP_TARGET: reader.target, OP_SIDE: reader.side, OP_TAUGHT: lambda v: reader.taught(),
             OP_REFERENCE: lambda v: reader.reference(), OP_REFERENCE_INPUT: reader.reference}
    out, report, acting, readout = [], [], [], []
    for op, value, arrived in zip(given["ops"], given["values"], given["heard"]):
        if op in calls:
            calls[op](int(value))
        tick = device.step({}, heard_messages(arrived))
        r = tick.readers[sender]
        out.append(only_frame(tick))
        report.append(np.frombuffer(r.pack(), np.uint8))
        a = r.acting
        acting.append(np.frombuffer(_ACTING.pack(a.value, a.phase, a.gate_open, a.usable), np.uint8))
        readout.append(np.concatenate([reader.readout.weights.ravel(), reader.readout.bias]).astype(np.int64))
    return {"out": slots(out), "report": np.stack(report), "acting": np.stack(acting), "readout": np.stack(readout)}


# --- liveness --------------------------------------------------------------------------------------------------

def liveness_events(events):
    """[(time ms, sender index or NO_SENDER, card period in tenths or 0)] -> the events array."""
    return np.frombuffer(b"".join(_EVENT.pack(*e) for e in events), np.uint8).reshape(len(events), _EVENT.size)


def run_liveness(bundles, given, settings, runtime=RUNTIME):
    """After each event: a bit per sender for "suspected" and for "link alarm"."""
    liveness, state = runtime.Liveness(settings["links"]), []
    for row in given["events"]:
        now, sender, period = _EVENT.unpack(row.tobytes())
        if sender != NO_SENDER:
            liveness.heard(sender, now, period or None)
        senders = range(len(settings["links"]))
        state.append([sum(liveness.suspected(i, now) << i for i in senders), sum(liveness.link_alarm(i, now) << i for i in senders)])
    return {"state": np.array(state)}


HEALTH_FIELDS = 6                              # health: worth, inward, between, baseline, severity, flags; -1 = none
FLAGGED, DAMAGED, MUTED, NAMED, MUTED_TONIGHT, UNMUTED_TONIGHT = 1, 2, 4, 8, 16, 32


def run_health(bundles, given, settings, runtime=RUNTIME):
    """codes: (events, views, units) int16, a view's first `units` entries its z; ops: (events,) OP_STEP observes the
    event's codes, OP_NIGHT is a night. Settings: views [[sender, input, units]], day_ticks, commissioning_nights, mute."""
    views = [tuple(n) for n in settings["views"]]
    health, report, windows = runtime.Health(views, settings["day_ticks"], settings["commissioning_nights"],
                                             settings["mute"]), [], []
    distinct = []
    for _, inp, _ in views:
        if inp not in distinct:
            distinct.append(inp)
    # windows.bin: one row per closed window, its event index (uint32) and per input its flags (1 named, 2 muted)
    for e, (op, codes) in enumerate(zip(given["ops"], given["codes"])):
        if op == OP_NIGHT:
            report.append(_health_lines(health.night()))
        else:
            health.observe({s: codes[k, :u] for k, (s, _, u) in enumerate(views)})
            win = health.window()
            if win is not None:
                row = list(struct.pack("<I", e)) + [0] * len(distinct)
                by_input = {line.input: line for line in win.inputs}
                for k, inp in enumerate(distinct):
                    line = by_input.get(inp)
                    row[4 + k] = (1 if line and line.named else 0) | (2 if line and line.muted else 0)
                windows.append(row)
    cols = 4 + len(distinct)
    windows_arr = np.array(windows, np.uint8).reshape(len(windows), cols) if windows else np.zeros((0, cols), np.uint8)
    return {"report": np.array(report, np.int64).reshape(len(report), len(views), HEALTH_FIELDS),
            "windows": windows_arr}


def _none(value):
    return -1 if value is None else value


def _health_lines(night):
    lines = []
    for n in night.views:
        flags = (FLAGGED * n.flagged | DAMAGED * n.damaged | MUTED * n.muted | NAMED * (n.input in night.named)
                 | MUTED_TONIGHT * (n.sender in night.muted) | UNMUTED_TONIGHT * (n.sender in night.unmuted))
        lines.append([_none(n.worth), _none(n.inward), _none(n.between), _none(n.baseline), _none(n.severity), flags])
    return lines


def _wired_loop(runtime, bundle, given, now, acted, inputs, outputs):
    loop = runtime.device_loop(bundle)
    device = read_device_bundle(bundle)
    at = 0
    for k, name in enumerate(inputs):
        if k < len(device.inputs_kinds) and device.inputs_kinds[k] == 1:
            size = device.inputs_shapes[k][0] * device.inputs_shapes[k][1] * device.inputs_shapes[k][2]
            loop.frame(name, lambda at=at, size=size: given["frames"][now[0], at:at + size])
            at += size
        else:
            loop.input(name, lambda k=k: int(given["readings"][now[0], k]))
    for k, name in enumerate(outputs):
        loop.output(name, lambda decision, k=k: acted[-1].__setitem__(k, decision))
    return loop


NOT_ACTED = -2 ** 31                           # device: no action at the tick
CALL_TAUGHT, CALL_REFERENCE = 1, 2             # device's calls, per output that acts, bits
RESTART_OWN, RESTART_COPY = 1, 2               # device's restarts: the last local snapshot taken back, or the last copy


def _taken(tick, feedback, outputs):
    bits = lambda names, of: sum(1 << k for k, name in enumerate(of) if name in names)   # noqa: E731
    return [bits(tick.presses, feedback), bits(tick.learnt, feedback), bits(tick.resets, feedback),
            bits(tick.forgets, feedback), bits(tick.targets, feedback), bits(tick.sides, feedback),
            bits(tick.taught, outputs), bits(tick.referenced, outputs)]


def run_device(bundles, given, settings, runtime=RUNTIME):
    """The device loop (arithmetic.md, 16h) on a device bundle. Given: readings (ticks, inputs) int32; frames (ticks,
    all the frame inputs' bytes concatenated in the DEVICE section's order) uint8; presses (ticks,
    feedback sources), 1 when the source is given a call of its kind before the tick (a press, a target or a side, its
    value in `values`); optionally values, calls (per output, bits CALL_TAUGHT and CALL_REFERENCE), felt (per reward), done (per
    output: 0 when nothing is said of its last decision, 255 when nothing was done, else the class done, plus 1) and would (per
    output: 0, or a class plus 1; and what it would have brought), and per tick,
    before it and in this order: saves (1: a local snapshot and a copy are taken), restarts (RESTART_OWN: a fresh
    device takes the last local snapshot back; RESTART_COPY: another unit takes the last copy) and skipped (the ticks
    skipped); an absent array means none. Outputs per tick: each output's decision, what it was acted on with
    (NOT_ACTED: nothing), what the tick took (8 bit fields: presses, learnt, resets, forgets, targets, sides, taught,
    referenced), each output's acting report (zeros for one that decides), each view's and reader's packed report and
    the heartbeat's slot; per night with health, its report on each view; per save, the local snapshot and the copy."""
    device = read_device_bundle(bundles["device.n3b"])
    ticks, now, acted = len(given["readings"]), [0], []
    inputs, outputs = device.inputs, device.outputs
    feedback, kinds = [f.name for f in device.feedback], [f.kind for f in device.feedback]
    never = np.zeros(ticks, np.uint32)
    saves, restarts, skipped = (given.get(name, never) for name in ("saves", "restarts", "skipped"))
    values, calls = given.get("values"), given.get("calls")

    def opened():
        return _wired_loop(runtime, bundles["device.n3b"], given, now, acted, inputs, outputs)

    loop = opened()
    handles = [loop.feedback(name) for name in feedback]
    give = {"press": lambda h, v: loop.press(h), "target": lambda h, v: loop.target(h, v),
            "side": lambda h, v: loop.side(h, v)}
    out = {name: [] for name in ("decisions", "views", "readers", "heartbeat", "nights", "taken", "acting", "windows")}
    local, copy = [], []
    for t in range(ticks):
        now[0] = t
        acted.append([NOT_ACTED] * len(outputs))
        if saves[t]:
            local.append(loop.snapshot("local"))
            copy.append(loop.snapshot("copy"))
        if restarts[t]:
            loop = opened()
            loop.load((copy if restarts[t] == RESTART_COPY else local)[-1])
        if skipped[t]:
            loop.missed(int(skipped[t]))
        for k, handle in enumerate(handles):
            if given["presses"][t, k]:
                give[kinds[k]](handle, 0 if values is None else int(values[t, k]))
        for k, name in enumerate(outputs):
            if calls is not None and calls[t, k] & CALL_TAUGHT:
                loop.taught(name)
            if calls is not None and calls[t, k] & CALL_REFERENCE:
                loop.reference(name)
        give_outcomes(loop, given, t)
        tick = loop.tick()
        if tick.night is not None and tick.night.health is not None:
            out["nights"].append(_health_lines(tick.night.health))
        if tick.window is not None:
            row = list(struct.pack("<I", t)) + [0] * len(inputs)
            by_input = {line.input: line for line in tick.window.inputs}
            for k, name in enumerate(inputs):
                line = by_input.get(name)
                row[4 + k] = (1 if line and line.named else 0) | (2 if line and line.muted else 0)
            out["windows"].append(row)
        out["decisions"].append(tick.decisions)
        out["views"].append([np.frombuffer(r.pack(), np.uint8) for r in tick.views.values()])
        out["readers"].append([np.frombuffer(r.pack(), np.uint8) for r in tick.readers.values()])
        out["heartbeat"].append(b"".join(tick.heartbeats))     # a vector set's devices beat in one frame
        out["taken"].append(_taken(tick, feedback, outputs))
        out["acting"].append([np.frombuffer(_ACTING.pack(a.value, a.phase, a.gate_open, a.usable), np.uint8)
                              if (a := tick.acting.get(name)) else np.zeros(_ACTING.size, np.uint8)
                              for name in outputs])
    n_views, nights = len(out["views"][0]), out["nights"]
    rows = lambda snapshots: np.array([np.frombuffer(s, np.uint8) for s in snapshots],   # noqa: E731
                                      np.uint8).reshape(len(snapshots), -1 if snapshots else 0)
    cols = 4 + len(inputs)
    windows_arr = np.array(out["windows"], np.uint8).reshape(len(out["windows"]), cols) if out["windows"] else np.zeros((0, cols), np.uint8)
    return {"decisions": np.array(out["decisions"]), "acted": np.array(acted, np.int64),
            "taken": np.array(out["taken"]), "acting": np.array(out["acting"]),
            "views": np.array(out["views"]), "readers": np.array(out["readers"]), "heartbeat": slots(out["heartbeat"]),
            "nights": np.array(nights, np.int64).reshape(len(nights), n_views, HEALTH_FIELDS),
            "windows": windows_arr,
            "local": rows(local), "copy": rows(copy)}


def give_outcomes(loop, given, t):
    """What became of its decisions before tick t, and what was felt (16n)."""
    if "felt" not in given:
        return
    for name, done, (instead, amount) in zip(loop.bundle.outputs, given["done"][t].tolist(), given["would"][t].tolist()):
        if done:
            loop.done(name, None if done == NO_DECISION else done - 1)
        if instead:
            loop.would(name, instead - 1, amount)
    for reward, felt in enumerate(given["felt"][t].tolist()):
        if felt:
            loop.reward(reward, felt)


# --- writing and checking ----------------------------------------------------------------------------------------

# kind -> (run, dtypes of the given arrays, dtypes of the outputs)
KINDS = {"slice": (run_slice, {"inputs": "u1", "present": "u1"},
                   {"columnar": "u1", "wide": "<i4", "messages": "u1", "features": "<i2", "logits": "<i4", "decisions": "u1",
                    "calibration": "u1", "gain": "<u2", "offset": "<i2"}),
         "view": (run_view, {"inputs": "u1", "ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1"}),
         "resolver": (run_reader, {"ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1"}),
         "examples": (run_reader, {"ops": "u1", "heard": "u1"}, {"out": "u1", "report": "u1", "readout": "<i4"}),
         "acting": (run_acting, {"ops": "u1", "values": "<i4", "heard": "u1"},
                    {"out": "u1", "report": "u1", "acting": "u1", "readout": "<i8"}),
         "liveness": (run_liveness, {"events": "u1"}, {"state": "u1"}),
         "health": (run_health, {"ops": "u1", "codes": "<i2"}, {"report": "<i4", "windows": "u1"}),
         "device": (run_device, {"readings": "<i4", "presses": "u1"},
                    {"decisions": "u1", "acted": "<i4", "taken": "<u2", "acting": "u1", "views": "u1",
                     "readers": "u1", "heartbeat": "u1", "nights": "<i4", "windows": "u1", "local": "u1", "copy": "u1"})}

# kind -> dtypes of the given arrays a set may leave out (absent means none)
OPTIONAL = {"device": {"frames": "u1", "values": "<i4", "calls": "u1", "saves": "u1", "restarts": "u1", "skipped": "<u4",
                       "felt": "<i4", "done": "u1", "would": "<i4"}}


def _as_bytes(array, dtype):
    dtype, array = np.dtype(dtype), np.asarray(array)
    if array.size and (array.min() < np.iinfo(dtype).min or array.max() > np.iinfo(dtype).max):
        raise OverflowError(f"values do not fit {dtype}")
    return np.ascontiguousarray(array, dtype).tobytes()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def write_vectors(folder, kind, given, settings=None, bundles=None, provenance=None):
    run, required, output_types = KINDS[kind]
    given_types = {**required, **{n: t for n, t in OPTIONAL.get(kind, {}).items() if n in given}}
    folder, bundles, settings = Path(folder), bundles or {}, settings or {}
    folder.mkdir(parents=True, exist_ok=True)
    arrays = {**{name: np.asarray(given[name]) for name in given_types}, **run(bundles, given, settings)}
    for name in settings.get("empty", ()):      # outputs the set leaves out, to keep its size (spec/vectors/README.md)
        arrays[name] = arrays[name][:0]
    manifest = {"format": 2, "kind": kind, "settings": settings, "provenance": provenance or {},
                "bundles": {name: _sha(data) for name, data in bundles.items()}, "files": {}}
    for name, dtype in {**given_types, **output_types}.items():
        data = _as_bytes(arrays[name], dtype)
        (folder / f"{name}.bin").write_bytes(data)
        manifest["files"][name] = {"dtype": dtype, "shape": list(arrays[name].shape), "sha256": _sha(data)}
    for name, data in bundles.items():
        (folder / name).write_bytes(data)
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")


def check_vectors(folder, runtime=RUNTIME):
    """Names of the files that are damaged or that `runtime` does not reproduce ([] = all good); for a front's own
    set, the names of the cases."""
    folder = Path(folder)
    manifest = json.loads((folder / MANIFEST).read_text())
    if "runs" in manifest:
        return _check_front_set(folder, manifest, runtime)
    if manifest["kind"] == "reward":
        return _check_reward_set(folder, manifest)
    run, given_types, output_types = KINDS[manifest["kind"]]
    stored, wrong = _stored(folder, manifest)
    bundles = {name: (folder / name).read_bytes() for name in manifest["bundles"]}
    wrong += [name for name, data in bundles.items() if _sha(data) != manifest["bundles"][name]]
    optional = OPTIONAL.get(manifest["kind"], {})
    given = {name: array for name, array in stored.items() if name in given_types or name in optional}
    fresh = run(bundles, given, manifest["settings"], runtime)
    left_out = manifest["settings"].get("empty", ())
    wrong += [name for name, dtype in output_types.items()
              if name not in wrong and name not in left_out and _as_bytes(fresh[name], dtype) != stored[name].tobytes()]
    return wrong


def _stored(folder, manifest):
    """Each file the manifest lists, as its array, and the names of those whose digest is not the manifest's."""
    stored, wrong = {}, []
    for name, info in manifest["files"].items():
        data = (folder / f"{name}.bin").read_bytes()
        if _sha(data) != info["sha256"]:
            wrong.append(name)
        stored[name] = np.frombuffer(data, info["dtype"]).reshape(info["shape"])
    return stored, wrong


def _check_front_set(folder, manifest, runtime):
    """front.md, 5: each case's blob opened, its inputs run in order from a fresh state."""
    name, version = manifest["runs"]["name"], manifest["runs"]["version"]
    wrong = []
    for case in manifest["cases"]:
        front = runtime.front(name, version, vector_file(folder, case["blob"]))
        inputs = np.frombuffer(vector_file(folder, case["inputs"]), np.uint8)
        expected = np.frombuffer(vector_file(folder, case["units"]), "<i4")
        got = np.hstack(front.run(inputs.reshape((case["count"],) + tuple(front.input_shape))))
        if got.size != expected.size or not np.array_equal(got.ravel(), expected):
            wrong.append(case["name"])
    return wrong


# --- reward: the critic n³ ships, beside the runtime (spec/critics/reward.md) ------------------------------------
# Per case: <case>.settings, int32: R, K, S, the own effect (1 declared, 2 learned), each act's declared bits;
# <case>.given, int32, a row a tick: the reward, R readings, K counts, K directions, the ticks skipped before it;
# <case>.reports, int64, a row a tick: side, judged, lessons, verdict, surprise, value.

REWARD_FIELDS = 6


def reward_settings_row(settings):
    bits = [sum(1 << i for i in set(act)) for act in settings.declared]
    bits += [0] * (settings.acts - len(bits))
    return np.array([settings.readings, settings.acts, settings.horizon, OWN_EFFECTS[settings.own_effect], *bits],
                    "<i4")


def reward_settings_of(row):
    readings, acts, horizon, own = (int(v) for v in row[:4])
    effect = {v: k for k, v in OWN_EFFECTS.items()}.get(own, str(own))
    declared = tuple(tuple(i for i in range(32) if int(bits) >> i & 1) for bits in row[4:4 + acts])
    return Settings(readings, acts, horizon, effect, declared if effect == "declared" else ())


def run_reward(settings, given):
    """Each tick's report as a row, from a fresh critic."""
    critic, r, k = Critic(settings), settings.readings, settings.acts
    rows = [critic.step(g[1:1 + r], g[0], g[1 + r:1 + r + k], g[1 + r + k:-1], g[-1]) for g in np.asarray(given).tolist()]
    return np.array(rows, "<i8").reshape(len(rows), REWARD_FIELDS)


def write_reward_vectors(folder, cases, provenance=None):
    """cases: (name, Settings, given rows T x (2 + R + 2K)). The set's files and its manifest, as write_vectors's with
    a file per case and array."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"format": 2, "kind": "reward", "settings": {"cases": []}, "provenance": provenance or {},
                "bundles": {}, "files": {}}
    for name, settings, given in cases:
        arrays = {"settings": (reward_settings_row(settings), "<i4"), "given": (np.asarray(given), "<i4"),
                  "reports": (run_reward(settings, given), "<i8")}
        for part, (array, dtype) in arrays.items():
            data = _as_bytes(array, dtype)
            (folder / f"{name}.{part}.bin").write_bytes(data)
            manifest["files"][f"{name}.{part}"] = {"dtype": dtype, "shape": list(array.shape), "sha256": _sha(data)}
        manifest["settings"]["cases"].append({"name": name, "ticks": len(given)})
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=1) + "\n")


def _check_reward_set(folder, manifest):
    """Each case whose settings and given rows are whole, run from a fresh critic, report for report."""
    stored, wrong = _stored(folder, manifest)
    for case in manifest["settings"]["cases"]:
        name = case["name"]
        if {f"{name}.settings", f"{name}.given", f"{name}.reports"} & set(wrong):
            continue
        settings = reward_settings_of(stored[f"{name}.settings"])
        if run_reward(settings, stored[f"{name}.given"]).tobytes() != stored[f"{name}.reports"].tobytes():
            wrong.append(f"{name}.reports")
    return wrong
