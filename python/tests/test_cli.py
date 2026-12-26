"""The n3 command: what n³ derives from a project's file, what a bundle holds, the golden vectors on either runtime,
and a project's bundles built and checked."""
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from n3.cli import main
from tests.test_project import BOUNDARY, LEVEL, NODE

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / "spec" / "vectors"
DEMO = ROOT / "tools" / "demo" / "n3.toml"


def test_derive_shows_what_n3_derives_from_the_file(capsys):
    assert main(["derive", str(DEMO)]) == 0
    out = capsys.readouterr().out
    assert "tick 100 ms" in out
    assert "input light-window: stuck after 3000 ticks" in out
    assert "output night-light: learns natural, not rebased" in out
    assert "device board: day 864000 ticks, commissioning 2 nights" in out


@pytest.mark.parametrize("project", sorted(DEMO.parent.glob("*.toml")), ids=lambda path: path.stem)
def test_derive_takes_every_project_here_that_builds(project, capsys):
    """The vectors are built from these files, so derive has nothing to refuse in them."""
    assert main(["derive", str(project)]) == 0, capsys.readouterr().out


def test_derive_names_what_is_not_stated_and_fails(tmp_path, capsys):
    unstated = tmp_path / "deployment.toml"
    unstated.write_text(DEMO.read_text().replace("stuck_after_s = 300", "", 1))
    assert main(["derive", str(unstated)]) == 1
    assert "inputs.light-window.stuck_after_s is not stated" in capsys.readouterr().out


def test_derive_takes_a_project_without_health_as_the_build_does(tmp_path, capsys):
    without = tmp_path / "deployment.toml"
    without.write_text(DEMO.read_text().replace("commissioning_s = 172800", "").replace('mute = "night"', ""))
    assert main(["derive", str(without)]) == 0
    out = capsys.readouterr().out
    assert "device board: day 864000 ticks, no health" in out and "not derived" not in out


def test_inspect_says_what_a_bundle_holds(capsys):
    assert main(["inspect", str(VECTORS / "node_v1" / "node.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("node, sender 4") and "front graph 2" in out
    assert main(["inspect", str(VECTORS / "natural_v1" / "resolver.n3b")]) == 0
    assert "learns natural" in capsys.readouterr().out


def test_inspect_in_a_fresh_process_reads_a_graph_bundle(tmp_path):
    """A subprocess shares no imports with this process, so no other test can have registered `graph` for it."""
    from n3.bundle import write_bundle
    from n3.policy import Policy
    from tests.test_bundle import parts as bundle_parts

    front, ports, _ = bundle_parts()
    board = tmp_path / "board.n3b"
    board.write_bytes(write_bundle(front=front, ports=ports, policy=Policy(4, 1, 20, 20, 1234)))
    env = {**os.environ, "PYTHONPATH": str(ROOT / "python") + os.pathsep + os.environ.get("PYTHONPATH", "")}
    ran = subprocess.run([sys.executable, "-m", "n3", "inspect", str(board)],
                         capture_output=True, text=True, env=env, check=False)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "front graph 2" in ran.stdout


def test_inspect_refuses_a_damaged_bundle(tmp_path, capsys):
    damaged = tmp_path / "node.n3b"
    damaged.write_bytes(b"N3B\0" + bytes(12))
    assert main(["inspect", str(damaged)]) == 1
    assert "damaged" in capsys.readouterr().out


def test_check_runs_the_vectors_on_the_runtime(capsys):
    sets = ("node_v1", "slice_v1", "leaky_bank_v1")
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
                    .replace("rebase_s = 0", "rebase_s = 0\nstep = 1") + NODE)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 0
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["board.n3b"]
    out = capsys.readouterr().out
    assert "board.n3b" in out and "a block of" in out
    assert main(["inspect", str(tmp_path / "out" / "board.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("device 1, 2 parts") and "node light-slow" not in out and "node 2 reads light" in out


def test_build_refuses_a_device_whose_state_exceeds_its_bytes(tmp_path, capsys):
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "light.txt").write_text("\n".join(str(r) for r in range(0, 4096, 4)))
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
                    .replace("rebase_s = 0", "rebase_s = 0\nstep = 1").replace("kept_bytes = 0", "kept_bytes = 0\nbytes = 1000")
                    + NODE)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out and "devices.board.bytes" in out and not (tmp_path / "out").exists()


def test_build_refuses_a_device_whose_local_snapshot_exceeds_the_bytes_it_keeps(tmp_path, capsys):
    (tmp_path / "lights.py").write_text(textwrap.dedent(LEVEL))
    (tmp_path / "light.txt").write_text("\n".join(str(r) for r in range(0, 4096, 4)))
    toml = tmp_path / "n3.toml"
    toml.write_text(BOUNDARY.replace("stuck_after_s = 300", 'stuck_after_s = 300\nrecording = "light.txt"')
                    .replace("rebase_s = 0", "rebase_s = 0\nstep = 1").replace("kept_bytes = 0", "kept_bytes = 100") + NODE)
    sys.modules.pop("lights", None)
    assert main(["build", str(toml), "--out", str(tmp_path / "out")]) == 1
    out = capsys.readouterr().out
    assert "nothing written" in out and "devices.board.kept_bytes is 100" in out and not (tmp_path / "out").exists()


def test_build_names_what_is_not_stated_and_writes_nothing(tmp_path, capsys):
    assert main(["build", str(DEMO), "--out", str(tmp_path / "out")]) == 1
    assert "recording" in capsys.readouterr().out and not (tmp_path / "out").exists()
