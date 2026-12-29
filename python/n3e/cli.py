"""The n3 command (`python -m n3e`, or `n3` once the package n3e is installed).

    n3 new     <folder>                                   a small project to start from, which builds and tries as it is
    n3 try     [<n3.toml>]                                plays a project's trial to its device on this computer: does it
                                                         learn, does it know after a restart, does it say a sensor stuck
    n3 derive  <deployment.toml>                          what n³ derives from a project's file
    n3 inspect <bundle.n3b>                               what a bundle holds
    n3 check   [<set> ...]                                the golden vectors on the runtime (all of spec/vectors by default)
    n3 build   [<n3.toml>] [--firmware <folder>]          for each device of a project the folder its firmware compiles,
                                                         <folder>/<device> (default: out, beside the file)
    n3 build   [<n3.toml>] --web                          that folder, and in it page/, the device for a web page
    n3 build   [<n3.toml>] --out <folder>                 its device bundles alone, <folder>/<device>.n3b
    n3 build   [<n3.toml>] --pack <folder>                each device's pack, <folder>/<device>.n3p: its bundle and the
                                                         project's C, for a firmware built without the project
    n3 unpack  <device.n3p> [--firmware <folder>]         the folder its firmware compiles, from its pack
                                                         (default: out, beside the pack)
    n3 --version                                          which n³ this is

A project's intakes are classes inheriting n3e.v1.Intake, whose files its deployment file names; n³ derives the rest
(spec/deployment.md, "Intakes"). Nothing is written unless every part builds.
Exit status: 0 done, 1 refused or failed, 2 a usage error.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from n3e import __version__
from n3e.deployment import NotStated, load

STARTER = Path(__file__).resolve().parent / "starter"
VECTORS = Path(__file__).resolve().parents[2] / "spec" / "vectors"


def new_command(args):
    folder = Path(args.folder)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        print(f"nothing written: {folder} is there already, and is not an empty folder")
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    for file in STARTER.iterdir():
        if file.is_file():                      # not the __pycache__ an import may have left
            shutil.copyfile(file, folder / file.name)
    toml = folder / "n3.toml"
    named = f"project = {json.dumps(folder.resolve().name, ensure_ascii=False)}"
    toml.write_text(toml.read_text(encoding="utf-8").replace('project = "starter"', named), encoding="utf-8")
    print(f"{toml}: the project. {folder / 'trial.py'}: what it is tried on.\nn3 try {toml}")
    return 0


def try_command(args):
    from n3e.trial import try_project
    try:
        tried = try_project(args.deployment, args.trial, args.runs, args.seed)
    except (NotStated, ValueError, OSError) as refused:
        print(f"not tried: {refused}", file=sys.stderr)
        return 1
    print(json.dumps(tried.record(), indent=1) if args.json else "\n".join(tried.lines()))
    return 0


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


def _learns(deployment, folder, output):
    from n3e.project import OnlyWhenBuilt, learning_of
    try:
        learning = learning_of(deployment, folder, output)
    except OnlyWhenBuilt:
        return "how it learns is chosen when it is built, from its views (n3 inspect says it of the bundle)"
    if not output.acts and deployment.reward_of(output.name) is not None:
        return f"learns what each class is worth from what it feels ({deployment.reward_of(output.name).name}), and from words"
    rebased = f"rebase shift {learning.rebase_shift}" if learning.rebase_shift else "not rebased"
    return f"{learning}, {rebased}{_why(deployment, output)}"


def _why(deployment, output):
    """Said where nothing in the project chose how the output learns: it follows from a number about memory."""
    if output.acts or output.learns is not None or output.reader is not None:
        return ""
    keeps = "bytes" if deployment.device_of(output.name).kept_bytes else "none"
    return f" (its device keeps {keeps}; {output.name} may state learns = \"examples\" or \"steps\")"


def _looked_at(deployment, name):
    from n3e import derive
    every, stuck = derive.look_ticks(deployment, name), derive.stuck_looks(deployment, name)
    return f"stuck after {stuck} ticks" if every == 1 else f"looked at every {every} ticks, stuck after {stuck} looks"


def derive_command(args):
    from n3e import derive
    try:
        deployment = load(args.deployment)
    except ValueError as refused:
        print(f"nothing derived: {refused}", file=sys.stderr)
        return 1
    derived, folder = _Derivation(), Path(args.deployment).resolve().parent
    print(f"project {deployment.project}")
    for found in deployment.inputs:
        looked = derived(f"input {found.name}", lambda: _looked_at(deployment, found.name))
        if looked:
            print(f"input {found.name}: {looked}")
    for output in deployment.outputs:
        learns = derived(f"output {output.name}", lambda: _learns(deployment, folder, output))
        if learns:
            print(f"output {output.name}: {learns}")
    for device in deployment.devices or ():
        day = derived(f"device {device.name}", lambda: derive.day_ticks(device))
        if deployment.health.commissioning_s is None:       # no health, as build_project takes it
            health = "no health"
        else:
            health = f"commissioning {derive.commissioning_nights(deployment)} nights"
        if day:
            print(f"device {device.name}: tick {device.tick_ms:g} ms, day {day} ticks, {health}")
    for problem in dict.fromkeys(derived.problems):
        print(f"not derived, {problem}")
    return 1 if derived.problems else 0


def _describe(bundle):
    if bundle.resolver is not None:
        r, receiver = bundle.resolver, bundle.receiver
        learns = bundle.learning or "learns nothing"
        return (f"reader, sender {r.sender_id}, task {r.task}, {receiver.weights.shape[1]} classes over "
                f"{len(receiver.senders)} senders, {learns}")
    if bundle.policy is not None:
        p, front = bundle.policy, bundle.front
        units = sum(port.count for port in bundle.ports)
        return (f"view, sender {p.sender_id}, front {front.runs.name} {front.runs.version}, {units} units, "
                f"heartbeat every {p.heartbeat_ticks} ticks")
    if bundle.receiver is not None:
        return f"receiver, {bundle.receiver.weights.shape[1]} classes over {len(bundle.receiver.senders)} senders"
    raise ValueError("neither a view, a reader nor a receiver")


def _describe_device(device):
    from n3e.bundle import read_bundle
    lines = [f"device {device.device_id}, {len(device.parts)} parts, a tick of {device.tick_us} us, a day of "
             f"{device.day_ticks} ticks, " + (f"health after {device.commissioning_nights} nights of commissioning"
                                              if device.commissioning_nights else "no health")]
    for part in device.parts:
        if part.kind == "view":
            every = device.inputs_every[part.index]
            lines.append(f"  view {part.sender_id} reads {device.inputs[part.index]}{f' every {every} ticks' if every > 1 else ''}: "
                         f"{_describe(read_bundle(part.bundle))}")
        else:
            lines.append(f"  reader {part.sender_id} decides {device.outputs[part.index]}: "
                         f"{_describe(read_bundle(part.bundle))}")
    lines += [f"  feedback {f.name} corrects {device.outputs[f.output]}"
              + ("" if f.names is None else f", naming class {f.names}")
              + (f", up to {f.late} ticks late" if f.late else "") for f in device.feedback]
    lines += [_describe_reward(device, r) for r in device.rewards]
    return "\n".join(lines)


def _describe_reward(device, r):
    from n3e.critics import outcome
    if r.critic == outcome.NAME:
        settings = outcome.Settings.read(r.settings)
        words = [f"{f.name} {weight}" for f, weight in zip((f for f in device.feedback if f.output == r.output), settings.word_weights)]
        return (f"  reward {r.name} says what each class of {device.outputs[r.output]} is worth, within {settings.window} ticks"
                + (f"; a word counts: {', '.join(words)}" if words else ""))
    return (f"  reward {r.name} judges {device.outputs[r.output]} by the critic {r.critic} {r.version}, from {len(r.reads)} "
              f"readings and the acts {', '.join(r.acts)}")


def inspect_command(args):
    from n3e.bundle import is_device_bundle, read_bundle, read_device_bundle
    from n3e.front import Unsupported
    data = Path(args.bundle).read_bytes()
    try:
        if is_device_bundle(data):
            print(f"{_describe_device(read_device_bundle(data))}\n{len(data)} bytes")
            return 0
        bundle = read_bundle(data)
        print(f"{_describe(bundle)}; {len(data)} bytes")
    except Unsupported as elsewhere:
        print(f"{args.bundle}: runs a core of its project's own, which is not here ({elsewhere})")
        return 1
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
        from n3e.conformance import check_vectors   # loads the C runtime: only the check needs it
    except RuntimeError as refused:
        print(f"{folders[0].name}: failed ({refused})")
        return 1
    failed = False
    for folder in folders:
        try:
            wrong = check_vectors(folder)
            result = ", ".join(wrong) if wrong else "ok"
        except (AssertionError, ValueError, RuntimeError, OSError) as refused:
            result = f"failed ({refused})"
        failed |= result != "ok"
        print(f"{folder.name}: {result}")
    return 1 if failed else 0


def _write_alone(folder, files):
    """What --out and --pack write: [(name, bytes)] in `folder`, which is made. The paths written."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files:
        (folder / name).write_bytes(data)
    return [folder / name for name, _ in files]


def _finish_the_page(folder, device):
    """False when its C does not compile for a page."""
    from n3e.firmware import compile_page
    page = folder / "page"
    try:
        compiled = compile_page(folder)
    except ValueError as refused:
        print(f"{page}: written but for its {device.name}.wasm: {refused}")
        return False
    if compiled:
        print(f"{page}: the device for a page, which serves these files and opens Device.from(\"{device.name}\") (n3.js); "
              f"`view {folder / 'web' / 'check.mjs'}` checks it against this computer")
    else:
        print(f"{page}: the device for a page but for its {device.name}.wasm, since clang or wasm-ld is not here: run "
              f"`sh {folder / 'web' / 'compile.sh'}` where they are")
    return True


def _write_build(args, devices):
    """What `build` was asked for, written whole: each device's bundle or pack, by its path."""
    from n3e import firmware, pack
    if args.out is not None:
        return _write_alone(Path(args.out), [(f"{d.name}.n3b", d.device_bundle()) for d in devices])
    if args.pack is not None:
        return _write_alone(Path(args.pack), [(f"{d.name}{pack.SUFFIX}", pack.packed(d)) for d in devices])
    out = Path(args.firmware or Path(args.deployment).parent / "out")
    firmware.write([(out / device.name, device) for device in devices], web=args.web)
    return [out / device.name / f"{device.name}.n3b" for device in devices]


def build_command(args):
    from n3e import limits
    from n3e.project import build_project
    alone = args.out is not None or args.pack is not None
    if alone and args.web:
        print("nothing written: --out and --pack write their files alone; --web goes with --firmware")
        return 2
    try:
        devices = build_project(args.deployment)
        needs = [limits.check(device.device_bundle(), device.name, device.bytes) for device in devices]
        written = _write_build(args, devices)
    except (NotStated, ValueError, OSError) as refused:
        print(f"nothing written: {refused}")
        return 1
    whole = True
    for path, device, need in zip(written, devices, needs):
        parts = ", ".join(f"{p.name} {p.sender_id}" for p in (*device.views, *device.readers))
        print(f"{path}: {path.stat().st_size} bytes; device {device.device_id}; {parts}")
        print(f"{path}: n3 needs a block of {need:,} bytes for it (the host's layout)")
        if args.pack is not None:
            print(f"{path}: where the firmware is built, `n3 unpack {path.name}` writes what it compiles")
        elif not alone:
            print(f"{path.parent}: all that its firmware compiles, n³'s C included")
        if args.web:
            whole = _finish_the_page(path.parent, device) and whole
    return 0 if whole else 1


def unpack_command(args):
    from n3e.pack import unpack
    given = Path(args.pack)
    try:
        folder = unpack(given.read_bytes(), Path(args.firmware or given.parent / "out"))
    except (ValueError, OSError) as refused:
        print(f"{given}: not unpacked, nothing written: {refused}")
        return 1
    print(f"{folder}: all that its firmware compiles, n³'s C included")
    return 0


def snapshot_command(args):
    from n3e.snapshot import check
    try:
        snapshot = check(Path(args.bundle).read_bytes(), Path(args.snapshot).read_bytes())
    except (ValueError, OSError) as refused:
        print(f"{args.snapshot}: refused, {refused}")
        return 1
    print(f"{args.snapshot}: a device of {args.bundle} takes it (a {snapshot.scope} snapshot, "
          f"{len(snapshot.body)} bytes of readers{' and days' if snapshot.scope == 'local' else ''})")
    return 0


def carry_command(args):
    from n3e.snapshot import carry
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
    top.add_argument("--version", action="version", version=f"n3 {__version__}")
    commands = top.add_subparsers(dest="command", required=True)
    p = commands.add_parser("new", help="a small project to start from, in a new folder")
    p.add_argument("folder")
    p.set_defaults(run=new_command)
    p = commands.add_parser("try", help="play a project's trial to its device, on this computer")
    p.add_argument("deployment", nargs="?", default="n3.toml")
    p.add_argument("--trial", default="trial", metavar="TYPE", help="the trial's file from the project's folder, without its "
                                                                    ".py (default: trial)")
    p.add_argument("--runs", type=int, default=3, help="how many devices are taught, each in its own world (default: 3)")
    p.add_argument("--seed", type=int, default=1, help="the first run's (default: 1)")
    p.add_argument("--json", action="store_true", help="what came of it as JSON, every run by itself")
    p.set_defaults(run=try_command)
    p = commands.add_parser("derive", help="what n³ derives from a project's file")
    p.add_argument("deployment")
    p.set_defaults(run=derive_command)
    p = commands.add_parser("inspect", help="what a bundle holds")
    p.add_argument("bundle")
    p.set_defaults(run=inspect_command)
    p = commands.add_parser("check", help="the golden vectors on a runtime")
    p.add_argument("sets", nargs="*", help="vector set folders (default: every set in spec/vectors)")
    p.set_defaults(run=check_command)
    p = commands.add_parser("build", help="what each device of a project runs, from its deployment file and intakes")
    p.add_argument("deployment", nargs="?", default="n3.toml")
    where = p.add_mutually_exclusive_group()
    where.add_argument("--firmware", metavar="DIR", help="where each device's folder goes, with all that its firmware "
                                                         "compiles (default: out, beside the deployment file)")
    where.add_argument("--out", metavar="DIR", help="write the bundles alone, in DIR, for a firmware that has n³'s C "
                                                    "by other means")
    where.add_argument("--pack", metavar="DIR", help="write each device's pack in DIR, its bundle and the project's C, for "
                                                     "`n3 unpack` where the firmware is built (experimental)")
    p.add_argument("--web", action="store_true", help="also page/, the device compiled for a web page, and what checks it "
                                                      "(compiling it needs clang and wasm-ld)")
    p.set_defaults(run=build_command)
    p = commands.add_parser("unpack", help="the folder a firmware compiles, from a device's pack")
    p.add_argument("pack")
    p.add_argument("--firmware", metavar="DIR", help="where the device's folder goes (default: out, beside the pack)")
    p.set_defaults(run=unpack_command)
    p = commands.add_parser("snapshot", help="whether a device of a bundle takes a snapshot of what one learnt")
    p.add_argument("bundle")
    p.add_argument("snapshot")
    p.set_defaults(run=snapshot_command)
    p = commands.add_parser("carry", help="a copy of what a device learnt, carried into a bundle that adds views")
    p.add_argument("old", help="the bundle the copy was written on")
    p.add_argument("new", help="the bundle with the views added")
    p.add_argument("copy")
    p.add_argument("--out", required=True)
    p.set_defaults(run=carry_command)
    return top


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except OSError as refused:                  # a file or folder of the person's, whichever command was given it
        print(f"n3 {args.command}: {refused}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
