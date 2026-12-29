"""docs/guide.md is enough alone (tools/guide.py plays it): every file and output in it is what n³ does now, what it shows is
what it claims, and its firmware runs from the folder its build writes."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import guide  # noqa: E402

SAID = guide.GUIDE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    folder = tmp_path_factory.mktemp("fan")
    return folder, guide.play(SAID, folder)


def test_the_guide_says_what_n3_does_now(played):
    now, said = played[1], SAID
    if os.environ.get("N3_LIB_DIR", "").endswith("lib-sanitised"):          # its guard bytes make every block larger
        now, said = (re.sub(r"block of [\d,]+ bytes", "block", text) for text in (now, said))
    assert now == said, "tools/guide.py --write, and read what changed"


def test_what_the_guide_shows_is_what_it_claims(played):
    """A figure may move with a rule; that the fan learns, both ways, and is useful from the start only with an idea may not."""
    def least(line, said):
        return [float(re.search(rf"{line}\s+right ([\d.]+) %", tried)[1]) for tried in said]
    tried = [body for language, _, body in guide._BLOCK.findall(played[1]) if language == "console" and "$ n3 try" in body]
    constant = max(float(share) for body in tried for share in re.findall(r"always given, (?:[\d.]+ % to )?([\d.]+) %", body))
    assert len(tried) == 2
    assert min(least("after, elsewhere", tried)) > 90 > constant and min(least("after a restart", tried)) > 90
    empty, started = least("before teaching", tried)
    assert empty < constant < started
    assert "learns from examples" in played[1] and all("said to be stuck after" in body for body in tried)


def test_its_firmware_runs_from_the_folder_its_build_wrote(played, tmp_path):
    """Off at 25 °C as it was built, on at the press, on at once after a restart, and the light on when the reading never moves."""
    folder, board = played[0], played[0] / "out" / "board"
    sources = [str(path) for pattern in ("n3/src/*.c", "n3/cores/*.c") for path in board.glob(pattern)]
    subprocess.run(["gcc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-fno-strict-aliasing", "-DN3_DEVICE_BYTES=16384",
                    f"-I{board}/n3/include", f"-I{board}/n3/src", f"-I{folder}", "-o", str(tmp_path / "fan"),
                    str(folder / "firmware.c"), str(Path(__file__).parent / "outside" / "fan_board.c"), *sources], check=True)

    def ran(seconds, press_at):
        told = {"BUNDLE": board / "board.n3b", "KEPT": tmp_path / "kept", "SECONDS": seconds, "PRESS_AT": press_at}
        return subprocess.run([str(tmp_path / "fan")], env={name: str(value) for name, value in told.items()}, check=True,
                              capture_output=True, text=True).stdout.splitlines()
    assert ran(120, 60) == ["0 fan off", "0 warning off", "60 fan on"]
    after = ran(1000, -1)
    assert after[:2] == ["0 fan on", "0 warning off"] and after[2].endswith("warning on") and len(after) == 3
    assert int(after[2].split()[0]) in range(899, 902)


def test_the_guide_is_played_with_this_checkouts_package(tmp_path, monkeypatch):
    """Its commands run in the project's folder, where a relative PYTHONPATH (CI's) leads nowhere."""
    monkeypatch.setenv("PYTHONPATH", "python")
    text = "```python where.py\nimport n3e\nprint(n3e.__file__)\n```\n```console\n$ python where.py\n```\n"
    printed = guide.play(text, tmp_path).split("$ python where.py\n")[1].splitlines()[0]
    assert Path(printed) == ROOT / "python" / "n3e" / "__init__.py"
