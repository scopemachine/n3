"""What a device's firmware compiles (spec/deployment.md, "What a build writes"): one folder with n³'s C, the project's own
among it, and the bundle, laid out as n³'s runtime/, so what builds that builds this.

  write(folders, web)     [(folder, DeviceBuild)]: each device's folder, only the files that changed written; ValueError, with
                          nothing written, when one of them cannot be whole. `web`: what a page needs too
  named_bundle(device)    {file name: its bytes}: its bundle, and the names of what is inside it (n3e.seen)
  project_files(device)   {path: its bytes}: what its project adds to n³'s C in its folder, which a pack holds (n3e.pack)
  write_project_files(folder, files)   the folder written from those alone, with this n³'s C
  c_digest()              of n³'s own files in a folder, as this n³ writes them
  compile_page(folder)    its page/<device>.wasm, where this machine can compile it
  LIST                    the file that names what n³ wrote there; every other file is the project's and stays
"""
import json
import shutil
import subprocess
from contextlib import suppress
from pathlib import Path

from n3e import _native, parity, seen
from n3e.core import Core, Critic, digest
from n3e.graph import GRAPH

LIST = "written-by-n3.txt"
_HEAD = "# Written by n3 build, which replaces these files and leaves every other one alone."
_TAKEN = ("n3_flags.cmake", "n3/**/*", "ports/**/*")        # of n³'s runtime/
_LICENCE = ("LICENSE", "NOTICE")
_COMPILE = "web/compile.sh"


def write(folders, web=False):
    shared = _n3s_c()
    _write_whole([(folder, {**shared, **project_files(device), **(_page(device) if web else {})},
                   {f"page/{device.name}.wasm"} if web else set()) for folder, device in folders])


def project_files(device):
    return {**_own_c(device), **_block(device), **named_bundle(device)}


def write_project_files(folder, files):
    _write_whole([(folder, {**_n3s_c(), **files}, set())])


def c_digest():
    return digest(dict(sorted(_n3s_c().items()))).hex()


def _write_whole(planned):
    """[(folder, {path: bytes}, paths compiled there)], all written or, where a file is in the way, none."""
    for folder, files, compiled in planned:
        _refuse_what_is_not_n3s(folder, files.keys() | compiled)
    for folder, files, compiled in planned:
        _replace(folder, files, compiled)


def _n3s_c():
    runtime = _native.runtime_sources()
    files = {path.relative_to(runtime).as_posix(): path.read_bytes()
             for pattern in _TAKEN for path in runtime.glob(pattern) if path.is_file()}
    if "n3/include/n3.h" not in files:
        raise ValueError(f"n³'s C is not in {runtime}; install n3e again, or run from a checkout")
    beside = next(folder for folder in (runtime, runtime.parent) if (folder / _LICENCE[0]).is_file())
    return {**files, **{name: (beside / name).read_bytes() for name in _LICENCE}}


def _own_c(device):
    """The files of the cores its views run and of the critics that judge its rewards, a folder each, and the list the
    firmware opens its bundle with (n3_cores)."""
    owned = {}
    for core in (*(view.parts.front.runs for view in device.views if view.parts.front.runs is not GRAPH), *device.critics):
        if owned.setdefault(core.name, core) is not core:
            raise ValueError(f"device {device.name} runs different C under one name, {core.name}; one of them needs another")
    files = {f"n3/cores/{core.stem}/{file}": data for core in owned.values() for file, data in core.files.items()}
    if owned:
        files["n3/cores/cores.c"] = _listed([core for _, core in sorted(owned.items())]).encode()
    return files


def _listed(owned):
    lines, fields = [], []
    for name, kind in (("cores", Core), ("critics", Critic)):
        symbols = [core.symbol for core in owned if isinstance(core, kind)]
        if symbols:
            lines += [f"extern const {kind.record} {', '.join(symbols)};",
                      f"static const {kind.record} *const {name}[] = {{{', '.join(f'&{symbol}' for symbol in symbols)}}};"]
        fields.append(f"{name}, {len(symbols)}" if symbols else "NULL, 0")
    return "\n".join(["/* Written by n3 build: the C of the project's own that this device runs. */", '#include "n3.h"', "", *lines, "",
                      f"const n3_cores_t n3_cores = {{{', '.join(fields)}}};", ""])


def named_bundle(device):
    return {f"{device.name}.n3b": device.device_bundle(), f"{device.name}.json": _json(seen.names(device), indent=1)}


def _json(value, **how):
    return (json.dumps(value, ensure_ascii=False, **how) + "\n").encode()


def _page(device):
    """page/, whole but for the .wasm, and web/, what compiles that and checks it."""
    runtime = _native.runtime_sources()
    files = {path.relative_to(runtime).as_posix(): path.read_bytes() for path in (runtime / "web").rglob("*") if path.is_file()}
    files["page/n3.js"] = files.pop("web/n3.js")
    files["web/check.json"] = _json(parity.life(device, seen.names(device)), separators=(",", ":"))
    return {**files, **{f"page/{name}": data for name, data in named_bundle(device).items()}}


def _block(device):
    """devices.bytes, for N3_DEVICE_BYTES: n³'s build integrations read it as they read a project's file."""
    if device.bytes is None:
        return {}
    return {"device.toml": f'# Written by n3 build.\n[[devices]]\nname = "{device.name}"\nbytes = {device.bytes}\n'.encode()}


def compile_page(folder):
    """The .wasm of the page/ that `write` wrote, and True; or, where there is no clang for it, False."""
    if not all(map(shutil.which, ("sh", "clang", "wasm-ld"))):
        return False
    ran = subprocess.run(["sh", str(folder / _COMPILE)], capture_output=True, text=True, check=False)
    if ran.returncode:
        raise ValueError(f"{folder / _COMPILE} does not compile:\n{ran.stderr.strip()}")
    return True


# --- the folder ----------------------------------------------------------------------------------------------------

def _refuse_what_is_not_n3s(folder, paths):
    for path in sorted(paths - _written_before(folder)):
        if (folder / path).exists():
            raise ValueError(f"{folder / path} is there and n3 build did not write it: move it, or name another folder")


def _replace(folder, files, compiled):
    """`files` (path -> bytes) in `folder` in place of those n³ wrote before, each written only when it changed. `compiled`: what
    is compiled from them there, listed as n³'s too; an older one goes, since it runs other C than the new bundle asks for."""
    before = _written_before(folder)
    _name(folder, before | files.keys() | compiled)                      # first, so that a build cut short can go on
    for path, data in files.items():
        _write(folder / path, data)
    for path in before - files.keys():
        (folder / path).unlink(missing_ok=True)
        with suppress(OSError):                                          # a folder goes with the last file in it
            for emptied in (folder / path).relative_to(folder).parents:
                (folder / emptied).rmdir()
    _name(folder, files.keys() | compiled)


def _written_before(folder):
    listed = folder / LIST
    if not listed.is_file():
        return set()
    lines, inside = listed.read_text().splitlines(), folder.resolve()
    return {line for line in lines if line and not line.startswith("#") and (inside / line).resolve().is_relative_to(inside)}


def _name(folder, paths):
    _write(folder / LIST, "\n".join([_HEAD, *sorted(paths), ""]).encode())


def _write(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
