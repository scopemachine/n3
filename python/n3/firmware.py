"""What a device's firmware compiles (spec/deployment.md, "What a build writes"): one folder with n³'s C, the cores of its
intakes, the list of both and the bundle, laid out as n³'s runtime/, so what builds that builds this.

  write(folders)          [(folder, DeviceBuild)]: each device's folder, only the files that changed written; ValueError, with
                          nothing written, when one of them cannot be whole
  LIST                    the file that names what n³ wrote there; every other file is the project's and stays
"""
from contextlib import suppress
from pathlib import Path

from n3 import _native
from n3.core import Core
from n3.graph import GRAPH

LIST = "written-by-n3.txt"
_HEAD = "# Written by n3 build, which replaces these files and leaves every other one alone."
_TAKEN = ("n3_flags.cmake", "n3/**/*", "n3_plugins/*", "n3_reward/*", "ports/**/*")        # of n³'s runtime/
_LICENCE = ("LICENSE", "NOTICE")


def write(folders):
    shared = _n3s_c()
    planned = [(folder, {**shared, **_own_c(device), **_block(device), f"{device.name}.n3b": device.device_bundle()})
               for folder, device in folders]
    for folder, files in planned:
        _refuse_what_is_not_n3s(folder, files)
    for folder, files in planned:
        _replace(folder, files)


def _n3s_c():
    runtime = _native.runtime_sources()
    files = {path.relative_to(runtime).as_posix(): path.read_bytes()
             for pattern in _TAKEN for path in runtime.glob(pattern) if path.is_file()}
    if "n3/include/n3.h" not in files:
        raise ValueError(f"n³'s C is not in {runtime}; install n3-engine again, or run from a checkout")
    beside = next(folder for folder in (runtime, runtime.parent) if (folder / _LICENCE[0]).is_file())
    return {**files, **{name: (beside / name).read_bytes() for name in _LICENCE}}


def _own_c(device):
    """The files of the cores its nodes run, a folder each, and the list the firmware opens its bundle with."""
    cores = {}
    for node in device.nodes:
        plugin = node.parts.front.plugin
        if isinstance(plugin, Core):
            if cores.setdefault(plugin.name, plugin) is not plugin:
                raise ValueError(f"device {device.name} runs two cores named {plugin.name}, of different C; one of them needs "
                                 f"another name")
        elif plugin is not GRAPH:
            raise ValueError(f"node {node.name} runs {plugin.name} {plugin.version}, offered by hand, so its C cannot go with "
                             f"the firmware: an intake names its C, core = \"<name>.c\", or --out writes the bundle alone")
    files = {f"n3_plugins/{core.stem}/{file}": data for core in cores.values() for file, data in core.files.items()}
    if cores:
        files["n3_plugins/n3_plugins.c"] = _listed([core for _, core in sorted(cores.items())]).encode()
    return files


def _listed(cores):
    plugins = ", ".join(("&n3_graph_plugin", *(f"&{core.plugin}" for core in cores)))
    return f"""/* Written by n3 build: n³'s operations (graph), and the cores this device's intakes run. */
#include "n3_plugins.h"

{chr(10).join(f"extern const n3_front_plugin_t {core.plugin};" for core in cores)}

static const n3_front_plugin_t *const listed[] = {{{plugins}}};

const n3_plugins_t n3_standard_plugins = {{N3_PLUGINS_SIZES, listed, (uint8_t)(sizeof listed / sizeof listed[0])}};
"""


def _block(device):
    """devices.bytes, for N3_DEVICE_BYTES: n³'s build integrations read it as they read a project's file."""
    if device.bytes is None:
        return {}
    return {"device.toml": f'# Written by n3 build.\n[[devices]]\nname = "{device.name}"\nbytes = {device.bytes}\n'.encode()}


# --- the folder ----------------------------------------------------------------------------------------------------

def _refuse_what_is_not_n3s(folder, files):
    for path in sorted(files.keys() - _written_before(folder)):
        if (folder / path).exists():
            raise ValueError(f"{folder / path} is there and n3 build did not write it: move it, or name another folder")


def _replace(folder, files):
    """`files` (path -> bytes) in `folder` in place of those n³ wrote before, each written only when it changed."""
    before = _written_before(folder)
    _name(folder, before | files.keys())                                 # first, so that a build cut short can go on
    for path, data in files.items():
        _write(folder / path, data)
    for path in before - files.keys():
        (folder / path).unlink(missing_ok=True)
        with suppress(OSError):                                          # a core's folder goes with its last file
            (folder / path).parent.rmdir()
    _name(folder, files.keys())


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
