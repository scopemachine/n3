"""A view's front (spec/front.md): it turns input bytes into port units, and n³ checks the boundary. It runs n³'s operations (a
graph, n3e.graph) or a core, C of a project's own (n3e.core), in the C runtime alone (n3e.runtime): this module opens and runs
fronts through it.

  make_front       what it runs and its parameters -> a Front, its declarations checked
  open_front       the name and version of what it runs, and its blob, as a bundle holds them -> the same
  run_front        inputs -> the units of every port, in declared order, each checked against its range, from a
                   fresh state
  start_front      a fresh state (front.md, 6); step_front: inputs from a given state -> units and the state after
  write_vectors    a front's vectors (front.md, 5); n3e.conformance.check_vectors runs them on any runtime
  vector_file      a file of a vectors directory, by a name within it

What a front runs is known on the host by a `name`, a `version`, read(blob) -> parameters (ValueError when malformed) and
write(parameters) -> blob.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from n3e.message import PORT_IDS

UINT16_MAX, UINT32_MAX, LARGEST_MAX = 0xFFFF, 0xFFFFFFFF, 2 ** 31 - 1
_NAME = re.compile(r"[A-Za-z0-9-]{1,24}")


class Unsupported(ValueError):
    """A front that runs what is not here: a core this process did not build, or later operations of n³'s."""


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
    """Equal fronts have the same identity: the name and version of what they run, and their blob (front.md, 1)."""
    runs: object               # n3e.graph.GRAPH, or an n3e.core.Core
    blob: bytes
    params: object
    declared: Declarations

    @property
    def digest(self):
        return hashlib.sha256(self.blob).digest()

    def _identity(self):
        return self.runs.name, self.runs.version, self.blob

    def __eq__(self, other):
        return isinstance(other, Front) and self._identity() == other._identity()

    def __hash__(self):
        return hash(self._identity())


def check_name(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"a name is 1 to 24 ASCII letters, digits or '-', not {name!r}")


def _check_declarations(where, d):
    ids = [p.port_id for p in d.ports]
    problems = [
        (len(d.input_shape) == 3 and all(1 <= s <= 65535 for s in d.input_shape), "an input side outside 1-65535"),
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
    """The front as the C runtime opens it (n3e.runtime.Front)."""
    from n3e import runtime
    try:
        return runtime.Front(name, version, blob)
    except runtime.N3Error as refused:
        if refused.code == runtime.N3_ERR_UNSUPPORTED:
            raise Unsupported(f"this runtime does not run {name} {version} ({refused})") from refused
        raise ValueError(f"{name} {version} refuses its blob ({refused})") from refused


def _named(name, version):
    """What a front runs, by name and version: n³'s operations, or a core this process compiled."""
    from n3e.core import compiled
    from n3e.graph import GRAPH
    if (name, version) == (GRAPH.name, GRAPH.version):
        return GRAPH
    core = compiled(name, version)
    if core is None:
        raise Unsupported(f"{name} {version} is neither n³'s operations, {GRAPH.name} {GRAPH.version}, nor a core built here")
    return core


def open_front(name, version, blob):
    """front.md, 4: what it runs is here, opens the blob, and declares within the contract. Its parameters are the host's
    reading of the blob; its declarations, the runtime's."""
    return _opened(_named(name, version), bytes(blob))


def make_front(runs, params):
    return _opened(runs, bytes(runs.write(params)))


def _opened(runs, blob):
    try:
        params = runs.read(blob)
    except Unsupported:
        raise
    except ValueError as refused:
        raise ValueError(f"{runs.name} {runs.version} refuses its blob: {refused}") from refused
    opened = _runtime_front(runs.name, runs.version, blob)
    declared = Declarations(opened.input_shape, tuple(FrontPort(p.port_id, p.units, p.largest) for p in opened.ports),
                            opened.scratch_bytes, opened.cost, opened.state_bytes)
    _check_declarations(f"{runs.name} {runs.version}", declared)
    return Front(runs, blob, params, declared)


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
    """A fresh state (front.md, 6): b"" for a front that keeps none."""
    return _runtime_front(front.runs.name, front.runs.version, front.blob).start()


def step_front(front, x_u8, state, skipped=0):
    """Inputs run in order from `state` by the runtime, the first after `skipped` ticks that did not run
    (arithmetic.md, 16j): the units of every declared port, each within its range, and the state after. A step that breaks
    the front's ranges raises FrontError (front.md, 4); the caller keeps the state after only when none was raised
    (front.md, 6)."""
    from n3e import runtime
    x_u8 = _checked_input(front, x_u8)
    if not isinstance(state, (bytes, bytearray)) or len(state) != front.declared.state_bytes:
        raise ValueError(f"{front.runs.name} {front.runs.version}: a state of {front.declared.state_bytes} bytes "
                         f"expected")
    try:
        return _runtime_front(front.runs.name, front.runs.version, front.blob).step(x_u8, bytes(state), skipped)
    except runtime.N3Error as refused:
        raise FrontError(f"{front.runs.name} {front.runs.version}: {refused}") from refused


# --- a front's vectors (front.md, 5) -----------------------------------------------------------------------------

def write_vectors(directory, cases):
    """cases: {name: (front, inputs)}, all fronts that run the same. Writes the blobs, inputs, units and manifest."""
    running = {(f.runs.name, f.runs.version) for f, _ in cases.values()}
    if len(running) != 1:
        raise ValueError("a vectors directory holds the cases of one thing that fronts run")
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
    (name, version), = running
    manifest = {"runs": {"name": name, "version": version}, "cases": entries}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def vector_file(directory, name):
    if Path(name).name != name:
        raise ValueError(f"a vectors file is named within its directory, not {name!r}")
    return (directory / name).read_bytes()
