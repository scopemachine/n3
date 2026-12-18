"""The installed package's promises: the n3 command's metadata, the C library's place, and a clear refusal when it is absent."""
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import n3._native
import n3.cli
from n3._native import _find_lib_dir
from n3.cli import main

ROOT = Path(__file__).resolve().parents[2]
_PEP440_STAGES = {"alpha": "a", "beta": "b", "rc": "rc"}


def test_the_package_is_n3_engine_with_the_n3_command():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    project = pyproject["project"]
    assert project["name"] == "n3-engine"
    assert project["scripts"] == {"n3": "n3.cli:main"}
    assert {"numpy", "cffi"} <= {required.split(";")[0].split(">")[0].split("=")[0].strip()
                                 for required in project["dependencies"]}


def test_importing_the_runtime_without_its_library_says_how_to_provide_one(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "python"), "N3_LIB_DIR": str(tmp_path)}
    ran = subprocess.run([sys.executable, "-c", "import n3._native"], capture_output=True, text=True,
                         env=env, check=False)
    assert ran.returncode != 0
    assert "N3_LIB_DIR" in ran.stderr and "make -C runtime lib" in ran.stderr


def test_license_is_spdx_with_its_files_and_scipy_is_the_fit_extra():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert pyproject["project"]["license"] == "Apache-2.0"
    assert pyproject["project"]["license-files"] == ["LICENSE", "NOTICE"]
    requires = pyproject["build-system"]["requires"]
    assert any(re.fullmatch(r"setuptools>=(7[7-9]|[89]\d)", required) for required in requires)
    names = {required.split(";")[0].split(">")[0].split("=")[0].strip()
             for required in pyproject["project"]["dependencies"]}
    assert "scipy" not in names
    assert "scipy" in pyproject["project"]["optional-dependencies"]["fit"][0]


def assert_places_agree(root):
    """One release in each tool's notation: the tag's is Cargo's, Python's is PEP 440's, CMake takes numbers only."""
    manifests = {path: tomllib.loads(path.read_text()) for path in sorted((root / "rust").glob("**/Cargo.toml"))}
    released = manifests[root / "rust" / "Cargo.toml"]["workspace"]["package"]["version"]
    numbers, _, pre_release = released.partition("-")
    stage, _, count = pre_release.partition(".")
    pyproject = tomllib.loads((root / "pyproject.toml").read_text())
    cmake = (root / "runtime" / "n3" / "CMakeLists.txt").read_text()
    required = {dependency["version"] for manifest in manifests.values()
                for dependency in manifest.get("dependencies", {}).values()
                if isinstance(dependency, dict) and "path" in dependency}
    assert pyproject["project"]["version"] == numbers + (_PEP440_STAGES[stage] + count if pre_release else "")
    assert re.search(r"project\(n3 VERSION (\S+)", cmake).group(1) == numbers
    assert manifests[root / "rust" / "apps" / "microbit" / "Cargo.toml"]["package"]["version"] == released
    assert required == {released}


def test_every_place_stating_the_version_agrees():
    assert_places_agree(ROOT)


def test_the_library_folder_is_named_env_first_then_the_checkout_then_the_package(tmp_path):
    checkout, installed = tmp_path / "repo", tmp_path / "site-packages" / "n3"
    (checkout / "runtime").mkdir(parents=True)
    (checkout / "runtime" / "Makefile").touch()
    (checkout / "python" / "n3").mkdir(parents=True)
    (installed / "_lib").mkdir(parents=True)
    assert _find_lib_dir(str(tmp_path / "elsewhere"), checkout / "python" / "n3", checkout) \
        == (tmp_path / "elsewhere", False)
    assert _find_lib_dir(None, checkout / "python" / "n3", checkout) \
        == (checkout / "out" / "c-build" / "lib", True)
    (checkout / "python" / "n3" / "_lib").mkdir()
    assert _find_lib_dir(None, checkout / "python" / "n3", checkout)[1] is True
    assert _find_lib_dir(None, installed, tmp_path / "site-packages") == (installed / "_lib", False)
    assert _find_lib_dir("", installed, tmp_path / "site-packages") == (installed / "_lib", False)


def test_check_without_sets_and_without_a_vectors_folder_fails_instead_of_passing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(n3.cli, "VECTORS", tmp_path / "no-vectors")
    assert main(["check"]) == 1
    assert "no vector sets" in capsys.readouterr().out
