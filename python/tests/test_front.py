"""front.md: the contract between n³ and a front plug-in. A plug-in's rule is C, which the runtime offers; its Python
part reads and writes its blob. The plug-ins here are written as an outside one would be (tests/outside/n3_echo.c),
built into a library of their own and offered to the C runtime beside n³'s."""
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from n3 import _native, front, runtime
from n3.conformance import check_vectors
from n3.front import (Declarations, FrontError, FrontPort, Unsupported, make_front, open_front, port_units,
                      register, run_front, start_front, step_front, write_vectors)

OUTSIDE = Path(__file__).resolve().parent / "outside" / "n3_echo.c"
SYMBOLS = ("n3_echo_plugin", "n3_split_plugin", "n3_liar_plugin", "n3_tally_plugin")


class Echo:
    """The Python part of the plug-in: blob = (height, width, largest)."""
    name, version = "echo", 1

    def read(self, blob):
        if len(blob) != 3 or 0 in blob:
            raise ValueError("echo: a blob is three non-zero bytes")
        return tuple(blob)

    def write(self, params):
        return bytes(params)


def part(name, version=1):
    return type(name.title(), (Echo,), {"name": name, "version": version})()


@pytest.fixture(scope="module", autouse=True)
def outside(tmp_path_factory):
    """The outside plug-ins' library, built against n3.h alone and offered to the runtime."""
    library = tmp_path_factory.mktemp("outside") / "libn3_echo.so"
    subprocess.run(["gcc", "-std=c99", "-shared", "-fPIC", *_native.include_flags(), "-o", str(library),
                    str(OUTSIDE)], check=True)
    runtime.offer(library, *SYMBOLS)


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(front, "_registry", dict(front._registry))
    for name in ("echo", "split", "liar", "tally"):
        register(part(name))


def images(n, h=2, w=3, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (n, h, w)).astype(np.uint8)


def test_a_registered_plugin_opens_its_blob_and_declares_as_its_c_does():
    f = open_front("echo", 1, bytes([2, 3, 200]))
    assert (f.plugin.name, f.plugin.version, f.blob, f.params) == ("echo", 1, bytes([2, 3, 200]), (2, 3, 200))
    assert f.declared == Declarations((2, 3, 1), (FrontPort(1, 6, 200),), 0, 6)
    assert f.digest == hashlib.sha256(bytes([2, 3, 200])).digest()          # its identity, with name and version


def test_a_plugin_not_registered_or_not_offered_is_unsupported_not_damaged():
    with pytest.raises(Unsupported, match="nobody"):
        open_front("nobody", 1, b"")
    register(part("echo", 2))                                                # a Python part with no C behind it
    with pytest.raises(Unsupported, match="offered"):
        open_front("echo", 2, bytes([2, 3, 200]))
    assert issubclass(Unsupported, ValueError)


def test_a_blob_either_part_refuses_is_damaged():
    with pytest.raises(ValueError, match="echo"):
        open_front("echo", 1, bytes([2, 0, 200]))                            # its Python part refuses it
    with pytest.raises(ValueError, match="split"):
        open_front("split", 1, bytes([1, 3, 200]))                           # its C does: one row cannot split


@pytest.mark.parametrize("name", ["", "a b", "über", "x" * 25, "a_b"])
def test_a_name_is_1_to_24_ascii_letters_digits_or_dashes(name):
    with pytest.raises(ValueError, match="name"):
        register(part(name) if name else type("Bad", (Echo,), {"name": ""})())


def test_a_version_is_a_uint16_and_a_taken_name_and_version_is_refused():
    with pytest.raises(ValueError, match="version"):
        register(part("big", 65536))
    register(part("x" * 24, 65535))
    with pytest.raises(ValueError, match="registered"):
        register(part("echo"))                                               # another object under echo 1
    register(front._registry[("echo", 1)])                                   # the same one again changes nothing


def test_a_front_gives_every_port_in_declared_order():
    f, x = open_front("split", 1, bytes([2, 3, 255])), images(4)
    first, rest = run_front(f, x)
    assert first.dtype == rest.dtype == np.int32
    assert np.array_equal(first, x[:, 0]) and np.array_equal(rest, x[:, 1])


def test_inputs_are_unsigned_bytes_of_the_declared_shape():
    f = open_front("echo", 1, bytes([2, 3, 255]))
    assert np.array_equal(run_front(f, images(2)[..., None])[0], run_front(f, images(2))[0])   # (n, h, w, 1) too
    with pytest.raises(ValueError, match="bytes"):
        run_front(f, images(2).astype(np.int16))
    with pytest.raises(ValueError, match="shape"):
        run_front(f, images(2, h=3))


def test_a_unit_outside_its_declared_range_is_an_error_not_a_crash():
    f = open_front("liar", 1, bytes([2, 3, 200]))
    run_front(f, np.zeros((1, 2, 3), np.uint8))                                  # 1 is within 0..200
    with pytest.raises(FrontError, match="liar"):
        run_front(f, np.full((1, 2, 3), 200, np.uint8))                          # 201 is not
    assert issubclass(FrontError, ValueError)


def test_port_units_picks_a_port_by_id_and_0_means_the_first():
    f = open_front("split", 1, bytes([2, 3, 255]))
    units = run_front(f, images(3))
    assert port_units(f, units, 0) is units[0] and port_units(f, units, 1) is units[0]
    assert port_units(f, units, 2) is units[1]
    with pytest.raises(ValueError, match="port"):
        port_units(f, units, 7)


def test_a_front_made_from_parameters_is_the_one_its_blob_opens():
    made = make_front(front._registry[("echo", 1)], (2, 3, 7))
    assert made == open_front("echo", 1, bytes([2, 3, 7]))
    with pytest.raises(Unsupported):
        make_front(part("stray"), (2, 3, 7))                                     # only a registered plug-in runs


def test_vectors_check_a_plugin_case_by_case(tmp_path):
    cases = {"capped": (open_front("split", 1, bytes([2, 3, 100])), images(5)),
             "wide": (open_front("split", 1, bytes([3, 4, 255])), images(3, h=3, w=4, seed=1))}
    write_vectors(tmp_path, cases)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["plugin"] == {"name": "split", "version": 1}
    assert [c["name"] for c in manifest["cases"]] == ["capped", "wide"]
    units = tmp_path / manifest["cases"][0]["units"]
    assert units.stat().st_size == 5 * 6 * 4                                     # int32 per unit, ports together
    assert check_vectors(tmp_path) == []
    data = bytearray(units.read_bytes())
    data[4] ^= 1
    units.write_bytes(bytes(data))
    assert check_vectors(tmp_path) == ["capped"]


def test_one_directory_holds_one_plugins_vectors(tmp_path):
    with pytest.raises(ValueError, match="one plug-in"):
        write_vectors(tmp_path, {"a": (open_front("echo", 1, bytes([2, 3, 9])), images(1)),
                                 "b": (open_front("split", 1, bytes([2, 3, 9])), images(1))})


# --- a front that keeps a state (front.md, 6) ----------------------------------------------------------------------

def test_a_front_with_no_state_has_an_empty_one_that_never_changes():
    echo = open_front("echo", 1, bytes([2, 3, 9]))
    assert start_front(echo) == b""
    units, state = step_front(echo, images(2), b"")
    assert state == b"" and np.array_equal(units[0], run_front(echo, images(2))[0])


def test_a_stateful_front_runs_its_inputs_in_order_from_the_state_it_is_given():
    tally = open_front("tally", 1, bytes([2, 3, 9]))
    assert tally.declared.state_bytes == 1 and start_front(tally) == bytes(1)
    first, state = step_front(tally, images(3), start_front(tally))
    second, state = step_front(tally, images(2, seed=1), state)
    assert first[1].ravel().tolist() == [1, 2, 3] and second[1].ravel().tolist() == [4, 5] and state == bytes([5])
    assert run_front(tally, images(3))[1].ravel().tolist() == [1, 2, 3]          # run_front starts fresh


def test_a_state_of_another_size_than_declared_is_refused():
    tally = open_front("tally", 1, bytes([2, 3, 9]))
    with pytest.raises(ValueError, match="state"):
        step_front(tally, images(1), bytes(3))
