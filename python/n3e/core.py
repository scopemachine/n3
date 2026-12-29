"""C of a project's own, one file named beside a class: an intake's computation, its core (spec/deployment.md, "Intakes";
front.md, 8), or what judges a reward, a critic (critics/reward.md, 11). Its struct says by name, and by the type of each
member, what it is told, keeps and gives (n3_core.h); the class says how many and which. n³ reads the struct, holds the two to
each other, writes under the C what runs it, compiles that here under the warnings a firmware's build has, for this process's
runtime, and hands the same files to the firmware (n3e.firmware).

  Stated                    what a class states: the shape it takes, and gives, keeps, settings and fades by name
  core_at(path)             the core in that file, compiled: its name and version, its members, and its files
  critic_at(path)           the critic in that file, likewise
  compiled(name, version)   the one a bundle's front names, when this process compiled it
  opened(path, stated)      its front, telling its units as they are
  fitted(path, stated, x)   its front and segments, each name's scale running to the most it gave on the experience x
  judging(path, stated, reads, acts)    the critic, and its settings as a bundle holds them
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

from n3e import _native, derive
from n3e._native import C, ffi, lib
from n3e.critics import outcome, reward
from n3e.front import check_name, make_front, run_front
from n3e.graph import GRAPH

WARNINGS = ("-std=c99", "-Wall", "-Wextra", "-Wpedantic", "-Wshadow", "-Wstrict-prototypes", "-Wcast-qual",
            "-Wconversion", "-Werror")                                  # runtime/Makefile's
LARGEST = 2 ** 31 - 1
FORMAT = 2                              # of the blob (n3_core.c)
STARTS, FADES = 1, 2                    # what the blob says of an array kept (n3_core.c)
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
_MEMBER = re.compile(r"(\w+)\s+(\w+(?:\s*,\s*\w+)*)")
_ready = {}                             # what it is and its files' digest -> the Core or Critic this process compiled


@dataclass(frozen=True)
class Stated:
    who: str                        # the class's name, for what is refused
    takes: tuple                    # height, width, channels
    gives: dict
    keeps: dict
    settings: dict
    fades: dict                     # {what it keeps: seconds, or None where it stays}
    tick_s: float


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


class _Own:
    """A project's C: what it declares itself to be at its end, and the record n³ writes under it."""

    what = macro = record = None    # n3_core.h's words: core, N3_CORE, n3_core_t
    parts = ()                      # what the members of its struct may be
    does = returns = told = None    # its one function that must be there, and that function's type
    unless = None                   # what is wrong without it
    taken = ()                      # names of n³'s own

    def __init__(self, path, version, files):
        self.stem, self.name, self.version = path.stem, path.stem.replace("_", "-"), version
        self.symbol = f"n3_{path.stem}_{self.what}"
        members, struct_ = _read(path, files[path.name].decode(errors="replace"), type(self))
        self.settings, self.keeps, self.gives = ([m for m in members if m.part == part] for part in PARTS)
        self.files = {**files, path.name: files[path.name] + self._under(struct_).encode()}      # as compiled: a firmware gets these
        self._record = None

    def load(self, library):
        self._record = _native.add_core(library, self.symbol, self.record)

    def kept(self, blob):
        """[(a member it keeps, how many, the share of it a skipped tick leaves in 1/2^32 or None where it stays)], in order,
        as its blob says (_kept)."""
        found, at = [], 4                                               # after FORMAT
        for member in self.keeps:
            (count, says), share = struct.unpack_from("<2I", blob, at), None
            at += 8
            if says & FADES:
                (share,), at = struct.unpack_from("<I", blob, at), at + 4
            if says & STARTS:
                at += -(-count * member.kind().itemsize // 4) * 4
            found.append((member, count, share))
        return found

    def _under(self, struct_):
        """What runs it, written under its own C so that one compiler sees both."""
        declared, own = f"{self.stem}_{self.what}", f"n3_{self.stem}"
        lists = "\n".join(f"static const n3_core_member_t {own}_{part}[] = {{{self._listed(struct_, getattr(self, part))}}};"
                          for part in self.parts)
        return f"""

/* --- Written by n3 build: what runs the {self.what} above on n³ (n3_core.h). {"-" * (51 - len(self.what))} */
static {self.returns} {own}_{self.does}(const void *own, const {self.told} *told)
{{
    {"" if self.returns == "void" else "return "}{declared}.{self.does}((const {struct_} *)own, told);
}}

static const char *{own}_refusal(const void *own, const {self.told} *told)
{{
    if ({declared}.{self.does} == NULL) {{
        return "{self.unless}";
    }}
    return {declared}.refusal == NULL ? NULL : {declared}.refusal((const {struct_} *)own, told);
}}

{lists}
extern const {self.record} {self.symbol};
const {self.record} {self.symbol} = {{
    "{self.name}", {self.version}, sizeof({struct_}), {own}_{self.does}, {own}_refusal,
    {", ".join(f"{own}_{part}" for part in self.parts)}}};
"""

    @staticmethod
    def _listed(struct_, members):
        entries = (f'{{"{m.name}", (uint16_t)offsetof({struct_}, {m.name}), N3_CORE_{m.form}, N3_CORE_{m.short.upper()}}}'
                   for m in members)
        return "\n    " + ",\n    ".join([*entries, "{NULL, 0, 0, 0}"])

    def _refusal(self, call, blob, *how_many):
        """What it finds wrong with a blob, in words, or None."""
        held = ffi.new("uint32_t[]", (len(blob) + 3) // 4 or 1)         # a blob stands on 4 bytes, as in a bundle
        ffi.memmove(held, blob, len(blob))
        said = call(self._record, ffi.cast("const uint8_t *", held), len(blob), *how_many)
        return None if said == ffi.NULL else ffi.string(said).decode(errors="replace")


class Core(_Own):
    """To n3e.front, what a front runs, whose parameters are the bytes _blob gives."""

    what, macro, record, parts = "core", "N3_CORE", "n3_core_t", PARTS
    does, returns, told = "step", "void", "n3_frame_t"
    unless = "it declares no .step, which does one tick"
    taken = (GRAPH.name,)
    write = read = staticmethod(bytes)

    def refusal(self, blob):
        return self._refusal(lib.n3_core_refusal, blob)


class Critic(_Own):
    what, macro, record, parts = "critic", "N3_CRITIC", "n3_critic_t", ("settings", "keeps")
    does, returns, told = "judge", "int", "n3_told_t"
    unless = "it declares no .judge, which says which way the output erred"
    taken = (reward.NAME, outcome.NAME)

    def refusal(self, blob, n_reads, n_acts):
        return self._refusal(lib.n3_critic_refusal, blob, n_reads, n_acts)


def _read(path, source, kind):
    """The members of its struct, in order, and the struct's name."""
    code = _COMMENT.sub(" ", source)
    declared = re.findall(rf"\b{kind.macro}\s*\(\s*(\w+)\s*\)\s*(\w+)\s*=", code)
    if [name for _, name in declared] != [f"{path.stem}_{kind.what}"]:
        raise ValueError(f"{path.name} says at its end that it is a {kind.what}, "
                         f"`{kind.macro}(<its struct>) {path.stem}_{kind.what} = {{.{kind.does} = ...}};`, once; it has "
                         f"{', '.join(repr(name) for _, name in declared) or f'no {kind.macro}'}")
    (struct_, _), = declared
    body = re.search(rf"\btypedef\s+struct\b[^{{;]*{{([^{{}}]*)}}\s*{struct_}\s*;", code)
    if body is None:
        raise ValueError(f"{path.name} is a {kind.what} of {struct_}, but holds no `typedef struct {{ ... }} {struct_};`, which says what it "
                         f"is told and keeps{' and gives' if 'gives' in kind.parts else ''}")
    members = [member for line in body[1].split(";") if line.strip() for member in _members(path, struct_, line.strip(), kind)]
    if len(members) > C.N3_CORE_MEMBERS:
        raise ValueError(f"{path.name}: {struct_} has {len(members)} members; a {kind.what} has at most {C.N3_CORE_MEMBERS}")
    given = sum(member.part == "gives" for member in members)
    if "gives" in kind.parts and not 1 <= given <= C.N3_CORE_NAMES:
        raise ValueError(f"{path.name}: {struct_} has {given} members of n3_units_t; a core gives 1 to {C.N3_CORE_NAMES} names")
    return members, struct_


def _members(path, struct_, line, kind):
    found = _MEMBER.fullmatch(line)
    if found is None or _TYPES.get(found[1], (None,))[0] not in kind.parts:
        raise ValueError(f"{path.name}: {struct_} holds {line!r}, which n³ cannot fill; a member is a setting (int8_t to "
                         f"uint32_t, or an array of them, n3_i8s_t to n3_u32s_t), something it keeps (n3_kept_i8s_t to "
                         f"n3_kept_u64s_t){' or gives (n3_units_t)' if 'gives' in kind.parts else ''}")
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
    names = [member.name for member in growing.runs.gives]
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


def judging(path, stated, n_reads, n_acts):
    critic = critic_at(path)
    blob = _kept(critic, path, stated) + _set(critic, path, stated)
    wrong = critic.refusal(blob, n_reads, n_acts)
    if wrong:
        raise ValueError(f"{path.name} refuses what {stated.who} states: {wrong}")
    return critic, blob


def _blob(core, path, stated, largest):
    """What the core's struct is filled from on every tick (n3_core.c)."""
    kept, given = _kept(core, path, stated), struct.pack("<3I", *stated.takes)
    for (member, units), most in zip(_matched(core, path, stated, "gives"), largest):
        given += struct.pack("<2I", _how_many(f"{stated.who} gives {member.name!r}, which", units), most)
    return kept + given + _set(core, path, stated)


def _kept(core, path, stated):
    data, kept = struct.pack("<I", FORMAT), _matched(core, path, stated, "keeps")
    shares = _shares(stated)
    for member, value in kept:
        starts, share = _starts(f"{stated.who} keeps {member.name!r}, which", member, value), shares[member.name]
        given, fades = bool(starts.any()), share is not None
        data += struct.pack("<2I", len(starts), STARTS * given | FADES * fades)
        data += (struct.pack("<I", share) if fades else b"") + (_padded(starts) if given else b"")
    return data


def _shares(stated):
    """{what it keeps: the share of it a skipped tick leaves, None where it stays} (arithmetic.md, 16j)."""
    who, fades = stated.who, stated.fades
    if not isinstance(fades, dict):
        raise ValueError(f"{who}: fades states each thing it keeps by its name, {{name: seconds}}, not {fades!r}")
    for name in fades:
        if name not in stated.keeps:
            raise ValueError(f"{who} fades {name!r}, which it does not keep")
    for name in stated.keeps:
        if name not in fades:
            raise ValueError(f"{who} keeps {name!r}, and its fades does not say what becomes of it over ticks that are skipped: "
                             f"the seconds after which about a third of it is left, 0 when it is gone after one tick, None when "
                             f"it stays")
    return {name: None if seconds is None else derive.share_kept(seconds, stated.tick_s, f"{who} fades {name!r}")
            for name, seconds in fades.items()}


def _set(core, path, stated):
    data = b""
    for member, value in _matched(core, path, stated, "settings"):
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
    return _at(path, Core)


def critic_at(path):
    return _at(path, Critic)


def _at(path, kind):
    _check_name(path, kind)
    files = _files(path, kind)
    files_digest = digest(files)
    if (kind, files_digest) not in _ready:
        core = kind(path, int.from_bytes(files_digest[:2], "little"), files)
        _compile(path, core)
        _ready[kind, files_digest] = core
    return _ready[kind, files_digest]


def compiled(name, version):
    return next((core for core in _ready.values() if isinstance(core, Core) and (core.name, core.version) == (name, version)),
                None)


def _check_name(path, kind):
    if path.suffix != ".c" or not path.stem.isidentifier():
        raise ValueError(f"a {kind.what} is a C file named as C names things, <name>.c, not {path.name!r}")
    if path.stem.startswith("n3_") or path.stem in ("n3", *kind.taken):
        raise ValueError(f"{path.name}: {path.stem} is a name of n³'s own; the {kind.what} needs another")
    try:
        check_name(path.stem.replace("_", "-"))
    except ValueError as refused:
        raise ValueError(f"{path.name}: {refused}") from refused


def _files(path, kind):
    """The file as it stands now, and the headers beside it that it includes, by name."""
    if not path.is_file():
        raise ValueError(f"{path} is not there; {'an intake' if kind is Core else 'a critic'} names it as its core")
    files, wanted = {}, [path.name]
    while wanted:
        name = wanted.pop()
        files[name] = (path.parent / name).read_bytes()
        for included in (found.decode(errors="replace") for found in _INCLUDE.findall(files[name])):
            if "/" in included:
                raise ValueError(f"{path.parent / name} includes {included!r}; a {kind.what} and its headers stand beside each "
                                 f"other, since a firmware gets them in one folder")
            if included not in files and included not in wanted and (path.parent / included).is_file():
                wanted.append(included)
    return dict(sorted(files.items()))


def digest(files):
    """SHA-256 of {name: bytes}, in that order. Of a core's files, its first two bytes are the core's version, so C that
    changed is another version, and a firmware refuses a bundle built for other C than its own (front.md, 1)."""
    whole = hashlib.sha256()
    for name, data in files.items():
        whole.update(f"{name}\0{len(data)}\0".encode() + data)
    return whole.digest()


def _compile(path, core):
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
        core.load(library)
