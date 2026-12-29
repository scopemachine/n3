"""What `n3 build --web` writes (spec/deployment.md, "What a page serves"). That the page's device does what this computer's does
is checked where there is clang and node: tools/web.sh."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from n3e import parity, seen
from n3e.cli import main
from n3e.runtime import DeviceLoop
from tests.test_seen import HERE, build

PAGE = {"n3.js", "board.n3b", "board.json", "board.wasm"}
COMPILES = all(map(shutil.which, ("sh", "clang", "wasm-ld")))


@pytest.fixture
def project(tmp_path):
    return Path(shutil.copytree(HERE / "outside" / "project", tmp_path / "project"))


def files(folder):
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_the_page_is_a_folder_a_page_serves_and_goes_with_the_next_build_without_it(project, capsys):
    assert main(["build", str(project / "n3.toml"), "--web"]) == 0
    folder = project / "out" / "board"
    assert files(folder / "page") == (PAGE if COMPILES else PAGE - {"board.wasm"})
    assert ("compile.sh" in capsys.readouterr().out) != COMPILES
    assert (folder / "page" / "board.n3b").read_bytes() == (folder / "board.n3b").read_bytes()
    assert (folder / "page" / "board.json").read_bytes() == (folder / "board.json").read_bytes()
    (folder / "page" / "board.wasm").touch()                # there too where compile.sh was run by hand
    assert main(["build", str(project / "n3.toml")]) == 0
    assert not (folder / "web").exists() and not (folder / "page").exists() and (folder / "board.json").is_file()


def test_a_wasm_of_an_older_build_does_not_stay_beside_a_newer_bundle(project, monkeypatch):
    main(["build", str(project / "n3.toml"), "--web"])
    older = project / "out" / "board" / "page" / "board.wasm"
    older.write_bytes(b"older")
    monkeypatch.setattr(shutil, "which", lambda tool: None)
    assert main(["build", str(project / "n3.toml"), "--web"]) == 0 and not older.exists()


def test_a_wasm_that_is_the_projects_own_is_not_written_over(project, capsys):
    page = project / "out" / "board" / "page"
    page.mkdir(parents=True)
    (page / "board.wasm").write_bytes(b"the project's")
    assert main(["build", str(project / "n3.toml"), "--web"]) == 1 and "board.wasm" in capsys.readouterr().out
    assert files(project / "out") == {"board/page/board.wasm"} and (page / "board.wasm").read_bytes() == b"the project's"


@pytest.mark.parametrize("name", ["project", "driver"])
def test_the_life_a_page_is_checked_on_meets_all_a_device_can(name, tmp_path):
    """A check of a life in which nothing happens would pass whatever the page's device did."""
    device = build(name, tmp_path)
    names = seen.names(device)
    played = parity.life(device, names)
    assert played == parity.life(device, names) == json.loads(json.dumps(played))
    told = {call for tick in played["ticks"] for call, *_ in tick["told"]}
    kinds = {"project": {"press", "reset", "forget", "restart", "missed"},
             "driver": {"target", "did", "reward", "taught", "reference", "restart", "missed"}}
    assert told == kinds[name]
    assert len({tick["digest"] for tick in played["ticks"]}) > len(played["ticks"]) / 2


def test_the_life_tells_one_changed_weight(tmp_path, monkeypatch):
    """The device of the page with a thing inside it off by one is not the same."""
    device = build("project", tmp_path)
    names = seen.names(device)
    as_built, output = parity.life(device, names), DeviceLoop.seen_output

    def off_by_one(loop, name):
        decided, weighed, always = output(loop, name)
        return decided, weighed, always + 1
    monkeypatch.setattr(DeviceLoop, "seen_output", off_by_one)
    assert all(a["digest"] != b["digest"] for a, b in zip(as_built["ticks"], parity.life(device, names)["ticks"]))


def test_the_compile_script_is_plain_sh():
    script = HERE.parents[1] / "runtime" / "web" / "compile.sh"
    subprocess.run(["sh", "-n", str(script)], check=True)
