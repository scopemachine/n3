"""A node's front (spec/front.md): a plug-in turns input bytes into port units, and n³ checks the boundary. The rule
runs in the C runtime alone (n3.runtime): this module opens and runs fronts through it.

  register         make a plug-in's Python part available to the builder
  open_front       a registered plug-in's name, version and blob -> a Front, its declarations checked
  make_front       a registered plug-in's parameters -> its Front (host side)
  run_front        inputs -> the units of every port, in declared order, each checked against its range, from a
                   fresh state
  start_front      a fresh state (front.md, 6); step_front: inputs from a given state -> units and the state after
  port_units       one port's units, by id
  write_vectors    a plug-in's vectors (front.md, 5); n3.conformance.check_vectors runs them on any runtime
  vector_file      a file of a vectors directory, by a name within it

A plug-in is its C (n3.h's n3_front_plugin_t: open, start, step), which the runtime offers (n³'s in n3.plugins, one
from outside through n3.runtime.offer), and its Python part, registered here: a `name`, a `version`,
read(blob) -> parameters (ValueError when malformed) and write(parameters) -> blob, the parameters being the host's
(an export reads them). The standard plug-ins are in n3.plugins.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from n3.message import PORT_IDS

UINT16_MAX, UINT32_MAX, LARGEST_MAX = 0xFFFF, 0xFFFFFFFF, 2 ** 31 - 1
_NAME = re.compile(r"[A-Za-z0-9-]{1,24}")
_registry = {}                                     # (name, version) -> plug-in


class Unsupported(ValueError):
    """A valid front whose plug-in this runtime has not registered."""


class FrontError(ValueError):
    """A step whose units break the front's declarations (arithmetic.md, section 4)."""


@dataclass(frozen=True)
class FrontPort:
    port_id: int               # protocol.md, section 2
    units: int
    largest: int               # the largest value a unit can take


@dataclass(frozen=True)
class Declarations:
    input_shape: tuple         # (height, width, channels)
    ports: tuple               # FrontPorts, in ascending port id
    scratch_bytes: int
    cost: int                  # 0 = not stated
    state_bytes: int = 0       # kept between steps (front.md, 6)


@dataclass(frozen=True, eq=False)
class Front:
    """Equal fronts have the same identity: plug-in name, version and blob (front.md, 1)."""
    plugin: object
    blob: bytes
    params: object
    declared: Declarations

    @property
    def digest(self):
        return hashlib.sha256(self.blob).digest()

    def _identity(self):
        return self.plugin.name, self.plugin.version, self.blob

    def __eq__(self, other):
        return isinstance(other, Front) and self._identity() == other._identity()

    def __hash__(self):
        return hash(self._identity())


def check_name(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"a plug-in name is 1 to 24 ASCII letters, digits or '-', not {name!r}")


def register(plugin):
    check_name(plugin.name)
    if not 0 <= plugin.version <= UINT16_MAX:
        raise ValueError(f"plug-in {plugin.name}: a version is a uint16, not {plugin.version}")
    key = (plugin.name, plugin.version)
    if _registry.get(key, plugin) is not plugin:
        raise ValueError(f"another plug-in is already registered as {plugin.name} {plugin.version}")
    _registry[key] = plugin


def offered(name):
    """Whether this runtime offers any version of plug-in `name`."""
    return any(key[0] == name for key in _registry)


def _registered(name, version):
    if (name, version) not in _registry:
        raise Unsupported(f"plug-in {name} {version} is not registered in this runtime")
    return _registry[(name, version)]


def _check_declarations(where, d):
    ids = [p.port_id for p in d.ports]
    problems = [
        (len(d.input_shape) == 3 and all(1 <= s <= 255 for s in d.input_shape), "an input side outside 1-255"),
        (ids and ids == sorted(set(ids)) and all(i in PORT_IDS for i in ids), "ports not in ascending id 1-254"),
        (all(1 <= p.units <= UINT16_MAX for p in d.ports), "a port with units outside 1-65535"),
        (all(1 <= p.largest <= LARGEST_MAX for p in d.ports), "a port whose largest value is outside 1 to 2^31 - 1"),
        (0 <= d.scratch_bytes <= UINT32_MAX and 0 <= d.cost <= UINT32_MAX, "scratch or cost outside a uint32"),
        (0 <= d.state_bytes <= UINT32_MAX, "state bytes outside a uint32"),
    ]
    for holds, problem in problems:
        if not holds:
            raise ValueError(f"{where} declares {problem}")


@lru_cache(maxsize=64)
def _runtime_front(name, version, blob):
    """The front as the C runtime opens it (n3.runtime.Front): the one implementation of every plug-in's rule."""
    from n3 import runtime
    try:
        return runtime.Front(name, version, blob)
    except runtime.N3Error as refused:
        if refused.code == runtime.N3_ERR_UNSUPPORTED:
            raise Unsupported(f"plug-in {name} {version} is not offered by the runtime ({refused})") from refused
        raise ValueError(f"{name} {version} refuses its blob ({refused})") from refused


def open_front(name, version, blob):
    """front.md, 4: the plug-in must be registered and offered by the runtime, open the blob, and declare within the
    contract. Its parameters are its Python part's reading of the blob; its declarations, the runtime's."""
    plugin, blob = _registered(name, version), bytes(blob)
    try:
        params = plugin.read(blob)
    except Unsupported:
        raise
    except ValueError as refused:
        raise ValueError(f"{name} {version} refuses its blob: {refused}") from refused
    opened = _runtime_front(name, version, blob)
    declared = Declarations(opened.input_shape, tuple(FrontPort(p.port_id, p.units, p.largest) for p in opened.ports),
                            opened.scratch_bytes, opened.cost, opened.state_bytes)
    _check_declarations(f"{name} {version}", declared)
    return Front(plugin, blob, params, declared)


def make_front(plugin, params):
    if _registry.get((plugin.name, plugin.version)) is not plugin:
        raise Unsupported(f"plug-in {plugin.name} {plugin.version} is not registered in this runtime")
    return open_front(plugin.name, plugin.version, plugin.write(params))


def _checked_input(front, x_u8):
    x_u8, shape = np.asarray(x_u8), front.declared.input_shape
    if x_u8.dtype != np.uint8:
        raise ValueError(f"front inputs are unsigned bytes, not {x_u8.dtype}")
    if x_u8.ndim == 3 and shape[2] == 1:
        x_u8 = x_u8[..., None]
    if x_u8.shape[1:] != tuple(shape):
        raise ValueError(f"front inputs of shape (n, {', '.join(map(str, shape))}) expected, got {x_u8.shape}")
    return x_u8


def run_front(front, x_u8):
    """The units of every declared port, in order: one int32 array (n, units) per port, for inputs (n, h, w, c) of
    unsigned bytes ((n, h, w) when there is one channel), run in order from a fresh state."""
    return step_front(front, x_u8, start_front(front))[0]


def start_front(front):
    """A fresh state (front.md, 6): the plug-in's start, or b"" for a front that keeps none."""
    return _runtime_front(front.plugin.name, front.plugin.version, front.blob).start()


def step_front(front, x_u8, state):
    """Inputs run in order from `state` by the runtime: the units of every declared port, each within its range, and
    the state after. A step that breaks the front's ranges raises FrontError (front.md, 4); the caller keeps the state
    after only when none was raised (front.md, 6)."""
    from n3 import runtime
    x_u8 = _checked_input(front, x_u8)
    if not isinstance(state, (bytes, bytearray)) or len(state) != front.declared.state_bytes:
        raise ValueError(f"{front.plugin.name} {front.plugin.version}: a state of {front.declared.state_bytes} bytes "
                         f"expected")
    try:
        return _runtime_front(front.plugin.name, front.plugin.version, front.blob).step(x_u8, bytes(state))
    except runtime.N3Error as refused:
        raise FrontError(f"{front.plugin.name} {front.plugin.version}: {refused}") from refused


def port_units(front, units, port_id):
    """From run_front's output, the units of port `port_id`; 0 means the front's first port (bundle.md, HEAD)."""
    ids = [p.port_id for p in front.declared.ports]
    if port_id == 0:
        return units[0]
    if port_id not in ids:
        raise ValueError(f"the front declares no port {port_id} (ports {ids})")
    return units[ids.index(port_id)]


# --- a plug-in's vectors (front.md, 5) -----------------------------------------------------------------------------

def write_vectors(directory, cases):
    """cases: {name: (front, inputs)}, every front of one plug-in. Writes the blobs, inputs, units and manifest."""
    plugins = {(f.plugin.name, f.plugin.version) for f, _ in cases.values()}
    if len(plugins) != 1:
        raise ValueError("a vectors directory holds one plug-in's cases")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, (front, inputs) in cases.items():
        check_name(name)
        x_u8 = _checked_input(front, inputs)
        files = {"blob": f"{name}.blob", "inputs": f"{name}.inputs.bin", "units": f"{name}.units.bin"}
        (directory / files["blob"]).write_bytes(front.blob)
        (directory / files["inputs"]).write_bytes(x_u8.tobytes())
        (directory / files["units"]).write_bytes(np.hstack(run_front(front, x_u8)).astype("<i4").tobytes())
        entries.append({"name": name, "count": len(x_u8), **files})
    (name, version), = plugins
    manifest = {"plugin": {"name": name, "version": version}, "cases": entries}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def vector_file(directory, name):
    if Path(name).name != name:
        raise ValueError(f"a vectors file is named within its directory, not {name!r}")
    return (directory / name).read_bytes()
