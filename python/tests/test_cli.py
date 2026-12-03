"""The n3 command: what n³ derives from a project's file, what a bundle holds, the golden vectors on either runtime,
and a project's bundles built and checked."""
import shutil
import sys
import textwrap
from pathlib import Path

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


def test_derive_names_what_is_not_stated_and_fails(tmp_path, capsys):
    unstated = tmp_path / "deployment.toml"
    unstated.write_text(DEMO.read_text().replace("commissioning_s = 172800", ""))
    assert main(["derive", str(unstated)]) == 1
    assert "health.commissioning_s is not stated" in capsys.readouterr().out


def test_inspect_says_what_a_bundle_holds(capsys):
    assert main(["inspect", str(VECTORS / "node_v1" / "node.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("node, sender 4") and "front graph 1" in out
    assert main(["inspect", str(VECTORS / "natural_v1" / "resolver.n3b")]) == 0
    assert "learns natural" in capsys.readouterr().out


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
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["board.n3b"]
    assert "board.n3b" in capsys.readouterr().out
    assert main(["inspect", str(tmp_path / "out" / "board.n3b")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("device 1, 2 parts") and "node light-slow" not in out and "node 2 reads light" in out


def test_build_names_what_is_not_stated_and_writes_nothing(tmp_path, capsys):
    assert main(["build", str(DEMO), "--out", str(tmp_path / "out")]) == 1
    assert "recording" in capsys.readouterr().out and not (tmp_path / "out").exists()


def test_record_turns_recorder_lines_into_youth_rows():
    from n3.cli import record_rows
    lines = [b"record,1000,42\n", b"noise\n", "2026-12-03T00:00:00+00:00\trecord,1100,43\n"]
    assert record_rows(lines, 1, "record") == [{"reading": 42, "label": 1}, {"reading": 43, "label": 1}]


def test_record_accepts_the_projects_prefix():
    from n3.cli import record_rows
    lines = [b"demo:record,1000,42\n"]
    assert record_rows(lines, 0, "demo:record") == [{"reading": 42, "label": 0}]


def test_record_refuses_a_malformed_record_line():
    from n3.cli import record_rows
    import pytest
    with pytest.raises(ValueError):
        record_rows([b"record,1000\n"], 0, "record")


def test_record_refuses_an_unknown_class_label(tmp_path, capsys):
    output = tmp_path / "youth.jsonl"
    assert main(["record", "--port", "PORT", "--deployment", str(DEMO), "--label", "unknown", "--output", str(output)]) == 2
    assert "unknown" not in output.read_text() if output.exists() else True
