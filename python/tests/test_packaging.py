"""The installed package's promises: the n3 command's metadata, the C library's place, and a clear refusal when it is absent."""
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import n3e
import n3e._native
import n3e.cli
from n3e._native import _find_lib_dir
from n3e.cli import main

ROOT = Path(__file__).resolve().parents[2]
_PEP440_STAGES = {"alpha": "a", "beta": "b", "rc": "rc"}


def test_the_package_is_n3e_with_the_n3_command():
    """What is installed is what is imported, so whoever meets `import n3e` finds it by that name; `n3` on PyPI is another's."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    project = pyproject["project"]
    assert project["name"] == "n3e" == n3e.__name__
    assert project["scripts"] == {"n3": "n3e.cli:main"}
    assert {"numpy", "cffi"} <= {required.split(";")[0].split(">")[0].split("=")[0].strip()
                                 for required in project["dependencies"]}


def test_importing_the_runtime_without_its_library_says_how_to_provide_one(tmp_path):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "python"), "N3_LIB_DIR": str(tmp_path)}
    ran = subprocess.run([sys.executable, "-c", "import n3e._native"], capture_output=True, text=True,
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


def test_the_oldest_versions_the_package_takes_are_those_ci_tries():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    tried = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    oldest = project["requires-python"].removeprefix(">=")
    (line,) = [line for line in tried.splitlines() if f'python: "{oldest}"' in line]
    for required in project["dependencies"] + project["optional-dependencies"]["fit"]:
        assert required.replace(">=", "==") in line


def test_a_release_installs_what_its_checks_need_as_ci_does():
    """A tag runs tools/check.sh without the micro:bit build, so of what ci.yml installs only the ARM compiler stays out."""
    def installed(workflow):
        text = (ROOT / ".github" / "workflows" / workflow).read_text().replace("\\\n", " ")
        return {package for line in re.findall(r"apt-get install (.+)", text) for package in line.split() if not package.startswith("-")}
    assert installed("release.yml") == {package for package in installed("ci.yml") if "arm-none-eabi" not in package}


def test_ci_runs_every_part_of_the_checks():
    """CI names the parts one by one: one it forgot would be checked by nobody."""
    (parts,) = re.findall(r"^readonly PARTS=\((.+)\)$", (ROOT / "tools" / "check.sh").read_text(), re.MULTILINE)
    (run,) = re.findall(r"^ +part: \[(.+)\]$", (ROOT / ".github" / "workflows" / "ci.yml").read_text(), re.MULTILINE)
    assert run.split(", ") == parts.split()


def assert_places_agree(root):
    """One release in each tool's notation: the tag's is Cargo's, Python's is PEP 440's, CMake takes numbers only."""
    manifests = {path: tomllib.loads(path.read_text()) for path in sorted((root / "rust").glob("**/Cargo.toml"))}
    released = manifests[root / "rust" / "Cargo.toml"]["workspace"]["package"]["version"]
    numbers, _, pre_release = released.partition("-")
    stage, _, count = pre_release.partition(".")
    (package,) = re.findall(r'^__version__ = "(.+)"$', (root / "python" / "n3e" / "__init__.py").read_text(), re.MULTILINE)
    cmake = (root / "runtime" / "n3" / "CMakeLists.txt").read_text()
    required = {dependency["version"] for manifest in manifests.values()
                for dependency in manifest.get("dependencies", {}).values()
                if isinstance(dependency, dict) and "path" in dependency}
    assert package == numbers + (_PEP440_STAGES[stage] + count if pre_release else "")
    assert re.search(r"project\(n3 VERSION (\S+)", cmake).group(1) == numbers
    assert manifests[root / "rust" / "apps" / "microbit" / "Cargo.toml"]["package"]["version"] == released
    assert required == {released}


def test_every_place_stating_the_version_agrees():
    assert_places_agree(ROOT)


def _notes(version):
    return subprocess.run([sys.executable, ROOT / "tools" / "release_notes.py", version], capture_output=True, text=True)


def test_the_version_has_its_notes_in_the_changelog():
    """A release's draft is written from them (release.yml), and stops without them."""
    notes = _notes(n3e.__version__)
    assert notes.returncode == 0, notes.stderr
    assert re.search(r"^## (New|Fixed)$", notes.stdout, re.MULTILINE)          # its headings are the page's own
    assert not re.search(r"^## \d", notes.stdout, re.MULTILINE)                # and no other release's notes are in it


def test_a_release_candidate_has_the_notes_of_its_release_and_an_unknown_release_none():
    assert _notes("0.4.0-rc.1").stdout == _notes("0.4.0").stdout != ""
    unknown = _notes("0.4")
    assert unknown.returncode != 0 and unknown.stdout == "" and "0.4" in unknown.stderr


def test_what_is_installed_and_what_is_imported_state_one_version():
    """`n3e.__version__` is where it is written; the package's metadata is taken from it."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert pyproject["project"]["dynamic"] == ["version"] and "version" not in pyproject["project"]
    assert pyproject["tool"]["setuptools"]["dynamic"] == {"version": {"attr": "n3e.__version__"}}


def test_the_library_folder_is_named_env_first_then_the_checkout_then_the_package(tmp_path):
    checkout, installed = tmp_path / "repo", tmp_path / "site-packages" / "n3e"
    (checkout / "runtime").mkdir(parents=True)
    (checkout / "runtime" / "Makefile").touch()
    (checkout / "python" / "n3e").mkdir(parents=True)
    (installed / "_lib").mkdir(parents=True)
    assert _find_lib_dir(str(tmp_path / "elsewhere"), checkout / "python" / "n3e", checkout) \
        == (tmp_path / "elsewhere", False)
    assert _find_lib_dir(None, checkout / "python" / "n3e", checkout) \
        == (checkout / "out" / "c-build" / "lib", True)
    (checkout / "python" / "n3e" / "_lib").mkdir()
    assert _find_lib_dir(None, checkout / "python" / "n3e", checkout)[1] is True
    assert _find_lib_dir(None, installed, tmp_path / "site-packages") == (installed / "_lib", False)
    assert _find_lib_dir("", installed, tmp_path / "site-packages") == (installed / "_lib", False)


def test_check_without_sets_and_without_a_vectors_folder_fails_instead_of_passing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(n3e.cli, "VECTORS", tmp_path / "no-vectors")
    assert main(["check"]) == 1
    assert "no vector sets" in capsys.readouterr().out
