"""Every format version since 1.0 stays readable (decision 85): each frozen corpus (tools/freeze_formats.py) runs on
today's runtime, its snapshots come back as it wrote them and its project files are read; and the freezing and the
release's check, on today's files."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from n3e.conformance import check_vectors
from n3e.deployment import load
from n3e.runtime import DeviceLoop, N3Error

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "freeze_formats.py"


def _tool():
    spec = importlib.util.spec_from_file_location("freeze_formats", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


freeze_formats = _tool()
TODAY = freeze_formats.Tree()
SNAPSHOT_VERSION = max(freeze_formats.versions(TODAY.vectors, TODAY.projects)["snapshot"])
SETS = [manifest.parent for corpus in TODAY.corpora()
        for manifest in sorted((corpus / "vectors").glob("*/manifest.json"))]
PROJECTS = [project for corpus in TODAY.corpora() for project in sorted((corpus / "projects").glob("*.toml"))]


def named(folder):
    return f"{folder.parents[1].name}/{folder.name}"


def runs_as_frozen(folder):
    """The set replayed on today's runtime: the files it does not reproduce that no decision in changed.json names."""
    changed = json.loads((folder.parents[1] / "changed.json").read_text()).get(folder.name, {})
    return [name for name in check_vectors(folder) if name not in changed]


def taken_back(folder):
    """The snapshots of the set that a device opened from its bundle refuses, or, of today's version, writes again
    otherwise than it took them."""
    bundle, wrong = (folder / "device.n3b").read_bytes(), []
    for k, (scope, snapshot) in enumerate(freeze_formats.snapshot_rows(folder)):
        loop = DeviceLoop(bundle)
        try:
            loop.load(snapshot)
        except N3Error as refused:
            wrong.append(f"{scope} {k}: {refused}")
            continue
        if snapshot[4] == SNAPSHOT_VERSION and loop.snapshot(scope) != snapshot:
            wrong.append(f"{scope} {k}: written again otherwise")
    return wrong


def run(root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args, "--root", str(root)], capture_output=True, text=True,
                          check=False)


@pytest.mark.parametrize("folder", SETS, ids=named)
def test_a_frozen_set_runs_on_todays_runtime(folder):
    assert runs_as_frozen(folder) == []


@pytest.mark.parametrize("folder", [folder for folder in SETS if (folder / "device.n3b").exists()], ids=named)
def test_a_frozen_snapshot_is_taken_back_as_it_was_written(folder):
    assert taken_back(folder) == []


@pytest.mark.parametrize("project", PROJECTS, ids=named)
def test_a_frozen_project_file_is_read(project):
    load(project)


@pytest.fixture(scope="module")
def repository(tmp_path_factory):
    """A copy of what a corpus is made from: today's vectors and the projects they are built from."""
    root = tmp_path_factory.mktemp("repository")
    shutil.copytree(TODAY.vectors, root / "spec" / "vectors")
    shutil.copytree(TODAY.projects, root / "tools" / "vector_projects")
    return root


@pytest.fixture(scope="module")
def corpus(repository):
    frozen = run(repository, "1.0")
    assert frozen.returncode == 0, frozen.stderr
    return repository / "spec" / "frozen" / "1.0"


def test_a_corpus_holds_every_set_and_project_file_as_it_is(corpus):
    for manifest in TODAY.vectors.glob("*/manifest.json"):
        for path in manifest.parent.iterdir():
            assert (corpus / "vectors" / manifest.parent.name / path.name).read_bytes() == path.read_bytes()
    for project in TODAY.projects.glob("*.toml"):
        assert (corpus / "projects" / project.name).read_bytes() == project.read_bytes()
    assert json.loads((corpus / "changed.json").read_text()) == {}


def test_todays_files_frozen_meet_what_every_corpus_is_held_to(corpus):
    vectors = corpus / "vectors"
    assert runs_as_frozen(vectors / "device_time_v1") == []
    assert taken_back(vectors / "device_time_v1") == [] and taken_back(vectors / "device_act_v1") == []
    assert len(freeze_formats.snapshot_rows(vectors / "device_time_v1")) == 10
    for project in (corpus / "projects").glob("*.toml"):
        load(project)


def test_a_corpus_is_written_once_and_named_by_a_release(repository, corpus):
    again = run(repository, "1.0")
    assert again.returncode != 0 and "written once" in again.stderr
    assert run(repository, "1.0.0-beta.3").returncode != 0


def test_a_release_without_a_corpus_or_with_a_version_none_holds_is_stopped(tmp_path, corpus):
    bare = tmp_path / "bare"
    shutil.copytree(TODAY.vectors, bare / "spec" / "vectors")
    shutil.copytree(TODAY.projects, bare / "tools" / "vector_projects")
    stopped = run(bare, "--check")
    assert stopped.returncode == 1 and "no frozen corpus" in stopped.stderr
    shutil.copytree(corpus, bare / "spec" / "frozen" / "1.0")
    assert run(bare, "--check").returncode == 0
    newer = bare / "spec" / "vectors" / "view_v1" / "view.n3b"
    newer.write_bytes(newer.read_bytes()[:4] + (2).to_bytes(2, "little") + newer.read_bytes()[6:])
    stopped = run(bare, "--check")
    assert stopped.returncode == 1 and "bundle version 2 is in no frozen corpus" in stopped.stderr
