"""A project started and tried on a computer (`n3 new`, `n3 try`; spec/deployment.md, "Trials")."""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from n3.cli import main
from n3.trial import ANY, Score, try_project

ROOT = Path(__file__).resolve().parents[2]
PADS = ROOT / "python" / "tests" / "outside" / "project"
ACTS = ROOT / "tools" / "demo" / "act.toml"


@pytest.fixture
def lamp(tmp_path):
    """The project `n3 new` writes."""
    assert main(["new", str(tmp_path / "lamp")]) == 0
    return tmp_path / "lamp"


def _change(file, *pairs):
    text = file.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    file.write_text(text)


def _play(folder, body):
    """The project's trial, its `play` of this body."""
    (folder / "trial.py").write_text("import numpy as np\n\nfrom n3.v1 import Trial\n\n\nclass Played(Trial):\n"
                                     f"    def play(self, tick_s, rng):\n        {body}\n")
    sys.modules.pop("trial", None)


# --- n3 new ------------------------------------------------------------------------------------------------------

def test_a_new_project_learns_as_it_is(lamp, capsys):
    """What its first reader sees: untaught it knows nothing, a person's presses teach it, and a restart takes nothing away."""
    assert main(["try", str(lamp / "n3.toml"), "--json"]) == 0
    tried = json.loads(capsys.readouterr().out.split("n3.toml\n", 1)[-1])
    said = tried["outputs"]["lamp"]
    assert tried["project"] == "lamp" and len(said["presses"]) == 3
    for before, after, again, constant in zip(said["before"]["right"], said["after"]["right"], said["restarted"]["right"],
                                              said["one_answer"]):
        assert before <= constant and after > constant + 0.2 and abs(again - after) < 0.01
    assert all(0 < presses < 30 for presses in said["presses"])
    assert tried["stuck"]["light"]["said_after_s"] == pytest.approx(60, abs=0.5)
    assert 0 < tried["snapshot_bytes"] <= tried["kept_bytes"]


def test_a_new_project_builds(lamp):
    assert main(["build", str(lamp / "n3.toml")]) == 0


def test_new_writes_over_nothing(tmp_path, capsys):
    (tmp_path / "notes.txt").write_text("mine")
    assert main(["new", str(tmp_path)]) == 1
    assert "nothing written" in capsys.readouterr().out
    assert [file.name for file in tmp_path.iterdir()] == ["notes.txt"]


# --- what a score says -------------------------------------------------------------------------------------------

def test_a_device_that_always_gives_one_answer_is_seen_to():
    """Right 70 % of the time by never changing: no better than the best single answer, and never right of the other class."""
    wanted = np.array([1] * 70 + [0] * 30 + [ANY] * 50)
    score = Score.of(np.ones(150, int), wanted, 3)
    assert score.share == score.one_answer == 0.7
    assert score.by_class == (0.0, 1.0, None)


# --- the worlds it plays ------------------------------------------------------------------------------------------

def test_a_restart_forgets_on_a_device_that_keeps_nothing(lamp):
    _change(lamp / "n3.toml", ("kept_bytes = 4096", "kept_bytes = 0"), ("rebase_s = 0 ", "step = 0.5\nrebase_s = 0 "))
    tried = try_project(lamp / "n3.toml", runs=1)
    run, = tried.runs
    assert run.after[0].share > run.after[0].one_answer and run.restarted == run.before
    assert any("nothing is kept" in line for line in tried.lines())


def test_a_sensor_that_may_rest_anywhere_is_told_not_to_be_said_stuck(lamp):
    _change(lamp / "n3.toml", ("rest = [0, 5]", "rest = [0, 4095]"), ("stuck_after_s = 60 ", "stuck_after_s = 20 "))
    tried = try_project(lamp / "n3.toml", runs=1)
    assert tried.stuck == {"light": (20, None)} and any("NOT said" in line for line in tried.lines())


def test_frames_are_played_and_nothing_is_pressed_where_nothing_is_asked(tmp_path):
    """Four pads and a lamp wanted while the first is held; where it does not matter, no press and no score."""
    shutil.copytree(PADS, tmp_path / "pads", ignore=shutil.ignore_patterns("out", "__pycache__"))
    _play(tmp_path / "pads", """held = np.arange(3000) // 50 % 2
        pads = np.zeros((3000, 1, 4, 1), int)
        pads[:, 0, 0, 0] = 255 * held
        wanted = [None if t % 50 < 10 else ("off", "on")[h] for t, h in enumerate(held)]
        return {"pads": pads}, {"lamp": wanted}""")
    run, = try_project(tmp_path / "pads" / "n3.toml", runs=1).runs
    assert sum(run.after[0].asked) == 2400
    assert run.presses[0] > 0 and run.after[0].share > 0.9


@pytest.mark.parametrize("played, refused", [
    ('{"light": [9] * 9}, {"lamp": ["dim"] * 9}', "wants ['dim'] of lamp"),
    ('{"light": [9] * 9}, {"lamp": ["on"] * 8}', "[8, 9] ticks"),
    ('{"light": [4096] * 9}, {"lamp": ["on"] * 9}', "whole numbers of 0 to 4095"),
    ('{"light": [0.5] * 9}, {"lamp": ["on"] * 9}', "whole numbers of 0 to 4095"),
    ('{"lamp": [9] * 9}, {"lamp": ["on"] * 9}', "senses ['lamp']"),
    ('{"light": [9] * 9}, {}', "wants []"),
    ('{"light": [9] * 9}, {"lamp": [None] * 9}', "no class of lamp"),
    ('{"light": []}, {"lamp": []}', "at least one"),
    ("None", "two tables"),
])
def test_a_world_that_cannot_be_played_is_refused_in_words(played, refused, lamp, capsys):
    _play(lamp, f"return {played}")
    assert main(["try", str(lamp / "n3.toml")]) == 1
    assert refused in capsys.readouterr().err


def test_an_output_that_acts_is_refused_for_want_of_a_world_that_answers(capsys):
    assert main(["try", str(ACTS)]) == 1
    assert "steer acts" in capsys.readouterr().err
