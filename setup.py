"""Installing n3-engine builds the C library: `make -C runtime lib` compiles libn3.so with its two declaration
files (n3_api.h, n3_defines.h), and the wheel carries them inside the package (`n3/_lib`, with the headers a
project's own C needs: n3_core.h, n3.h, n3_plugins.h, n3_port.h; and the reward critic's, n3_reward.h), and n³'s C sources,
which `n3 build` writes into a firmware's folder. The installing machine needs gcc and make.
Building the sdist compiles nothing; the sdist carries runtime/ (MANIFEST.in) so the install can build."""
import os
import shutil
import subprocess
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent
BUILT = ROOT / "out" / "c-build" / "lib"
HEADERS = [ROOT / "runtime" / "n3" / "include" / "n3.h",
           ROOT / "runtime" / "n3" / "include" / "n3_core.h",
           ROOT / "runtime" / "n3_plugins" / "n3_plugins.h",
           ROOT / "runtime" / "n3_reward" / "n3_reward.h",
           ROOT / "runtime" / "ports" / "n3_port" / "n3_port.h"]


def _build_lib(destination):
    compiler = os.environ.get("CC", "gcc").split()[0]
    if not (ROOT / "runtime" / "Makefile").is_file() or not shutil.which("make") or not shutil.which(compiler):
        raise RuntimeError(
            f"n3-engine builds its C library (libn3.so) from runtime/ at install time and needs {compiler} and "
            "make on this machine; install a C toolchain (for example gcc and make) and install again")
    try:
        subprocess.run(["make", "-s", "-C", str(ROOT / "runtime"), "lib"], check=True)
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


setup(cmdclass={"build_py": _BuildPy})
