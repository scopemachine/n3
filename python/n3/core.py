"""The core of an intake: its computation as C of the project's own, one file named beside the class (spec/deployment.md,
"Intakes"; front.md, 8). Its struct says by name, and by the type of each member, what it is told, keeps and gives
(n3_core.h); the class says how many and which. n³ reads the struct, holds the two to each other, writes under the C what
runs it, compiles that here under the warnings a firmware's build has, offers it to this process's runtime, and hands the
same files to the firmware (n3.firmware).

  Stated                    what an intake states: the shape it takes, and gives, keeps and settings by name
  core_at(path)             the core in that file, compiled: its name and version, its members, and its files
  opened(path, stated)      its front, telling its units as they are
  fitted(path, stated, x)   its front and segments, each name's scale running to the most it gave on the experience x
"""
import hashlib
import os
import re
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from n3 import _native
from n3._native import C, ffi, lib
from n3.front import check_name, make_front, register, run_front
from n3.graph import GRAPH

WARNINGS = ("-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wshadow", "-Wstrict-prototypes", "-Wcast-qual",
            "-Wconversion", "-Werror")                                  # runtime/Makefile's
LARGEST = 2 ** 31 - 1
FORMAT = 1                              # of the blob (n3_core.c)
PARTS = ("settings", "keeps", "gives")
_NUMBERS = {f"{letter}{bits}": np.dtype(f"{letter}{bits // 8}").type for bits in (8, 16, 32, 64) for letter in "iu"}
_TYPES = {                              # of a member of its struct: which part of the core it is, the form, the number
    **{f"{kind.__name__}_t": ("settings", "NUMBER", short) for short, kind in _NUMBERS.items() if "64" not in short},
    **{f"n3_{short}s_t": ("settings", "ARRAY", short) for short in _NUMBERS if "64" not in short},
    **{f"n3_kept_{short}s_t": ("keeps", "KEPT", short) for short in _NUMBERS},
    "n3_units_t": ("gives", "UNITS", "i32")}
_LACKS = {"settings": "has the setting {}", "keeps": "has {} to keep", "gives": "has {} to give"}
_STRANGE = {"settings": "states the setting {}", "keeps": "keeps {}", "gives": "gives {}"}
_WHOLE = ("-Wl,-z,defs",) if sys.platform == "linux" else ()            # a function that is missing is told now, by its name
_INCLUDE = re.compile(rb'^\s*#\s*include\s*"([^"]+)"', re.MULTILINE)
_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)
_DECLARED = re.compile(r"\bN3_CORE\s*\(\s*(\w+)\s*\)\s*(\w+)\s*=")
_MEMBER = re.compile(r"(\w+)\s+(\w+(?:\s*,\s*\w+)*)")
_ready = {}                             # the files' digest -> the Core this process compiled and offers


@dataclass(frozen=True)
class Stated:
    who: str                        # the intake's name, for what is refused
    takes: tuple                    # height, width, channels
    gives: dict
    keeps: dict
    settings: dict


@dataclass(frozen=True)
class Member:
    """One name of a core's struct."""
    name: str
    part: str                       # settings, keeps or gives
    form: str                       # N3_CORE_<form>
    short: str                      # N3_CORE_<short>, the number

    @property
    def kind(self):
        return _NUMBERS[self.short]

    def cast(self, where, value):
        """`value` in the core's kind of number, unchanged, or refused."""
        values = np.asarray(value)
        if values.size and values.dtype.kind not in "biu":
            raise ValueError(f"{where} is not of whole numbers ({value!r}); a device computes in them, so state what one "
                             f"stands for")
        alone = self.form == "NUMBER"
        if alone != (values.ndim == 0):
            raise ValueError(f"{where} is {'a number' if alone else 'an array'} in the core, not {value!r}")
        low, high = np.iinfo(self.kind).min, np.iinfo(self.kind).max
        if values.size and not low <= int(values.min()) <= int(values.max()) <= high:
            raise ValueError(f"{where} is a {self.kind.__name__} in the core, {low} to {high}, which does not hold {value!r}")
        return values.astype(self.kind).reshape(-1)


class Core:
    """To n3.front it is a plug-in whose parameters are the bytes _blob gives."""

    write = read = staticmethod(bytes)

    def __init__(self, path, version, files):
        self.stem, self.name, self.version = path.stem, path.stem.replace("_", "-"), version
        self.symbol, self.plugin = f"n3_{path.stem}_core", f"n3_{path.stem}_plugin"
        members, struct_ = _read(path, files[path.name].decode(errors="replace"))
        self.settings, self.keeps, self.gives = ([m for m in members if m.part == part] for part in PARTS)
        self.files = {**files, path.name: files[path.name] + self._under(struct_).encode()}      # as compiled: a firmware gets these
        self._record = None

    def offer(self, library):
        self._record = _native.offer_core(library, self.symbol, self.plugin)

    def _under(self, struct_):
        """What runs the core as a front plug-in, written under its own C so that one compiler sees both."""
        core, own = f"{self.stem}_core", f"n3_{self.stem}"
        lists = "\n".join(f"static const n3_core_member_t {own}_{part}[] = {{{self._listed(struct_, getattr(self, part))}}};"
                          for part in PARTS)
        return f"""

/* --- Written by n3 build: what runs the core above on n³ (n3_core.h). ------------------------------------------------- */
static void {own}_step(const void *core, const n3_frame_t *takes)
{{
    {core}.step((const {struct_} *)core, takes);
}}

static const char *{own}_refusal(const void *core, const n3_frame_t *takes)
{{
    if ({core}.step == NULL) {{
        return "it declares no .step, which does one tick";
    }}
    return {core}.refusal == NULL ? NULL : {core}.refusal((const {struct_} *)core, takes);
}}

{lists}
extern const n3_core_t {self.symbol};
extern const n3_front_plugin_t {self.plugin};
const n3_core_t {self.symbol} = {{
    sizeof({struct_}), {own}_step, {own}_refusal, {", ".join(f"{own}_{part}" for part in PARTS)}}};
N3_CORE_PLUGIN({self.plugin}, {self.symbol}, "{self.name}", {self.version});
"""

    @staticmethod
    def _listed(struct_, members):
        entries = (f'{{"{m.name}", (uint16_t)offsetof({struct_}, {m.name}), N3_CORE_{m.form}, N3_CORE_{m.short.upper()}}}'
                   for m in members)
        return "\n    " + ",\n    ".join([*entries, "{NULL, 0, 0, 0}"])

    def refusal(self, blob):
        """What the core finds wrong with a blob, in words, or None."""
        held = ffi.new("uint32_t[]", (len(blob) + 3) // 4 or 1)         # a blob stands on 4 bytes, as in a bundle
        ffi.memmove(held, blob, len(blob))
        said = lib.n3_core_refusal(self._record, ffi.cast("const uint8_t *", held), len(blob))
        return None if said == ffi.NULL else ffi.string(said).decode(errors="replace")


def _read(path, source):
    """The members of its struct, in order, and the struct's name."""
    code = _COMMENT.sub(" ", source)
    declared = _DECLARED.findall(code)
    if [name for _, name in declared] != [f"{path.stem}_core"]:
        raise ValueError(f"{path.name} says at its end that it is a core, `N3_CORE(<its struct>) {path.stem}_core = {{.step = ...}};`, "
                         f"once; it has {', '.join(repr(name) for _, name in declared) or 'no N3_CORE'}")
    (struct_, _), = declared
    body = re.search(rf"\btypedef\s+struct\b[^{{;]*{{([^{{}}]*)}}\s*{struct_}\s*;", code)
    if body is None:
        raise ValueError(f"{path.name} is a core of {struct_}, but holds no `typedef struct {{ ... }} {struct_};`, which says what it "
                         f"is told, keeps and gives")
    members = [member for line in body[1].split(";") if line.strip() for member in _members(path, struct_, line.strip())]
    if len(members) > C.N3_CORE_MEMBERS:
        raise ValueError(f"{path.name}: {struct_} has {len(members)} members; a core has at most {C.N3_CORE_MEMBERS}")
    given = sum(member.part == "gives" for member in members)
    if not 1 <= given <= C.N3_CORE_NAMES:
        raise ValueError(f"{path.name}: {struct_} has {given} members of n3_units_t; a core gives 1 to {C.N3_CORE_NAMES} names")
    return members, struct_


def _members(path, struct_, line):
    found = _MEMBER.fullmatch(line)
    if found is None or found[1] not in _TYPES:
        raise ValueError(f"{path.name}: {struct_} holds {line!r}, which n³ cannot fill; a member is a setting (int8_t to "
                         f"uint32_t, or an array of them, n3_i8s_t to n3_u32s_t), something it keeps (n3_kept_i8s_t to "
                         f"n3_kept_u64s_t) or gives (n3_units_t)")
    return [Member(name.strip(), *_TYPES[found[1]]) for name in found[2].split(",")]


# --- an intake's front ------------------------------------------------------------------------------------------------

def opened(path, stated, largest=None):
    """`largest`: per name it gives, the most a unit is told as, cut there; none stated, no cut."""
    core = core_at(path)
    blob = _blob(core, path, stated, largest or [LARGEST] * len(core.gives))
    wrong = core.refusal(blob)
    if wrong:
        raise ValueError(f"{path.name} refuses what {stated.who} states: {wrong}")
    return make_front(core, blob)


def fitted(path, stated, experience):
    """Past the most a unit gave on the experience its code is at its highest already, so it is cut there."""
    growing = opened(path, stated)
    names = [member.name for member in growing.plugin.gives]
    counts = [stated.gives[name] for name in names]
    units = np.hstack(run_front(growing, experience))
    ends = np.cumsum(counts)
    most = [int(units[:, end - count:end].max()) for count, end in zip(counts, ends)]
    for name, reached in zip(names, most):
        if reached == 0:
            raise ValueError(f"{stated.who}: {name!r} stays at 0 on all of its experience, so nothing tells its scale; the "
                             f"experience must hold what moves it")
    front = opened(path, stated, most)
    scales = [(count, 1 / reached) for count, reached in zip(counts, most)]
    return front, [[(count, unit, port.largest) for count, unit in scales[k * C.N3_MAX_SEGMENTS:][:C.N3_MAX_SEGMENTS]]
                   for k, port in enumerate(front.declared.ports)]


def _blob(core, path, stated, largest):
    """What the core's struct is filled from on every tick (n3_core.c)."""
    keeps, gives, settings = (_matched(core, path, stated, part) for part in ("keeps", "gives", "settings"))
    data = struct.pack("<I", FORMAT)
    for member, value in keeps:
        starts = _starts(f"{stated.who} keeps {member.name!r}, which", member, value)
        data += struct.pack("<2I", len(starts), bool(starts.any())) + (_padded(starts) if starts.any() else b"")
    data += struct.pack("<3I", *stated.takes)
    for (member, units), most in zip(gives, largest):
        data += struct.pack("<2I", _how_many(f"{stated.who} gives {member.name!r}, which", units), most)
    for member, value in settings:
        values = member.cast(f"{stated.who}'s setting {member.name!r}", value)
        data += (struct.pack("<I", int(values[0]) & 0xFFFFFFFF) if member.form == "NUMBER"
                 else struct.pack("<I", len(values)) + _padded(values))
    return data


def _matched(core, path, stated, part):
    """[(a member of the core, what the intake states of it)]: the same names on both sides."""
    held, given = getattr(core, part), getattr(stated, part)
    if not isinstance(given, dict):
        raise ValueError(f"{stated.who}: {part} states each thing by its name in {path.name}, {{name: ...}}, not {given!r}")
    names = [member.name for member in held]
    for name in names:
        if name not in given:
            raise ValueError(f"{path.name} {_LACKS[part].format(repr(name))}, which {stated.who} does not state")
    for name in given:
        if name not in names:
            raise ValueError(f"{stated.who} {_STRANGE[part].format(repr(name))}, which {path.name} does not have")
    return [(member, given[member.name]) for member in held]


def _how_many(where, count):
    if isinstance(count, bool) or not isinstance(count, (int, np.integer)) or count < 1:
        raise ValueError(f"{where} says how many there are, a whole number of at least 1, not {count!r}")
    return int(count)


def _starts(where, member, value):
    """How many, each from 0, or the values it starts from."""
    if np.ndim(value) == 0:
        return np.zeros(_how_many(where, value), member.kind)
    return member.cast(where, value)


def _padded(values):
    data = values.astype(values.dtype.newbyteorder("<")).tobytes()
    return data + bytes(-len(data) % 4)


# --- compiled, once in a process --------------------------------------------------------------------------------------

def core_at(path):
    _check_name(path)
    files = _files(path)
    digest = _digest(files)
    if digest not in _ready:
        core = Core(path, int.from_bytes(digest[:2], "little"), files)
        _compile_and_offer(path, core)
        _ready[digest] = core
    register(_ready[digest])
    return _ready[digest]


def _check_name(path):
    if path.suffix != ".c" or not path.stem.isidentifier():
        raise ValueError(f"a core is a C file named as C names things, <name>.c, not {path.name!r}")
    if path.stem.startswith("n3_") or path.stem in ("n3", GRAPH.name):
        raise ValueError(f"{path.name}: {path.stem} is a name of n³'s own; the core needs another")
    try:
        check_name(path.stem.replace("_", "-"))
    except ValueError as refused:
        raise ValueError(f"{path.name}: {refused}") from refused


def _files(path):
    """The core as it stands now, and the headers beside it that it includes, by name."""
    if not path.is_file():
        raise ValueError(f"{path} is not there; an intake names it as its core")
    files, wanted = {}, [path.name]
    while wanted:
        name = wanted.pop()
        files[name] = (path.parent / name).read_bytes()
        for included in (found.decode(errors="replace") for found in _INCLUDE.findall(files[name])):
            if "/" in included:
                raise ValueError(f"{path.parent / name} includes {included!r}; a core and its headers stand beside each other, "
                                 f"since a firmware gets them in one folder")
            if included not in files and included not in wanted and (path.parent / included).is_file():
                wanted.append(included)
    return dict(sorted(files.items()))


def _digest(files):
    """Its first two bytes are the core's version, so C that changed is another version, and a firmware refuses a bundle
    built for other C than its own (front.md, 1)."""
    whole = hashlib.sha256()
    for name, data in files.items():
        whole.update(f"{name}\0{len(data)}\0".encode() + data)
    return whole.digest()


def _compile_and_offer(path, core):
    """Compiled from its own files alone, as a firmware's build has them."""
    with tempfile.TemporaryDirectory() as folder:                        # the library stays mapped once it is loaded
        for name, data in core.files.items():
            (Path(folder) / name).write_bytes(data)
        library = Path(folder) / "core.so"
        compiler = os.environ.get("CC", "gcc").split()
        command = [*compiler, *WARNINGS, *_native.include_flags(), "-O2", "-shared", "-fPIC", "-o", str(library), path.name,
                   str(_native.LIB_DIR / "libn3.so"), *_WHOLE]
        try:
            ran = subprocess.run(command, cwd=folder, capture_output=True, text=True, check=False)
        except OSError as refused:
            raise ValueError(f"{path} is C, which this machine compiles with {compiler[0]}: {refused}") from refused
        if ran.returncode:
            raise ValueError(f"{path} does not compile:\n{ran.stderr.strip()}")
        core.offer(library)
