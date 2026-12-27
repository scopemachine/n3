"""What `n3 build` writes for a firmware (spec/deployment.md, "What a build writes"): one folder per device with n³'s C,
the cores of its intakes, the list of both and the bundle, which compiles with nothing else at hand."""

import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from n3 import firmware, front
from n3.cli import main
from n3.core import WARNINGS
from n3.project import build_project
from n3.runtime import NO_DECISION, DeviceLoop

OUTSIDE = Path(__file__).resolve().parent / "outside"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(front, "_registry", dict(front._registry))


@pytest.fixture
def project(tmp_path):
    return Path(shutil.copytree(OUTSIDE / "project", tmp_path / "project"))


def compiled(folder, out):
    sources = [str(p) for part in ("n3/src/*.c", "n3_plugins/*.c", "n3_plugins/*/*.c") for p in folder.glob(part)]
    subprocess.run(["gcc", *WARNINGS, "-fno-strict-aliasing", "-O1", f"-I{folder}/n3/include", f"-I{folder}/n3/src",
                    f"-I{folder}/n3_plugins", "-o", str(out), *sources], check=True)
    return out


def test_the_folder_alone_is_a_firmware_that_decides_as_the_build_says(project, tmp_path):
    """Pads pressed at random, the lamp corrected towards "on while pad 2 is held": the folder's C and Python agree on
    every tick, and the lamp learns it."""
    assert main(["build", str(project / "n3.toml")]) == 0
    folder = project / "out" / "board"
    rng, ticks = np.random.default_rng(1), 600
    frames = np.repeat(rng.integers(0, 2, (ticks // 10, 4)) * 255, 10, axis=0).astype(np.uint8)
    loop, now = DeviceLoop((folder / "board.n3b").read_bytes()), [None]
    loop.frame("pads", lambda: now[0])
    button, presses, decisions = loop.feedback("button"), np.zeros(ticks, np.uint8), []
    for t, frame in enumerate(frames):
        if t % 10 == 9 and decisions[-1] not in (NO_DECISION, int(frames[t - 1, 1] > 0)):
            loop.press(button)
            presses[t] = 1
        now[0] = frame.tobytes()
        decisions.append(loop.tick().decisions[0])
    held = frames[-200:, 1] > 0
    assert (np.array(decisions[-200:]) == held).mean() > 0.85 and 0.2 < held.mean() < 0.8
    (tmp_path / "frames").write_bytes(frames.tobytes())
    (tmp_path / "presses").write_bytes(presses.tobytes())
    shutil.copy(OUTSIDE / "firmware.c", folder / "n3" / "src")        # beside n³'s, for `compiled` to take it
    moved = Path(shutil.move(folder, tmp_path / "elsewhere"))
    shutil.rmtree(project)
    subprocess.run([str(compiled(moved, tmp_path / "firmware")), str(moved / "board.n3b"), str(tmp_path / "frames"),
                    str(tmp_path / "presses"), str(tmp_path / "decided")], check=True)
    assert (tmp_path / "decided").read_bytes() == bytes(decisions)


def built(project):
    for name in [n for n in sys.modules if n.split(".")[0] == "intakes"]:                  # read again, as a new build does
        del sys.modules[name]
    (device,) = build_project(project / "n3.toml")
    return device


def test_a_second_build_touches_only_what_changed(project, tmp_path):
    """A firmware's own build compiles again what is newer, so what did not change keeps its time."""
    folder = tmp_path / "board"
    firmware.write([(folder, built(project))])
    (folder / "notes.txt").write_text("mine")
    times = {p: p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file()}
    text = (project / "n3.toml").read_text()
    (project / "n3.toml").write_text(text.replace("longest_s = 6", "longest_s = 9"))
    firmware.write([(folder, built(project))])
    changed = {p.name for p, before in times.items() if p.stat().st_mtime_ns != before}
    assert changed == {"board.n3b"}
    (project / "intakes" / "holds.py").write_text("""
import numpy as np
from n3.v1 import Frame, Intake, ops

class Holds(Intake):
    takes = Frame("touch", (1, 4, 1))

    def __init__(self, longest_s):
        pass

    def runs(self, x, build):
        return {"all": ops.scale(x, 1)}

    def experience(self, build):
        return np.full((50, 1, 4, 1), 9, np.uint8)
""")
    firmware.write([(folder, built(project))])                            # its C is no longer used, and goes
    assert not list(folder.rglob("holds*")) and "holds" not in (folder / "n3_plugins" / "n3_plugins.c").read_text()
    assert (folder / "notes.txt").read_text() == "mine"


def test_the_firmware_gets_the_c_the_build_compiled_though_the_file_has_changed_since(project, tmp_path):
    source = project / "intakes" / "holds.c"
    source.write_text(source.read_text().replace("at least one tick", "one tick or more"))
    compiled_from, device = source.read_text(), built(project)
    source.write_text("being edited")
    firmware.write([(tmp_path / "board", device)])
    given = (tmp_path / "board" / "n3_plugins" / "holds" / "holds.c").read_text()
    assert given.startswith(compiled_from) and "being edited" not in given


def test_a_file_it_did_not_write_is_never_written_over(project, tmp_path):
    folder = tmp_path / "board"
    (folder / "n3" / "src").mkdir(parents=True)
    (folder / "n3" / "src" / "n3_node.c").write_text("mine")
    with pytest.raises(ValueError, match="n3_node.c"):
        firmware.write([(folder, built(project))])
    assert [p.name for p in folder.rglob("*") if p.is_file()] == ["n3_node.c"]


def test_a_list_that_names_a_file_outside_the_folder_reaches_none(project, tmp_path):
    folder = tmp_path / "board"
    firmware.write([(folder, built(project))])
    (tmp_path / "precious").write_text("mine")
    listed = folder / firmware.LIST
    listed.write_text(listed.read_text() + "../precious\n")
    firmware.write([(folder, built(project))])
    assert (tmp_path / "precious").read_text() == "mine"


def test_of_two_devices_neither_is_written_when_one_cannot_be(project, tmp_path):
    (tmp_path / "second").mkdir()
    (tmp_path / "second" / "board.n3b").write_text("mine")
    with pytest.raises(ValueError, match="second"):
        firmware.write([(tmp_path / "first", built(project)), (tmp_path / "second", built(project))])
    assert not (tmp_path / "first").exists()


def test_the_folder_says_the_block_its_device_was_given(project, tmp_path):
    firmware.write([(tmp_path / "board", built(project))])
    stated = tomllib.loads((tmp_path / "board" / "device.toml").read_text())
    assert stated == {"devices": [{"name": "board", "bytes": 8192}]}
    (project / "n3.toml").write_text((project / "n3.toml").read_text().replace("bytes = 8192\n", ""))
    firmware.write([(tmp_path / "board", built(project))])
    assert not (tmp_path / "board" / "device.toml").exists()          # nothing stated, nothing made up


def test_a_front_offered_by_hand_is_not_left_out_in_silence(project, tmp_path, capsys):
    """Its C is a library n³ was handed, whose source it cannot copy; the bundle alone is still written."""
    shutil.copy(OUTSIDE / "n3_echo.c", project / "intakes")
    (project / "intakes" / "holds.py").write_text("""
import subprocess, tempfile
import numpy as np
from pathlib import Path
from n3 import _native, runtime
from n3.front import make_front, register
from n3.v1 import Frame, FrontV1, NodeV1

class Echo:
    name, version = "echo", 1
    read = write = staticmethod(bytes)

ECHO = Echo()
library = Path(tempfile.mkdtemp()) / "echo.so"
subprocess.run(["gcc", "-shared", "-fPIC", *_native.include_flags(), "-o", str(library),
                str(Path(__file__).with_name("n3_echo.c"))], check=True)
runtime.offer(library, "n3_echo_plugin")
register(ECHO)

class Front(FrontV1):
    def make(self):
        return make_front(ECHO, bytes([1, 4, 255])), [[(4, 1.0, 255)]]

class Holds(NodeV1):
    reads = Frame("touch", (1, 4, 1))

    def __init__(self, longest_s):
        pass

    def front(self, build):
        return Front()

    def experience(self, build):
        return np.full((50, 1, 4, 1), 9, np.uint8)
""")
    assert main(["build", str(project / "n3.toml")]) == 1
    said = capsys.readouterr().out
    assert "nothing written" in said and "echo 1" in said and "core" in said and "--out" in said
    assert not (project / "out").exists()
    assert main(["build", str(project / "n3.toml"), "--out", str(tmp_path / "bundles")]) == 0
    assert [p.name for p in (tmp_path / "bundles").iterdir()] == ["board.n3b"]


def test_inspect_says_a_bundles_c_is_not_here_rather_than_damaged(project, tmp_path, monkeypatch, capsys):
    assert main(["build", str(project / "n3.toml"), "--firmware", str(tmp_path)]) == 0
    monkeypatch.setattr(front, "_registry", {k: v for k, v in front._registry.items() if k[0] != "holds"})
    capsys.readouterr()
    assert main(["inspect", str(tmp_path / "board" / "board.n3b")]) == 1
    said = capsys.readouterr().out
    assert "holds" in said and "not here" in said and "damaged" not in said

