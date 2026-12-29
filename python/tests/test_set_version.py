"""tools/set_version.py: one release number, written in each tool's notation in every place that states it."""
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from tests.test_packaging import assert_places_agree

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "set_version.py"
LOCKS = ("rust/Cargo.lock", "rust/apps/microbit/Cargo.lock")
OWN_CRATES = {"n3e", "n3e-check", "n3e-microbit"}


def files_of(root):
    manifests = [str(path.relative_to(root)) for path in sorted((root / "rust").glob("**/Cargo.toml"))]
    return ["python/n3e/__init__.py", "runtime/n3/CMakeLists.txt", *LOCKS, *manifests]


def snapshot(root):
    return {name: (root / name).read_text() for name in files_of(root)}


def run(root, version):
    return subprocess.run([sys.executable, str(SCRIPT), version, "--root", str(root)],
                          capture_output=True, text=True, check=False)


def locked(root, name):
    return {(package["name"], package["version"]) for package in tomllib.loads((root / name).read_text())["package"]}


@pytest.fixture
def copy(tmp_path):
    for name in files_of(ROOT):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    return tmp_path


@pytest.mark.parametrize("version, python, numbers", [
    ("1.0.0-beta.3", "1.0.0b3", "1.0.0"),
    ("1.0.0-rc.1", "1.0.0rc1", "1.0.0"),
    ("1.2.0-alpha.4", "1.2.0a4", "1.2.0"),
    ("1.1.0", "1.1.0", "1.1.0"),
])
def test_a_release_number_is_written_in_each_notation_in_every_place(copy, version, python, numbers):
    before = {name: locked(ROOT, name) for name in LOCKS}
    ran = run(copy, version)
    assert ran.returncode == 0, ran.stderr
    assert_places_agree(copy)
    assert tomllib.loads((copy / "rust" / "Cargo.toml").read_text())["workspace"]["package"]["version"] == version
    assert f'__version__ = "{python}"\n' in (copy / "python" / "n3e" / "__init__.py").read_text()
    for name in LOCKS:
        now = locked(copy, name)
        assert {have for crate, have in now if crate in OWN_CRATES} == {version}
        assert {pair for pair in now if pair[0] not in OWN_CRATES} == {pair for pair in before[name]
                                                                       if pair[0] not in OWN_CRATES}


def test_setting_the_number_the_files_state_changes_nothing(copy):
    current = tomllib.loads((copy / "rust" / "Cargo.toml").read_text())["workspace"]["package"]["version"]
    before = snapshot(copy)
    assert run(copy, current).returncode == 0
    assert snapshot(copy) == before


@pytest.mark.parametrize("version", ["1.0.0b2", "v1.0.0-beta.2", "1.0", "1.0.0-gamma.1", "1.0.0-beta", "1.0.0-beta.0",
                                     "01.0.0"])
def test_a_notation_that_is_not_cargos_is_refused_before_anything_changes(copy, version):
    before = snapshot(copy)
    ran = run(copy, version)
    assert ran.returncode != 0
    assert "notation" in ran.stderr
    assert snapshot(copy) == before


def test_a_place_that_no_longer_states_the_version_stops_the_run_with_every_file_untouched(copy):
    cmake = copy / "runtime" / "n3" / "CMakeLists.txt"
    cmake.write_text(cmake.read_text().replace("project(n3 VERSION", "project(n3"))
    before = snapshot(copy)
    ran = run(copy, "1.0.0-beta.9")
    assert ran.returncode != 0
    assert "CMakeLists.txt" in ran.stderr
    assert snapshot(copy) == before
