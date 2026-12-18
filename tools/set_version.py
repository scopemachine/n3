"""Write one release number in every place that states it, each in its own tool's notation.

  python tools/set_version.py 1.0.0-beta.2

The number is Cargo's, the tag's without its v: 1.0.0, or 1.0.0-alpha.N, -beta.N, -rc.N. Python's notation (PEP 440:
1.0.0b2) and CMake's (numbers only: 1.0.0) are derived from it. python/tests/test_packaging.py holds the places to
each other. A place that no longer states a version stops the run before any file is written.
"""
import argparse
import re
import sys
from pathlib import Path

NUMBER = r"(?:0|[1-9]\d*)"
CARGO = re.compile(rf"({NUMBER}\.{NUMBER}\.{NUMBER})(?:-(alpha|beta|rc)\.([1-9]\d*))?")
PEP440_STAGES = {"alpha": "a", "beta": "b", "rc": "rc"}

# Each place is the text around the version (two groups, the version between them) in a notation of the number.
OWN_VERSION_LINE = r'^(version = ")[^"]+(")$'
OWN_CRATE_IN_LOCK = r'(name = "(?:n3|n3-check|n3-sys|n3-microbit)"\nversion = ")[^"]+(")'
PATH_DEPENDENCY = r'(\bversion = ")[^"]+(", path = )'
PLACES = (
    ("pyproject.toml", "python", (OWN_VERSION_LINE,)),
    ("runtime/n3/CMakeLists.txt", "numbers", (r"(project\(n3 VERSION )\S+( LANGUAGES)",)),
    ("rust/Cargo.toml", "cargo", (OWN_VERSION_LINE,)),
    ("rust/n3/Cargo.toml", "cargo", (PATH_DEPENDENCY,)),
    ("rust/n3-check/Cargo.toml", "cargo", (PATH_DEPENDENCY,)),
    ("rust/apps/microbit/Cargo.toml", "cargo", (OWN_VERSION_LINE, PATH_DEPENDENCY)),
    ("rust/Cargo.lock", "cargo", (OWN_CRATE_IN_LOCK,)),
    ("rust/apps/microbit/Cargo.lock", "cargo", (OWN_CRATE_IN_LOCK,)),
)


def notations(version):
    found = CARGO.fullmatch(version)
    if found is None:
        raise SystemExit(f"{version!r} is not Cargo's notation of a release: 1.0.0, or 1.0.0-beta.2 "
                         "(the stages are alpha, beta and rc)")
    numbers, stage, count = found.groups()
    return {"cargo": version, "numbers": numbers, "python": numbers + (PEP440_STAGES[stage] + count if stage else "")}


def rewritten(root, version):
    written = notations(version)
    texts = {}
    for name, notation, patterns in PLACES:
        text = (root / name).read_text()
        for pattern in patterns:
            text, found = re.subn(pattern, lambda match: match[1] + written[notation] + match[2], text,
                                  flags=re.MULTILINE)
            if found == 0:
                raise SystemExit(f"{name} states no version where {pattern} looks: the script and the file disagree")
        texts[name] = text
    return texts


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="Cargo's notation, as the tag names it without the v")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1], help="the checkout")
    arguments = parser.parse_args(argv)
    root = arguments.root
    texts = rewritten(root, arguments.version)
    changed = [name for name, text in texts.items() if text != (root / name).read_text()]
    for name in changed:
        (root / name).write_text(texts[name])
    print(f"{arguments.version}: {len(changed)} of {len(PLACES)} files changed", *changed, sep="\n  ")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
