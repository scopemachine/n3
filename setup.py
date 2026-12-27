"""Installing n3-engine builds the C library: `make -C runtime lib` compiles libn3.so with its two declaration
files (n3_api.h, n3_defines.h), and the wheel carries them inside the package (`n3/_lib`, with the headers a
project's own C needs: n3_core.h, n3.h, n3_port.h), and n³'s C sources, which `n3 build` writes into a firmware's folder.
A release has wheels for Linux (tools/build_wheel.sh); anywhere else the sdist is built, and that machine needs gcc and make.
Building the sdist compiles nothing; the sdist carries runtime/ (MANIFEST.in) so the install can build."""
import os
import shutil
import subprocess
from pathlib import Path

from setuptools import Distribution, setup
from setuptools.command.bdist_wheel import bdist_wheel
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent
BUILT = ROOT / "out" / "c-build" / "lib"
HEADERS = [ROOT / "runtime" / "n3" / "include" / "n3.h",
           ROOT / "runtime" / "n3" / "include" / "n3_core.h",
           ROOT / "runtime" / "ports" / "n3_port" / "n3_port.h"]


def _build_lib(destination):
    compiler = os.environ.get("CC", "gcc").split()[0]
    if not (ROOT / "runtime" / "Makefile").is_file() or not shutil.which("make") or not shutil.which(compiler):
        raise RuntimeError(
            f"n3-engine builds its C library (libn3.so) from runtime/ at install time and needs {compiler} and "
            "make on this machine; install a C toolchain (for example gcc and make) and install again")
    try:
        # Without n³'s own warnings, which are errors: a compiler n³ is not checked with may have others.
        subprocess.run(["make", "-s", "-C", str(ROOT / "runtime"), "lib", "WARNINGS=-std=c99"], check=True)
    except (OSError, subprocess.CalledProcessError) as refused:
        raise RuntimeError(
            f"n3-engine builds its C library (libn3.so) from runtime/ at install time with `make -C runtime lib` "
            f"({compiler} and make are needed) and the build failed; install again where they work: {refused}") from refused
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("libn3.so", "n3_api.h", "n3_defines.h"):
        shutil.copy2(BUILT / name, destination / name)
    include = destination / "include"
    include.mkdir(exist_ok=True)
    for header in HEADERS:
        shutil.copy2(header, include / header.name)
    sources = destination / "runtime"                       # what `n3 build` writes into a firmware's folder (n3.firmware)
    shutil.rmtree(sources, ignore_errors=True)
    shutil.copytree(ROOT / "runtime", sources, ignore=shutil.ignore_patterns("tests", "apps", "Makefile", "*.o"))
    for name in ("LICENSE", "NOTICE"):
        shutil.copy2(ROOT / name, sources / name)


class _BuildPy(build_py):
    """The Python files, with the built C library inside the package (the wheel packs build_lib as it stands)."""

    def run(self):
        super().run()
        _build_lib(Path(self.build_lib) / "n3" / "_lib")


class _Distribution(Distribution):
    def has_ext_modules(self):
        """The package carries compiled C, so its wheel is one platform's."""
        return True


class _Wheel(bdist_wheel):
    def get_tag(self):
        """For every Python 3: the library is n³'s own C, loaded by cffi, and calls nothing of Python's."""
        return "py3", "none", super().get_tag()[2]


setup(distclass=_Distribution, cmdclass={"build_py": _BuildPy, "bdist_wheel": _Wheel})
