"""The n3 command: what n³ derives from a project's file, what a bundle holds, the golden vectors on either runtime,
and a project's bundles built and checked."""
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import n3e
from n3e.cli import main
from tests.test_project import BOUNDARY, LEVEL, VIEW

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "spec" / "vectors"
PROJECT = ROOT / "tools" / "vector_projects" / "n3.toml"


def test_it_says_which_n3_it_is(capsys):
    with pytest.raises(SystemExit) as done:
        main(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out == f"n3 {n3e.__version__}\n"


@pytest.mark.parametrize("command", [["derive", "{}"], ["try", "{}"], ["build", "{}"], ["inspect", "{}"], ["check", "{}"],
                                     ["snapshot", "{}", "{}"], ["carry", "{}", "{}", "{}", "--out", "{}"]], ids=lambda c: c[0])
def test_a_file_that_is_not_there_is_named_in_a_line_and_fails(command, tmp_path, capsys):
    """A person mistypes a name: they are told which, not shown where in n³'s code it was missed."""
    gone = tmp_path / "gone"
    assert main([word.format(gone) for word in command]) == 1
    said = capsys.readouterr()
    (line,) = (said.out + said.err).splitlines()
    assert str(gone) in line


def test_check_goes_on_after_a_folder_that_holds_no_set(tmp_path, capsys):
    assert main(["check", str(tmp_path), str(VECTORS / "reader_v1")]) == 1
    first, second = capsys.readouterr().out.splitlines()
    assert first.startswith(f"{tmp_path.name}: failed") and second == "reader_v1: ok"


def test_a_copy_that_cannot_be_written_is_said_in_a_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("n3e.snapshot.carry", lambda *read: b"a copy")
    file = tmp_path / "file"
    file.touch()
    assert main(["carry", str(file), str(file), str(file), "--out", str(tmp_path / "no-folder" / "copy")]) == 1
    (line,) = capsys.readouterr().err.splitlines()
    assert "no-folder" in line


@pytest.mark.parametrize("command", ["derive", "build", "try"])
def test_a_key_stated_wrongly_is_said_in_a_line(command, tmp_path, capsys):
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("tick_ms = 100", 'tick_ms = "often"'))
    assert main([command, str(toml)]) == 1
    said = capsys.readouterr()
    (line,) = (said.out + said.err).splitlines()
    assert "devices.board.tick_ms" in line and "often" in line


def test_derive_shows_what_n3_derives_from_the_file(capsys):
    assert main(["derive", str(PROJECT)]) == 0
    out = capsys.readouterr().out
    assert "input light-window: stuck after 3000 ticks" in out
    assert "output night-light: learns from examples, not rebased" in out
    assert "device board: tick 100 ms, day 864000 ticks, commissioning 2 nights" in out


@pytest.mark.parametrize("project", sorted(PROJECT.parent.glob("*.toml")), ids=lambda path: path.stem)
def test_derive_takes_every_project_here_that_builds(project, capsys):
    """The vectors are built from these files, so derive has nothing to refuse in them."""
    assert main(["derive", str(project)]) == 0, capsys.readouterr().out


def test_derive_and_inspect_say_how_often_a_slower_sensor_is_looked_at(capsys):
    """300 s at a look every 200 ms."""
    assert main(["derive", str(PROJECT.parent / "pace.toml")]) == 0
    out = capsys.readouterr().out
    assert "input light-window: stuck after 3000 ticks" in out
    assert "input light-lamp: looked at every 2 ticks, stuck after 1500 looks" in out
    assert main(["inspect", str(VECTORS / "device_pace_v1" / "device.n3b")]) == 0
    out = capsys.readouterr().out
    assert "reads light-lamp every 2 ticks: view" in out and "reads light-window: view" in out


@pytest.mark.parametrize("project, built", [("n3", "device_v1"), ("labels", "device_label_v1"), ("act", "device_act_v1")])
def test_derive_says_each_reader_learns_as_its_bundle_does(project, built, capsys):
    """The two commands on one project: `labels` has an output whose reader type chooses steps on a device that keeps
    bytes, `act` one that acts."""
    assert main(["inspect", str(VECTORS / built / "device.n3b")]) == 0
    in_bundle = dict(re.findall(r"decides (\S+): .* senders, (.*)", capsys.readouterr().out))
    assert main(["derive", str(PROJECT.parent / f"{project}.toml")]) == 0
    derived = dict(re.findall(r"output (\S+): (.*), (?:not rebased|rebase shift \d+)", capsys.readouterr().out))
    assert derived == in_bundle and len(derived) == 2


def test_inspect_does_not_call_a_reader_that_acts_one_of_steps(capsys):
    """A press corrects a decision; an output that acts is moved by targets, sides and rewards (arithmetic.md, 16l)."""
    assert main(["inspect", str(VECTORS / "device_act_v1" / "device.n3b")]) == 0
    steer, = (line for line in capsys.readouterr().out.splitlines() if "decides steer" in line)
    assert "acts, a target's step 128" in steer and "steps" not in steer


def _with_reader(folder, body):
    """A project of one output whose reader type's `learning` is `body`, on a device that keeps bytes."""
    (folder / "taught.py").write_text("from n3e.v1 import Examples, Reader, Steps\n\n\nclass Taught(Reader):\n"
                                      f"    def learning(self, build):\n        return {body}\n")
    sys.modules.pop("taught", None)
    toml = folder / "n3.toml"
    toml.write_text((BOUNDARY + VIEW).replace("rebase_s = 0", 'rebase_s = 0\nreader = "taught"')
                    .replace("kept_bytes = 0", "kept_bytes = 65536"))
    return str(toml)


def test_derive_takes_the_rebasing_from_the_reader_type_too(tmp_path, capsys):
    """51.2 s of 100 ms ticks are 2^9, whatever outputs.rebase_s says for the standard reader."""
    assert main(["derive", _with_reader(tmp_path, "Examples(rebase_s=51.2)")]) == 0
    assert "output led: learns from examples, rebase shift 9" in capsys.readouterr().out


@pytest.mark.parametrize("asks", ["build.units['light-slow'] > 4", "sum(build.units.values()) > 4",
                                  "build.features('light-slow', [0]).any()"])
def test_derive_says_when_only_the_build_can_tell_how_a_reader_learns(asks, tmp_path, capsys):
    """Units and features come of fitting the views, which derive does not do; it neither guesses nor calls it a fault."""
    assert main(["derive", _with_reader(tmp_path, f"Examples() if {asks} else Steps()")]) == 0
    out = capsys.readouterr().out
    assert "output led: how it learns is chosen when it is built" in out and "examples" not in out and "steps" not in out


@pytest.mark.parametrize("kept, how, why", [(0, "steps", "keeps none"), (65536, "examples", "keeps bytes")])
def test_derive_says_why_an_output_learns_as_it_does_when_nothing_chose_it(kept, how, why, tmp_path, capsys):
    toml = tmp_path / "n3.toml"
    text = (BOUNDARY + VIEW).replace("kept_bytes = 0", f"kept_bytes = {kept}")
    toml.write_text(text)
    assert main(["derive", str(toml)]) == 0
    said = capsys.readouterr().out
    assert re.search(f"output led: learns .*{how}, not rebased .*{why}.*may state learns", said)
    toml.write_text(text.replace('name = "led"', f'name = "led"\nlearns = "{how}"'))
    assert main(["derive", str(toml)]) == 0
    said = capsys.readouterr().out
    assert how in said and "may state" not in said


def test_derive_refuses_a_reader_type_that_learns_other_than_the_output_states(tmp_path, capsys):
    toml = Path(_with_reader(tmp_path, "Steps()"))
    toml.write_text(toml.read_text().replace('name = "led"', 'name = "led"\nlearns = "examples"'))
    assert main(["derive", str(toml)]) == 1
    assert "outputs.led.learns states 'examples' and its reader type chose 'steps'" in capsys.readouterr().out


def test_derive_names_what_is_not_stated_and_fails(tmp_path, capsys):
    unstated = tmp_path / "deployment.toml"
    unstated.write_text(PROJECT.read_text().replace("stuck_after_s = 300", "", 1))
    assert main(["derive", str(unstated)]) == 1
    assert "inputs.light-window.stuck_after_s is not stated" in capsys.readouterr().out


def test_derive_takes_a_project_without_health_as_the_build_does(tmp_path, capsys):
    without = tmp_path / "deployment.toml"
    without.write_text(PROJECT.read_text().replace("commissioning_s = 172800", "").replace('mute = "night"', ""))
    assert main(["derive", str(without)]) == 0
    out = capsys.readouterr().out
    assert "device board: tick 100 ms, day 864000 ticks, no health" in out and "not derived" not in out


def test_inspect_says_what_a_bundle_holds(capsys):
    assert main(["inspect", str(VECTORS / "view_v1" / "view.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("view, sender 4") and "front graph 2" in out
    assert main(["inspect", str(VECTORS / "reader_examples_v1" / "resolver.n3b")]) == 0
    assert "learns from examples" in capsys.readouterr().out


def test_inspect_in_a_fresh_process_reads_a_graph_bundle(tmp_path):
    """A subprocess shares no imports with this process, so no other test can have registered `graph` for it."""
    from n3e.bundle import write_bundle
    from n3e.policy import Policy
    from tests.test_bundle import parts as bundle_parts

    front, ports, _ = bundle_parts()
    board = tmp_path / "board.n3b"
    board.write_bytes(write_bundle(front=front, ports=ports, policy=Policy(4, 1, 20, 20, 1234)))
    env = {**os.environ, "PYTHONPATH": str(ROOT / "python") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    ran = subprocess.run([sys.executable, "-m", "n3e", "inspect", str(board)],
                         capture_output=True, text=True, env=env, check=False)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "front graph 2" in ran.stdout


def test_inspect_refuses_a_damaged_bundle(tmp_path, capsys):
    damaged = tmp_path / "view.n3b"
    damaged.write_bytes(b"N3B\0" + bytes(12))
    assert main(["inspect", str(damaged)]) == 1
    assert "damaged" in capsys.readouterr().out


def test_check_runs_the_vectors_on_the_runtime(capsys):
    sets = ("view_v1", "slice_v1", "leaky_bank_v1")
    assert main(["check", *(str(VECTORS / s) for s in sets)]) == 0
    assert capsys.readouterr().out.split("\n")[:3] == [f"{s}: ok" for s in sets]


def test_check_names_the_files_a_runtime_does_not_reproduce(tmp_path, capsys):
    shutil.copytree(VECTORS / "liveness_v1", tmp_path / "liveness_v1")
    state = tmp_path / "liveness_v1" / "state.bin"
    data = bytearray(state.read_bytes())
    data[0] ^= 1
    state.write_bytes(bytes(data))
    assert main(["check", str(tmp_path / "liveness_v1")]) == 1
    assert "liveness_v1: state" in capsys.readouterr().out


def test_check_with_no_set_runs_every_committed_one(capsys):
    assert main(["check"]) == 0
    out = capsys.readouterr().out
    assert all(f"{p.parent.name}: ok" in out for p in VECTORS.glob("*/manifest.json"))


def test_build_writes_each_devices_bundles(tmp_path, capsys):
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "light.txt").write_text("\n".join(str(r) for r in range(0, 4096, 4)))
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
                    .replace("rebase_s = 0", "rebase_s = 0") + VIEW)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["board.n3b"]
    out = capsys.readouterr().out
    assert "board.n3b" in out and "a block of" in out
    assert main(["inspect", str(tmp_path / "out" / "board.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("device 1, 2 parts") and "view light-slow" not in out and "view 2 reads light" in out


def test_build_refuses_a_device_whose_state_exceeds_its_bytes(tmp_path, capsys):
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "light.txt").write_text("\n".join(str(r) for r in range(0, 4096, 4)))
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
                    .replace("rebase_s = 0", "rebase_s = 0").replace("kept_bytes = 0", "kept_bytes = 0\nbytes = 1000")
                    + VIEW)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out and "devices.board.bytes" in out and not (tmp_path / "out").exists()


def test_build_refuses_a_device_whose_local_snapshot_exceeds_the_bytes_it_keeps(tmp_path, capsys):
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "light.txt").write_text("\n".join(str(r) for r in range(0, 4096, 4)))
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
                    .replace("rebase_s = 0", "rebase_s = 0").replace("kept_bytes = 0", "kept_bytes = 100") + VIEW)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out and "devices.board.kept_bytes is 100" in out and not (tmp_path / "out").exists()


def test_build_names_what_is_not_stated_and_writes_nothing(tmp_path, capsys):
    assert main(["build", str(PROJECT), "--out", str(tmp_path / "out")]) == 1
    assert "recording" in capsys.readouterr().out and not (tmp_path / "out").exists()
