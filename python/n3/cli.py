"""The n3 command (`python -m n3`, or `n3` once the package n3-engine is installed).

    n3 derive  <deployment.toml>                          what n³ derives from a project's file
    n3 inspect <bundle.n3b>                               what a bundle holds
    n3 check   [<set> ...]                                the golden vectors on the runtime (all of spec/vectors by default)
    n3 build   <n3.toml> [--out <folder>]                 a project's device bundles, <folder>/<device>.n3b, with the
                                                         block each one needs

A project's node types are classes inheriting n3.v1.NodeV1, which its deployment file names per node instance; n³
derives the rest (spec/deployment.md, "Node types"). Nothing is written unless every part builds.
Exit status: 0 done, 1 refused or failed, 2 a usage error.
"""
import argparse
import sys
from pathlib import Path

from n3.deployment import NotStated, load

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
    from n3 import derive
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
        if deployment.health.commissioning_s is None:       # no health, as build_project takes it
            health = "no health"
        else:
            health = f"commissioning {derive.commissioning_nights(deployment)} nights"
        if day:
            print(f"device {device.name}: day {day} ticks, {health}")
    for problem in dict.fromkeys(derived.problems):
        print(f"not derived, {problem}")
    return 1 if derived.problems else 0


def _describe(bundle):
    from n3.reader import NATURAL
    if bundle.resolver is not None:
        r, receiver = bundle.resolver, bundle.receiver
        learning = bundle.learning
        learns = "learns nothing" if learning is None else ("learns natural" if learning.kind == NATURAL else
                                                             f"learns from corrections, step {learning.step}")
        return (f"reader, sender {r.sender_id}, task {r.task}, {receiver.weights.shape[1]} classes over "
                f"{len(receiver.senders)} senders, {learns}")
    if bundle.policy is not None:
        p, front = bundle.policy, bundle.front
        units = sum(port.count for port in bundle.ports)
        return (f"node, sender {p.sender_id}, front {front.plugin.name} {front.plugin.version}, {units} units, "
                f"heartbeat every {p.heartbeat_ticks} ticks")
    if bundle.receiver is not None:
        return f"receiver, {bundle.receiver.weights.shape[1]} classes over {len(bundle.receiver.senders)} senders"
    raise ValueError("neither a node, a reader nor a receiver")


def _describe_device(device):
    from n3.bundle import read_bundle
    lines = [f"device {device.device_id}, {len(device.parts)} parts, a tick of {device.tick_us} us, a day of "
             f"{device.day_ticks} ticks, " + (f"health after {device.commissioning_nights} nights of commissioning"
                                              if device.commissioning_nights else "no health")]
    for part in device.parts:
        if part.kind == "node":
            lines.append(f"  node {part.sender_id} reads {device.inputs[part.index]}: {_describe(read_bundle(part.bundle))}")
        else:
            lines.append(f"  reader {part.sender_id} decides {device.outputs[part.index]}: "
                         f"{_describe(read_bundle(part.bundle))}")
    lines += [f"  feedback {name} corrects {device.outputs[output]}"
              + ("" if named is None else f", naming class {named}") for name, output, named, *_ in device.feedback]
    return "\n".join(lines)


def inspect_command(args):
    from n3.bundle import is_device_bundle, read_bundle, read_device_bundle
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
    folders = [Path(s) for s in args.sets] or sorted(p.parent for p in VECTORS.glob("*/manifest.json"))
    if not folders:
        print(f"no vector sets found under {VECTORS}: name set folders as arguments (n3 check <folder> ...)")
        return 1
    try:
        from n3.conformance import check_vectors   # loads the C runtime: only the check needs it
    except RuntimeError as refused:
        print(f"{folders[0].name}: failed ({refused})")
        return 1
    failed = False
    for folder in folders:
        try:
            wrong = check_vectors(folder)
            result = ", ".join(wrong) if wrong else "ok"
        except (AssertionError, ValueError, RuntimeError) as refused:
            result = f"failed ({refused})"
        failed |= result != "ok"
        print(f"{folder.name}: {result}")
    return 1 if failed else 0


def build_command(args):
    from n3 import limits
    from n3.project import build_project
    try:
        built = []
        for device in build_project(args.deployment):
            data = device.device_bundle()
            built.append((device, data, limits.check(data, device.name, device.bytes)))
    except (NotStated, ValueError, OSError) as refused:
        print(f"nothing written: {refused}")
        return 1
    Path(args.out).mkdir(parents=True, exist_ok=True)
    for device, data, need in built:
        path = Path(args.out) / f"{device.name}.n3b"
        path.write_bytes(data)
        parts = ", ".join(f"{p.name} {p.sender_id}" for p in (*device.nodes, *device.readers))
        print(f"{path}: {len(data)} bytes; device {device.device_id}; {parts}")
        print(f"{path}: n3 needs a block of {need:,} bytes for it (the host's layout)")
    return 0


def snapshot_command(args):
    from n3.snapshot import check
    try:
        snapshot = check(Path(args.bundle).read_bytes(), Path(args.snapshot).read_bytes())
    except (ValueError, OSError) as refused:
        print(f"{args.snapshot}: refused, {refused}")
        return 1
    print(f"{args.snapshot}: a device of {args.bundle} takes it (a {snapshot.scope} snapshot, "
          f"{len(snapshot.body)} bytes of readers{' and days' if snapshot.scope == 'local' else ''})")
    return 0


def carry_command(args):
    from n3.snapshot import carry
    try:
        carried = carry(Path(args.copy).read_bytes(), Path(args.old).read_bytes(), Path(args.new).read_bytes())
    except (ValueError, OSError) as refused:
        print(f"{args.copy}: not carried, nothing written: {refused}")
        return 1
    Path(args.out).write_bytes(carried)
    print(f"{args.out}: {args.copy} carried into {args.new} ({len(carried)} bytes), and a device of it takes it")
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
    p = commands.add_parser("snapshot", help="whether a device of a bundle takes a snapshot of what one learnt")
    p.add_argument("bundle")
    p.add_argument("snapshot")
    p.set_defaults(run=snapshot_command)
    p = commands.add_parser("carry", help="a copy of what a device learnt, carried into a bundle that adds nodes")
    p.add_argument("old", help="the bundle the copy was written on")
    p.add_argument("new", help="the bundle with the nodes added")
    p.add_argument("copy")
    p.add_argument("--out", required=True)
    p.set_defaults(run=carry_command)
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
