"""A release's notes, from its section of CHANGELOG.md, as a page of its own: its headings one level up.

  python tools/release_notes.py 0.5.0            (or 0.5.0-rc.1, or 0.5.0rc1: the notes of the release it leads to)

release.yml puts them in the draft. Exits 1, printing no notes, when the changelog has none for it.
"""
import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def notes(changelog, version):
    """The section of `version` in the changelog's text; None when it has none."""
    release = re.match(r"\d+\.\d+\.\d+", version)
    sections = dict(re.findall(r"^## (\S+)\n(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL))
    section = sections.get(release[0], "").strip() if release else ""
    return re.sub(r"^#(#+ )", r"\1", section, flags=re.MULTILINE) or None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: release_notes.py VERSION")
    found = notes(CHANGELOG.read_text(), sys.argv[1])
    if found is None:
        sys.exit(f"CHANGELOG.md has no notes for {sys.argv[1]}: write its section first")
    print(found)
