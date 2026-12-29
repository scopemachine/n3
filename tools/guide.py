"""docs/guide.md, played: its files written to a folder, its commands run in order, its outputs compared with what they print.

    python tools/guide.py            whether the guide still says what n³ does; 1 when it does not
    python tools/guide.py --write    puts what the commands print now in the guide, to be read before it is kept

A fenced block names its file after its language (```toml n3.toml); a diff names the file it changes; a `console` block has the
commands, each after a `$`, and what they print. A block with neither is only read.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "guide.md"
_BLOCK = re.compile(r"^```(\w+)(?: (\S+))?\n(.*?)^```$", re.M | re.S)


def play(text, folder):
    """The guide's text with every output as printed now, its project made in `folder`."""
    def played(block):
        language, name, body = block.groups()
        if language == "console":
            return block[0].replace(body, _run(body, folder))
        if language == "diff":
            _change(folder / name, body)
        elif name:
            (folder / name).write_text(body, encoding="utf-8")
        return block[0]
    return _BLOCK.sub(played, text)


def _run(body, folder):
    """The block's commands, each followed by what it prints."""
    commands = [line[2:] for line in body.splitlines() if line.startswith("$ ")]
    return "".join(f"$ {command}\n{_printed(command, folder)}" for command in commands)


def _printed(command, folder):
    program, *args = command.split()
    known = {"n3": [sys.executable, "-m", "n3e"], "python": [sys.executable]}
    # This checkout's package by its absolute path: a relative PYTHONPATH leads nowhere from the project's folder.
    paths = [str(ROOT / "python"), os.environ.get("PYTHONPATH", "")]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, paths))}
    done = subprocess.run([*known[program], *args], cwd=folder, env=env, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"the guide's `{command}` failed: {done.stderr.strip()}")
    return done.stdout


def _change(path, diff):
    lines = diff.splitlines(keepends=True)
    before, after = ("".join(line[1:] for line in lines if line[0] in kept) for kept in (" -", " +"))
    text = path.read_text(encoding="utf-8")
    if text.count(before) != 1:
        raise RuntimeError(f"the guide changes what {path.name} does not have once: {before!r}")
    path.write_text(text.replace(before, after), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true")
    write = parser.parse_args().write
    said = GUIDE.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        now = play(said, Path(folder))
    if write:
        GUIDE.write_text(now, encoding="utf-8")
    elif now != said:
        print("docs/guide.md does not say what n³ does now: tools/guide.py --write, and read it", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
