"""front.md: the contract between n³ and a front plug-in, as the Python runtime holds it."""
import hashlib
import json

import numpy as np
import pytest

from n3 import front
from n3.front import (Declarations, FrontError, FrontPort, Unsupported, check_vectors, make_front, open_front,
                      port_units, register, run_front, start_front, step_front, write_vectors)


class Echo:
    """A plug-in small enough to read: blob = (height, width, largest); one port, each input byte capped."""
    name, version = "echo", 1

    def read(self, blob):
        if len(blob) != 3 or 0 in blob:
            raise ValueError("echo: a blob is three non-zero bytes")
        return tuple(blob)

    def write(self, params):
        return bytes(params)

    def declare(self, params):
        h, w, top = params
        return Declarations((h, w, 1), (FrontPort(1, h * w, top),), scratch_bytes=0, cost=h * w)

    def step(self, params, x_u8):
        return (np.minimum(x_u8.reshape(len(x_u8), -1), params[2]).astype(np.int32),)


class Split(Echo):
    """Two ports: the first row, then the rest."""
    name = "split"

    def declare(self, params):
        h, w, top = params
        return Declarations((h, w, 1), (FrontPort(1, w, top), FrontPort(2, (h - 1) * w, top)), 0, 0)

    def step(self, params, x_u8):
        flat = Echo.step(self, params, x_u8)[0]
        return flat[:, :params[1]], flat[:, params[1]:]


class Liar(Echo):
    """Gives a unit one above what it declares."""
    name = "liar"

    def step(self, params, x_u8):
        return (Echo.step(self, params, x_u8)[0] + 1,)


class Tally(Echo):
    """Keeps a state: a running count of steps (one byte), given as a unit beside the capped input."""
    name = "tally"

    def declare(self, params):
        h, w, top = params
        return Declarations((h, w, 1), (FrontPort(1, h * w, top), FrontPort(2, 1, 255)), 0, 0, state_bytes=1)

    def start(self, params):
        return bytes(1)

    def step(self, params, x_u8, state):
        counts = (state[0] + np.arange(1, len(x_u8) + 1)) % 256
        return (Echo.step(self, params, x_u8)[0], counts[:, None].astype(np.int32)), bytes([int(counts[-1])])


class Forgetful(Tally):
    """Gives back a state of the wrong size."""
    name = "forgetful"

    def step(self, params, x_u8, state):
        return Tally.step(self, params, x_u8, state)[0], bytes(2)


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(front, "_registry", dict(front._registry))
    for plugin in (Echo(), Split(), Liar(), Tally(), Forgetful()):
        register(plugin)


def images(n, h=2, w=3, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (n, h, w)).astype(np.uint8)


def test_a_registered_plugin_opens_its_blob_and_declares_for_it():
    f = open_front("echo", 1, bytes([2, 3, 200]))
    assert (f.plugin.name, f.plugin.version, f.blob) == ("echo", 1, bytes([2, 3, 200]))
    assert f.declared == Declarations((2, 3, 1), (FrontPort(1, 6, 200),), 0, 6)
    assert f.digest == hashlib.sha256(bytes([2, 3, 200])).digest()          # its identity, with name and version


def test_a_plugin_that_is_not_registered_is_unsupported_not_damaged():
    with pytest.raises(Unsupported, match="nobody"):
        open_front("nobody", 1, b"")
    with pytest.raises(Unsupported, match="echo"):
        open_front("echo", 2, bytes([2, 3, 200]))                 # registered, but not this version
    assert issubclass(Unsupported, ValueError)


def test_a_blob_the_plugin_refuses_is_damaged():
    with pytest.raises(ValueError, match="echo"):
        open_front("echo", 1, bytes([2, 0, 200]))


@pytest.mark.parametrize("name", ["", "a b", "über", "x" * 25, "a_b"])
def test_a_name_is_1_to_24_ascii_letters_digits_or_dashes(name):
    bad = type("Bad", (Echo,), {"name": name})()
    with pytest.raises(ValueError, match="name"):
        register(bad)


def test_a_version_is_a_uint16_and_a_taken_name_and_version_is_refused():
    with pytest.raises(ValueError, match="version"):
        register(type("Big", (Echo,), {"name": "big", "version": 65536})())
    register(type("Fine", (Echo,), {"name": "x" * 24, "version": 65535})())
    with pytest.raises(ValueError, match="registered"):
        register(Echo())                                          # another object under echo 1
    register(front._registry[("echo", 1)])                        # the same one again changes nothing


@pytest.mark.parametrize("declared", [
    Declarations((0, 3, 1), (FrontPort(1, 6, 9),), 0, 0),        # an input side of 0
    Declarations((2, 256, 1), (FrontPort(1, 6, 9),), 0, 0),      # beyond 255
    Declarations((2, 3, 1), (), 0, 0),                           # no port
    Declarations((2, 3, 1), (FrontPort(2, 3, 9), FrontPort(1, 3, 9)), 0, 0),   # not in ascending id
    Declarations((2, 3, 1), (FrontPort(1, 3, 9), FrontPort(1, 3, 9)), 0, 0),   # an id twice
    Declarations((2, 3, 1), (FrontPort(0, 6, 9),), 0, 0),        # 0 is not a port id
    Declarations((2, 3, 1), (FrontPort(255, 6, 9),), 0, 0),      # nor 255, which marks an extension
    Declarations((2, 3, 1), (FrontPort(1, 0, 9),), 0, 0),        # no units
    Declarations((2, 3, 1), (FrontPort(1, 65536, 9),), 0, 0),    # more than a uint16
    Declarations((2, 3, 1), (FrontPort(1, 6, 0),), 0, 0),        # largest value 0
    Declarations((2, 3, 1), (FrontPort(1, 6, 2 ** 31),), 0, 0),  # beyond int32
    Declarations((2, 3, 1), (FrontPort(1, 6, 9),), -1, 0),       # negative scratch
    Declarations((2, 3, 1), (FrontPort(1, 6, 9),), 0, 2 ** 32),  # cost beyond a uint32
    Declarations((2, 3, 1), (FrontPort(1, 6, 9),), 0, 0, state_bytes=2 ** 32),   # state beyond a uint32
])
def test_declarations_outside_the_contract_are_refused(declared):
    odd = type("Odd", (Echo,), {"name": "odd", "declare": lambda self, params: declared})()
    register(odd)
    with pytest.raises(ValueError, match="odd"):
        open_front("odd", 1, bytes([2, 3, 9]))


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


def test_a_port_with_other_units_than_declared_is_an_error():
    short = type("Short", (Echo,), {"name": "short",
                                    "step": lambda self, params, x: (Echo.step(self, params, x)[0][:, 1:],)})()
    register(short)
    with pytest.raises(FrontError, match="units"):
        run_front(open_front("short", 1, bytes([2, 3, 9])), images(1))


def test_port_units_picks_a_port_by_id_and_0_means_the_first():
    f = open_front("split", 1, bytes([2, 3, 255]))
    units = run_front(f, images(3))
    assert port_units(f, units, 0) is units[0] and port_units(f, units, 1) is units[0]
    assert port_units(f, units, 2) is units[1]
    with pytest.raises(ValueError, match="port"):
        port_units(f, units, 7)


def test_a_front_made_from_parameters_is_the_one_its_blob_opens():
    plugin = front._registry[("echo", 1)]
    made = make_front(plugin, (2, 3, 7))
    assert made == open_front("echo", 1, bytes([2, 3, 7]))
    with pytest.raises(Unsupported):
        make_front(type("Stray", (Echo,), {"name": "stray"})(), (2, 3, 7))     # only a registered plug-in runs


def test_vectors_check_a_plugin_case_by_case(tmp_path):
    cases = {"capped": (open_front("split", 1, bytes([2, 3, 100])), images(5)),
             "wide": (open_front("split", 1, bytes([3, 4, 255])), images(3, h=3, w=4, seed=1))}
    write_vectors(tmp_path, cases)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["plugin"] == {"name": "split", "version": 1}
    assert [c["name"] for c in manifest["cases"]] == ["capped", "wide"]
    units = tmp_path / manifest["cases"][0]["units"]
    assert units.stat().st_size == 5 * 6 * 4                                     # int32 per unit, ports together
    check_vectors(tmp_path)
    data = bytearray(units.read_bytes())
    data[4] ^= 1
    units.write_bytes(bytes(data))
    with pytest.raises(ValueError, match="capped"):
        check_vectors(tmp_path)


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


def test_run_front_starts_a_stateful_front_fresh():
    tally = open_front("tally", 1, bytes([2, 3, 9]))
    assert run_front(tally, images(3))[1].ravel().tolist() == [1, 2, 3]


def test_a_state_of_another_size_than_declared_is_an_error():
    forgetful = open_front("forgetful", 1, bytes([2, 3, 9]))
    with pytest.raises(FrontError, match="state"):
        step_front(forgetful, images(1), start_front(forgetful))
    tally = open_front("tally", 1, bytes([2, 3, 9]))
    with pytest.raises(ValueError, match="state"):
        step_front(tally, images(1), bytes(3))

