"""The n3 command (`python -m n3`, or `n3` once the package n3-engine is installed).

    n3 derive  <deployment.toml>                          what n³ derives from a project's file
    n3 inspect <bundle.n3b>                               what a bundle holds
    n3 check   [<set> ...]                                the golden vectors on the runtime (all of spec/vectors by default)
    n3 build   <n3.toml> [--out <folder>]                 a project's device bundles, <folder>/<device>.n3b
    n3 record  --port PORT --deployment n3.toml \
               --label CLASS [--output youth.jsonl]    labelled capture lines for outputs.youth

A project's node types are classes inheriting n3.v1.NodeV1, which its deployment file names per node instance; n³
derives the rest (spec/deployment.md, "Node types"). Nothing is written unless every part builds.
Exit status: 0 done, 1 refused or failed, 2 a usage error.
"""
import argparse
import sys
from pathlib import Path

from n3 import derive
from n3.bundle import is_device_bundle, read_bundle, read_device_bundle
from n3.deployment import NotStated, load
from n3.project import build_project
from n3.reader import NATURAL

VECTORS = Path(__file__).resolve().parents[2] / "spec" / "vectors"


class _Derivation:
    """Derives one setting at a time, keeping what could not be derived and why."""
    def __init__(self):
        self.problems = []

    def __call__(self, name, compute):
        try:
            return compute()
        except (NotStated, ValueError) as refused:
            self.problems.append(f"{name}: {refused}")
            return None


def derive_command(args):
    deployment, derived = load(args.deployment), _Derivation()
    tick = derived("tick", lambda: derive.tick_s(deployment))
    print(f"project {deployment.project}" + (f", tick {round(tick * 1000)} ms" if tick else ""))
    for found in deployment.inputs:
        ticks = derived(f"input {found.name}", lambda: derive.stuck_ticks(
            found.require("stuck_after_s", "its stuck rule"), derive.tick_s(deployment)))
        if ticks:
            print(f"input {found.name}: stuck after {ticks} ticks")
    for output in deployment.outputs:
        learning = derived(f"output {output.name}", lambda: derive.reader_learning(deployment, output.name))
        shift = derived(f"output {output.name}", lambda: derive.rebase_shift(deployment, output.name))
        if learning and shift is not None:
            print(f"output {output.name}: learns {learning}, " + (f"rebase shift {shift}" if shift else "not rebased"))
    for device in deployment.devices or ():
        day = derived(f"device {device.name}", lambda: derive.day_ticks(deployment))
        nights = derived(f"device {device.name}", lambda: derive.commissioning_nights(deployment))
        if day and nights:
            print(f"device {device.name}: day {day} ticks, commissioning {nights} nights")
    for problem in dict.fromkeys(derived.problems):
        print(f"not derived, {problem}")
    return 1 if derived.problems else 0


def _describe(bundle):
    if bundle.resolver is not None:
        r, receiver = bundle.resolver, bundle.receiver
        learning = bundle.learning
        learns = "learns nothing" if learning is None else ("learns natural" if learning.kind == NATURAL else
                                                             f"learns from corrections, step {learning.step}")
        return (f"resolver, sender {r.sender_id}, task {r.task}, {receiver.weights.shape[1]} classes over "
                f"{len(receiver.senders)} senders, {learns}")
    if bundle.policy is not None:
        p, front = bundle.policy, bundle.front
        units = sum(port.count for port in bundle.ports)
        head = "no head" if bundle.head is None else "a head"
        return (f"node, sender {p.sender_id}, front {front.plugin.name} {front.plugin.version}, {units} units, {head}, "
                f"heartbeat every {p.heartbeat_ticks} ticks")
    if bundle.receiver is not None:
        return f"receiver, {bundle.receiver.weights.shape[1]} classes over {len(bundle.receiver.senders)} senders"
    raise ValueError("neither a node, a resolver nor a receiver")


def _describe_device(device):
    lines = [f"device {device.device_id}, {len(device.parts)} parts, a tick of {device.tick_us} us, a day of "
             f"{device.day_ticks} ticks, " + (f"health after {device.commissioning_nights} nights of commissioning"
                                              if device.commissioning_nights else "no health")]
    for part in device.parts:
        if part.kind == "node":
            lines.append(f"  node {part.sender_id} reads {device.inputs[part.index]}: {_describe(read_bundle(part.bundle))}")
        else:
            lines.append(f"  reader {part.sender_id} decides {device.outputs[part.index]}: "
                         f"{_describe(read_bundle(part.bundle))}")
    lines += [f"  feedback {name} corrects {device.outputs[output]}" for name, output in device.feedback]
    return "\n".join(lines)


def inspect_command(args):
    data = Path(args.bundle).read_bytes()
    try:
        if is_device_bundle(data):
            print(f"{_describe_device(read_device_bundle(data))}\n{len(data)} bytes")
            return 0
        bundle = read_bundle(data)
        print(f"{_describe(bundle)}; {len(data)} bytes")
    except (ValueError, KeyError) as damaged:
        print(f"{args.bundle}: damaged or not a bundle ({damaged})")
        return 1
    return 0


def check_command(args):
    from n3.conformance import check_vectors       # loads the C runtime: only the check needs it
    folders = [Path(s) for s in args.sets] or sorted(p.parent for p in VECTORS.glob("*/manifest.json"))
    failed = False
    for folder in folders:
        try:
            wrong = check_vectors(folder)
            result = ", ".join(wrong) if wrong else "ok"
        except (AssertionError, ValueError) as refused:
            result = f"failed ({refused})"
        failed |= result != "ok"
        print(f"{folder.name}: {result}")
    return 1 if failed else 0


def build_command(args):
    try:
        devices = build_project(args.deployment)
    except (NotStated, ValueError, OSError) as refused:
        print(f"nothing written: {refused}")
        return 1
    Path(args.out).mkdir(parents=True, exist_ok=True)
    for device in devices:
        data, path = device.device_bundle(), Path(args.out) / f"{device.name}.n3b"
        path.write_bytes(data)
        parts = ", ".join(f"{p.name} {p.sender_id}" for p in (*device.nodes, *device.readers))
        print(f"{path}: {len(data)} bytes; device {device.device_id}; {parts}")
    return 0


def record_rows(lines, label, prefix):
    """Youth rows from runtime formatter lines `record,<tick>,<reading>` for the deployment's single input.

    `prefix` is the runtime's record token (`record`); `light-habit:record` is also accepted for bundles from
    record firmware printed by projects. `label` is the class index of the captured scene."""
    rows = []
    for line in lines:
        text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
        fields = text.rstrip("\n").rpartition("\t")[-1].split(",")
        if fields[0] not in (prefix, "record"):
            continue
        if len(fields) < 3:
            raise ValueError(f"malformed record line {text!r}")
        rows.append({"reading": int(fields[2]), "label": int(label)})
    return rows


def record_command(args):
    """Capture a labeled scene into outputs.youth; the port answers `light-habit:record,...` lines."""
    deployment = load(args.deployment)
    name = args.output_name if getattr(args, "output_name", None) is not None else deployment.outputs[0].name
    output = deployment.output(name)
    try:
        label = output.classes.index(args.label)
    except ValueError:
        print(f"{args.label!r} is not a class of output {output.name}")
        return 2
    try:
        import serial
    except ImportError:
        print("n3 record needs pyserial on the host (ESP-IDF's Python has it)")
        return 2
    rows = []
    try:
        link = serial.Serial(port=args.port, baudrate=115200, timeout=args.timeout)
        link.dtr = link.rts = False
        collected = []
        while args.seconds is None or len(collected) < args.seconds:
            collected.append(link.readline())
    except (OSError, ValueError) as error:
        print(f"{args.port}: cannot record ({error})")
        return 1
    prefix = "record"
    try:
        rows = record_rows(collected, label, prefix)
    except ValueError as malformed:
        print(str(malformed))
        return 1
    with open(args.output, "a", buffering=1) as out:
        for row in rows:
            out.write(__import__("json").dumps(row) + "\n")
    print(f"{args.output}: {len(rows)} rows, class {args.label!r} ({label})")
    return 0


def parser():
    top = argparse.ArgumentParser(prog="n3", description="n³, an engine for local adaptive systems")
    commands = top.add_subparsers(dest="command", required=True)
    p = commands.add_parser("derive", help="what n³ derives from a project's file")
    p.add_argument("deployment")
    p.set_defaults(run=derive_command)
    p = commands.add_parser("inspect", help="what a bundle holds")
    p.add_argument("bundle")
    p.set_defaults(run=inspect_command)
    p = commands.add_parser("check", help="the golden vectors on a runtime")
    p.add_argument("sets", nargs="*", help="vector set folders (default: every set in spec/vectors)")
    p.set_defaults(run=check_command)
    p = commands.add_parser("build", help="a project's bundles, from its deployment file and node types")
    p.add_argument("deployment")
    p.add_argument("--out", default="build")
    p.set_defaults(run=build_command)
    p = commands.add_parser("record", help="capture a labelled youth scene from a recorder firmware")
    p.add_argument("--port", required=True, help="the board's serial port")
    p.add_argument("--deployment", required=True, help="the project's n3.toml")
    p.add_argument("--label", required=True, help="the scene's class name in the output")
    p.add_argument("--output-name", default=None, help="the output whose youth the capture feeds (default: the first)")
    p.add_argument("--output", default="youth.jsonl", help="the youth file to append to")
    p.add_argument("--timeout", type=float, default=5, help="serial timeout in seconds")
    p.add_argument("--seconds", type=int, default=None, help="number of lines to capture before stopping")
    p.set_defaults(run=record_command)
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
