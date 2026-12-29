"""Freeze the formats a release writes, so that every later runtime is checked against them (decision 85).

  python tools/freeze_formats.py 1.0      at 1.0, then at each release that changes a format's version
  python tools/freeze_formats.py --check  before a stable release: every version today's files carry is frozen

A corpus is spec/frozen/<release>/: the golden vector sets as that release wrote them (their bundles, snapshots and
messages, with what it computed from them) and the projects they are built from. python/tests/test_frozen_formats.py runs every
corpus on today's runtime, takes its snapshots back and reads its project files; an output that a later decision
changed on purpose is named in the corpus's changed.json, with that decision.
"""
import argparse
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)")
FORMATS = ("bundle", "snapshot", "protocol", "project")
SNAPSHOT_MAGIC = b"n3sn"
SNAPSHOT_FILES = ("local", "copy")
MESSAGE_FILE = "messages"  # whole messages, one a row (slice_v1)


class Tree:
    """Where a repository keeps the vectors, the projects they are built from and the frozen corpora."""

    def __init__(self, root=ROOT):
        self.vectors = root / "spec" / "vectors"
        self.projects = root / "tools" / "vector_projects"
        self.frozen = root / "spec" / "frozen"

    def corpora(self):
        return sorted(path for path in self.frozen.glob("*") if path.is_dir()) if self.frozen.is_dir() else []


def freeze(release, tree):
    """spec/frozen/<release>, written once: every vector set as it is, the projects they are built from, no change named yet."""
    if RELEASE.fullmatch(release) is None:
        raise SystemExit(f"{release!r} is not a release's number, as 1.0")
    corpus = tree.frozen / release
    if corpus.exists():
        raise SystemExit(f"{corpus} exists: a corpus is written once")
    for manifest in sorted(tree.vectors.glob("*/manifest.json")):
        shutil.copytree(manifest.parent, corpus / "vectors" / manifest.parent.name)
    (corpus / "projects").mkdir(parents=True)
    for project in sorted(tree.projects.glob("*.toml")):
        shutil.copy2(project, corpus / "projects" / project.name)
    (corpus / "changed.json").write_text("{}\n")
    return corpus


def rows(folder, name):
    """The rows of a set's array file, its manifest's last axis a row; none for a file the set leaves empty."""
    info = json.loads((folder / "manifest.json").read_text()).get("files", {}).get(name)
    if info is None or 0 in info["shape"]:
        return []
    data, size = (folder / f"{name}.bin").read_bytes(), info["shape"][-1]
    return [data[at:at + size] for at in range(0, len(data), size)]


def snapshot_rows(folder):
    """The snapshots a device set wrote, each cut to the length it states: [(scope, bytes)]."""
    return [(scope, row[:int.from_bytes(row[12:16], "little") + 32])
            for scope in SNAPSHOT_FILES for row in rows(folder, scope) if row[:4] == SNAPSHOT_MAGIC]


def versions(vectors, projects):
    """Each format's versions in the files: a bundle's at its bytes 4 and 5, a snapshot's and a message's at byte 4,
    a project file's `format`."""
    found = {name: set() for name in FORMATS}
    for bundle in vectors.glob("*/*.n3b"):
        found["bundle"].add(int.from_bytes(bundle.read_bytes()[4:6], "little"))
    for folder in (manifest.parent for manifest in vectors.glob("*/manifest.json")):
        found["snapshot"] |= {snapshot[4] for _, snapshot in snapshot_rows(folder)}
        found["protocol"] |= {row[4] for row in rows(folder, MESSAGE_FILE)}
    for project in projects.glob("*.toml"):
        found["project"].add(tomllib.loads(project.read_text())["format"])
    return found


def missing(tree):
    """What stops a stable release: no corpus at all, or a version today's files carry that none holds."""
    corpora = tree.corpora()
    if not corpora:
        return ["no frozen corpus: freeze this release first (tools/freeze_formats.py <release>)"]
    today, kept = versions(tree.vectors, tree.projects), {name: set() for name in FORMATS}
    for corpus in corpora:
        for name, found in versions(corpus / "vectors", corpus / "projects").items():
            kept[name] |= found
    return [f"{name} version {version} is in no frozen corpus: freeze this release (tools/freeze_formats.py)"
            for name in FORMATS for version in sorted(today[name] - kept[name])]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("release", nargs="?", help="the release whose formats to freeze, as 1.0")
    parser.add_argument("--check", action="store_true", help="every version today's files carry is frozen")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository (another, for the tests)")
    args = parser.parse_args(argv)
    if args.check == (args.release is not None):
        parser.error("give a release to freeze, or --check")
    tree = Tree(args.root)
    if args.check:
        problems = missing(tree)
        print("\n".join(problems) or "every format version is frozen", file=sys.stderr if problems else sys.stdout)
        return 1 if problems else 0
    print(freeze(args.release, tree))
    return 0


if __name__ == "__main__":
    sys.exit(main())
