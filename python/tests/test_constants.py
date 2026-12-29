"""The constants the spec gives and both implementations write down: each C #define equals its Python twin. The golden
vectors catch a drifted constant only where a set exercises it; bounds and limits mostly are not, so they are read
here. Add a pair whenever a rule's constant is written in both runtimes."""
import re
from pathlib import Path

import pytest

from n3e import conformance, deployment, reader

C = Path(__file__).resolve().parents[2] / "runtime"

# (C file, C name, Python value)
PAIRS = [
    ("n3/src/n3_reader.c", "STEP_FULL", reader.STEP_FULL),
    ("n3/src/n3_reader.c", "SHIFT_MAX", reader.SHIFT_MAX),
    ("n3/src/n3_acting.c", "TRACE", reader.TRACE_KEPT),
    ("n3/include/n3.h", "N3_HEALTH_FLAGGED", conformance.FLAGGED),
    ("n3/include/n3.h", "N3_HEALTH_DAMAGED", conformance.DAMAGED),
    ("n3/include/n3.h", "N3_HEALTH_MUTED", conformance.MUTED),
    ("n3/include/n3.h", "N3_HEALTH_NAMED", conformance.NAMED),
    ("n3/include/n3.h", "N3_HEALTH_MUTED_TONIGHT", conformance.MUTED_TONIGHT),
    ("n3/include/n3.h", "N3_HEALTH_UNMUTED_TONIGHT", conformance.UNMUTED_TONIGHT),
    ("n3/include/n3.h", "N3_LEARN_STEPS", reader.STEPS),
    ("n3/include/n3.h", "N3_LEARN_EXAMPLES", reader.EXAMPLES),
    ("n3/include/n3.h", "N3_OUTCOME_MAX", deployment.UNITS_MAX),
]

_DEFINE = re.compile(r"^#define\s+(\w+)\s+(.+?)\s*(?:/\*.*)?$")
_NUMBER = re.compile(r"\b(0x[0-9a-fA-F]+|\d+)(?:[uU]?[lL]{0,2}|[lL]{1,2}[uU]?)\b")
_ARITHMETIC = re.compile(r"[0-9a-fA-Fx()<>*+\- ]+")


def c_value(path, name):
    """A #define's value: a number, or numbers joined by + - * << and parentheses (its integer suffixes dropped)."""
    for line in (C / path).read_text().splitlines():
        match = _DEFINE.match(line)
        if match and match.group(1) == name:
            expression = _NUMBER.sub(r"\1", match.group(2))
            if not _ARITHMETIC.fullmatch(expression):
                raise ValueError(f"{path}: {name} is not plain arithmetic: {match.group(2)}")
            return eval(expression, {"__builtins__": {}})                        # digits and operators only
    raise LookupError(f"{path} defines no {name}")


@pytest.mark.parametrize("path, name, value", PAIRS, ids=[f"{p.split('/')[-1]}:{n}" for p, n, _ in PAIRS])
def test_each_constant_is_the_same_in_c_and_python(path, name, value):
    assert c_value(path, name) == value


def test_the_reader_of_c_defines_knows_suffixes_and_shifts():
    assert _NUMBER.sub(r"\1", "(1LL << 25) 2147483647u 0x6E33A7B5u") == "(1 << 25) 2147483647 0x6E33A7B5"
