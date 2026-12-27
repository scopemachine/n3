"""Private: the C runtime loaded from Python, through cffi in ABI mode.

`make -C runtime lib` builds the runtime, the plug-ins and the reward critic n3 ships as one shared library, with
n3.h as the compiler reads it; this module declares that header to cffi and loads it. It is the one place that knows C is
underneath: n3.runtime builds the public classes on it, and another language's binding would replace this
module, not n3.runtime's API.

    DEFINES, C   the header's N3_* constants (C is a namespace over them)
    ffi, lib     the cffi interface and the loaded library
    offer        offer an outside plug-in's shared library beside n3's
    N3Error      a call the runtime refused; .code is its N3_ERR_*

The library is found in this order: N3_LIB_DIR names a folder with a built library and its declarations; a
checkout's own build (`make -C runtime lib`, run on first use); the library built into the installed package at
install time (`n3/_lib`, see setup.py).
"""
import ast
import operator
import os
import re
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from cffi import FFI

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parents[1]


def _find_lib_dir(env_value, package_dir, root):
    """(folder, build_from_a_checkout) for the C library: N3_LIB_DIR, then a checkout's own build (its runtime/
    Makefile beside python/), then the library inside the installed package."""
    if env_value:
        return Path(env_value), False
    if package_dir.parent.name == "python" and (root / "runtime" / "Makefile").is_file():
        return root / "out" / "c-build" / "lib", True
    return package_dir / "_lib", False


LIB_DIR, _FROM_CHECKOUT = _find_lib_dir(os.environ.get("N3_LIB_DIR"), PACKAGE, ROOT)
_BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.floordiv,
           ast.LShift: operator.lshift, ast.RShift: operator.rshift, ast.BitOr: operator.or_}


def _evaluate(text, names):
    """An integer constant expression of the header (no casts, no suffixes): positive operands, so / is C's."""
    def walk(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            return _BINARY[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        raise ValueError(f"not an integer constant: {text}")
    return walk(ast.parse(text.strip(), mode="eval").body)


def _defines(text):
    """The header's object-like N3_ constants, resolved in as many passes as they refer to each other."""
    pending, known, progress = dict(re.findall(r"^#define (N3_\w+) (.+)$", text, re.MULTILINE)), {}, True
    while pending and progress:
        progress = False
        for name, value in list(pending.items()):
            try:
                known[name] = _evaluate(value, known)
            except (ValueError, SyntaxError):
                continue
            del pending[name]
            progress = True
    return known


def _declarations(text):
    """The preprocessed header as cffi reads it: array sizes computed; global variables without `const`, which cffi
    would take for a constant it cannot read from a dlopen'd library."""
    text = re.sub(r"\[([^\[\]]*[^\[\]\d\s][^\[\]]*)\]", lambda m: f"[{_evaluate(m.group(1), {})}]", text)
    return re.sub(r"^extern\s+const\s+", "extern ", text, flags=re.MULTILINE)


def _build():
    if _FROM_CHECKOUT:
        subprocess.run(["make", "-s", "-C", str(ROOT / "runtime"), "lib"], check=True, stdout=subprocess.DEVNULL)


try:
    _build()
    _API = (LIB_DIR / "n3_api.h").read_text()
    DEFINES = _defines((LIB_DIR / "n3_defines.h").read_text())
    ffi = FFI()
    ffi.cdef(_declarations(_API))
    lib = ffi.dlopen(str(LIB_DIR / "libn3.so"))
except (OSError, subprocess.CalledProcessError) as refused:
    raise RuntimeError(
        "n3.runtime needs the C library built from runtime/ (make -C runtime lib); "
        f"set N3_LIB_DIR to a folder holding libn3.so, n3_api.h and n3_defines.h (not {LIB_DIR}), "
        "or run from an n3 checkout, or reinstall n3-engine (installing builds the C library and needs "
        f"gcc and make): {refused}") from refused
globals().update(DEFINES)
C = SimpleNamespace(**DEFINES)
STANDARD = ffi.addressof(lib, "n3_standard_plugins")
_outside = {"libraries": [], "list": [STANDARD.list[k] for k in range(STANDARD.count)], "set": STANDARD}


def offer(library, *symbols):
    """Front plug-ins from outside n³ (spec/front.md): a shared library built against n3.h and the names of its
    n3_front_plugin_t, offered from now on beside n³'s wherever a plug-in set is not handed over."""
    for symbol in symbols:
        if not re.fullmatch(r"[A-Za-z_]\w*", symbol):
            raise ValueError(f"a plug-in is named by a C identifier, not {symbol!r}")
        ffi.cdef(f"extern n3_front_plugin_t {symbol};", override=True)    # cffi takes no const globals
    loaded = ffi.dlopen(str(library))
    _outside["libraries"].append(loaded)
    taken = {(ffi.string(p.name).decode(), p.version) for p in _outside["list"]}
    for symbol in symbols:
        plugin = ffi.addressof(loaded, symbol)
        key = (ffi.string(plugin.name).decode(), plugin.version)
        if key not in taken:
            _outside["list"].append(plugin)
            taken.add(key)
    pointers = ffi.new("const n3_front_plugin_t *[]", _outside["list"])
    _outside["set"] = ffi.new("n3_plugins_t *", {"plugins_bytes": ffi.sizeof("n3_plugins_t"), "list": pointers, "count": len(_outside["list"])})
    _outside["pointers"] = pointers


def offer_core(library, core, plugin):
    """A project's core (n3_core.h), compiled into `library`: `plugin`, the front plug-in that runs it, offered beside n³'s, and
    its record, the n3_core_t `core`. Refused when this process already offers other C under its name and version."""
    ffi.cdef(f"extern n3_core_t {core};", override=True)
    offer(library, plugin)
    loaded = _outside["libraries"][-1]
    offered_as = ffi.addressof(loaded, plugin)
    if offered_as not in _outside["list"]:
        raise ValueError(f"this process already offers {ffi.string(offered_as.name).decode()} {offered_as.version} from other C")
    return ffi.addressof(loaded, core)


def offered():
    """The plug-ins this runtime offers: n³'s, and those offered from outside."""
    return _outside["set"]


def runtime_sources():
    """The folder of n³'s C, the checkout's runtime/ or the copy the install put in the package."""
    if PACKAGE.parent.name == "python" and (ROOT / "runtime" / "Makefile").is_file():
        return ROOT / "runtime"
    return PACKAGE / "_lib" / "runtime"


_ERRORS = {value: name for name, value in DEFINES.items() if name.startswith("N3_ERR_")}


_WHERE = {DEFINES[name]: words for name, words in {    # what a call checked when it refused (arithmetic.md, 16h, 16i)
    "N3_AT_CALL": "the call", "N3_AT_HEAD": "the bundle's head", "N3_AT_DEVICE": "its DEVICE section",
    "N3_AT_PART": "part {part}", "N3_AT_WIRING": "the reader an output or a feedback source names",
    "N3_AT_HEALTH": "health's settings", "N3_AT_MEMORY": "the memory laid out",
    "N3_AT_SEAL": "its seal: it did not arrive whole", "N3_AT_VERSION": "its version",
    "N3_AT_FINGERPRINT": "its fingerprint: another bundle's", "N3_AT_SHAPE": "its scope, length, readers or nodes",
    "N3_AT_READER": "the reader of part {part}", "N3_AT_DAYS": "its days"}.items()}


class N3Error(ValueError):
    """A call the runtime refused, with nothing changed; .code is its N3_ERR_*, .where what it checked, when the call
    says (arithmetic.md, 16h and 16i)."""
    def __init__(self, code, call, where=None):
        self.code, self.where = code, where
        super().__init__(f"{call}: {_ERRORS.get(code, code)}" + (f", at {where}" if where else ""))


def _check(code, call):
    if code < 0:
        raise N3Error(code, call)
    return code


def _refusal():
    """A refusal record, sized as this binding reads it (n3_refusal_t)."""
    return ffi.new("n3_refusal_t *", {"refusal_bytes": ffi.sizeof("n3_refusal_t")})


def _check_refused(code, call, refusal):
    """As _check, the error saying what the call checked when it refused and the byte where that starts."""
    if code < 0:
        what = _WHERE.get(refusal.at, f"check {refusal.at}").format(part=refusal.part)
        raise N3Error(code, call, f"{what} (byte {refusal.offset})")
    return code


# --- the binding checked against the compiler ---------------------------------------------------------------------

def layout_probes():
    """(struct type, field or None for its size) for every struct the header declares."""
    types = re.findall(r"\}\s*(n3_\w+_t)\s*;", _API)
    return [(t, None) for t in types] + [(t, name) for t in types for name, _ in ffi.typeof(t).fields]


def layout_expression(type_name, field):
    return f"sizeof({type_name})" if field is None else f"offsetof({type_name}, {field})"


def layout_value(type_name, field):
    return ffi.sizeof(type_name) if field is None else ffi.offsetof(type_name, field)


def include_flags():
    """What a C compiler needs to read n3.h as the library was built: its folders, and no strict aliasing (n3 lays
    its state over memory it is given). From a checkout, the checkout's headers; installed, the copies the install
    built into the package (`n3/_lib/include`: n3.h, n3_plugins.h, n3_reward.h and n3_port.h), so a project's own
    C plug-in builds against an installed n3 with no checkout. With neither, the folder the library was loaded from."""
    if PACKAGE.parent.name == "python" and (ROOT / "runtime" / "Makefile").is_file():
        folders = [ROOT / "runtime" / name for name in ("n3/include", "n3_plugins", "n3_reward")]
    elif (PACKAGE / "_lib" / "include").is_dir():
        folders = [PACKAGE / "_lib" / "include"]
    else:
        folders = [LIB_DIR]
    return [f"-I{folder}" for folder in folders] + ["-fno-strict-aliasing"]


# --- buffers ----------------------------------------------------------------------------------------------------

class _Bundle:
    """A bundle's bytes at a 4-byte aligned address (n3.h), kept alive while what was opened from it points into it."""
    def __init__(self, data):
        self.words = ffi.new("uint32_t[]", max(1, (len(data) + 3) // 4))
        ffi.memmove(self.words, data, len(data))
        self.data, self.length = ffi.cast("const uint8_t *", self.words), len(data)


class _Messages:
    def __init__(self, messages):
        self.buffers = [ffi.from_buffer("uint8_t[]", bytes(m)) for m in messages]
        self.pointers = ffi.new("const uint8_t *[]", self.buffers or [ffi.NULL])
        self.lengths = ffi.new("size_t[]", [len(b) for b in self.buffers] or [0])
        self.count = len(self.buffers)


def _words(n):
    """Zeroed memory of at least n bytes, aligned to 8 (n3.h): what a shape over caller memory is given."""
    return ffi.new("uint64_t[]", max(1, (n + 7) // 8))


def _span(words):
    """(pointer, bytes) of memory from _words, as n3.h's start functions take it."""
    return ffi.cast("void *", words), ffi.sizeof(words)


def _bytes(array, n):
    return bytes(ffi.buffer(array, n))


def _ids(senders, bits):
    return {s for k, s in enumerate(senders) if bits >> k & 1}


def _bit_ids(data, senders):
    """The sender ids whose bit is set in the muted bytes (a bit per sender, by bundle position)."""
    return {s for k, s in enumerate(senders) if len(data) > (k >> 3) and data[k >> 3] >> (k & 7) & 1}


