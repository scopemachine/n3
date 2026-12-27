"""front.md: what n³ holds a front to, whatever it runs. The fronts here are small graphs of n³'s operations whose units are
known by hand; what a core adds to them is test_core.py's."""
import hashlib
import json

import numpy as np
import pytest

from n3e import ops
from n3e.conformance import check_vectors
from n3e.front import (Declarations, FrontPort, Unsupported, make_front, open_front, run_front, start_front, step_front,
                      write_vectors)
from n3e.graph import GRAPH


def twice_and_sum(h=2, w=3):
    """Every input byte doubled, then the sum of them all."""
    return ops.front(lambda x: {"twice": ops.scale(x, 1), "sum": ops.sum_space(x)}, (h, w, 1))[0]


def now_and_before():
    """The input, and the input one step before: it keeps a state."""
    return ops.front(lambda x: {"now": ops.scale(x, 0), "before": ops.delay(x)}, (2, 3, 1))[0]


def images(n, h=2, w=3, seed=0):
    return np.random.default_rng(seed).integers(0, 256, (n, h, w)).astype(np.uint8)


def test_a_front_declares_what_it_takes_and_gives():
    f = twice_and_sum()
    assert (f.runs.name, f.runs.version) == ("graph", 2)
    assert f.declared.input_shape == (2, 3, 1) and f.declared.state_bytes == 0
    assert f.declared.ports == (FrontPort(1, 6, 510), FrontPort(2, 1, 6 * 255))
    assert f.digest == hashlib.sha256(f.blob).digest()                       # its identity, with what it runs


def test_a_front_made_here_is_the_one_its_name_version_and_blob_open():
    made = twice_and_sum()
    opened = open_front("graph", 2, made.blob)
    assert opened == made == make_front(GRAPH, made.params) and hash(opened) == hash(made)
    assert opened != twice_and_sum(3, 3) and isinstance(opened.declared, Declarations)


def test_a_front_that_runs_what_is_not_here_is_unsupported_not_damaged():
    with pytest.raises(Unsupported, match="nobody 1.*core built here"):
        open_front("nobody", 1, b"")
    with pytest.raises(Unsupported):
        open_front("graph", 3, twice_and_sum().blob)
    assert issubclass(Unsupported, ValueError)


def test_a_blob_it_refuses_is_damaged():
    with pytest.raises(ValueError, match="graph 2 refuses its blob") as refused:
        open_front("graph", 2, twice_and_sum().blob[:-4])
    assert not isinstance(refused.value, Unsupported)


def test_a_front_gives_every_port_in_declared_order():
    x = images(4)
    twice, total = run_front(twice_and_sum(), x)
    assert twice.dtype == total.dtype == np.int32
    assert np.array_equal(twice, 2 * x.reshape(4, 6).astype(int)) and total.ravel().tolist() == x.sum((1, 2)).tolist()


def test_inputs_are_unsigned_bytes_of_the_declared_shape():
    f = twice_and_sum()
    assert np.array_equal(run_front(f, images(2)[..., None])[0], run_front(f, images(2))[0])   # (n, h, w, 1) too
    with pytest.raises(ValueError, match="bytes"):
        run_front(f, images(2).astype(np.int16))
    with pytest.raises(ValueError, match="shape"):
        run_front(f, images(2, h=3))


# --- its vectors (front.md, 5) ------------------------------------------------------------------------------------

def test_vectors_check_a_front_case_by_case(tmp_path):
    write_vectors(tmp_path, {"small": (twice_and_sum(), images(5)), "wide": (twice_and_sum(3, 4), images(3, h=3, w=4, seed=1))})
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["runs"] == {"name": "graph", "version": 2}
    assert [c["name"] for c in manifest["cases"]] == ["small", "wide"]
    units = tmp_path / manifest["cases"][0]["units"]
    assert units.stat().st_size == 5 * 7 * 4                                     # int32 per unit, ports together
    assert check_vectors(tmp_path) == []
    data = bytearray(units.read_bytes())
    data[4] ^= 1
    units.write_bytes(bytes(data))
    assert check_vectors(tmp_path) == ["small"]


@pytest.mark.parametrize("name", ["", "a b", "über", "x" * 25, "a_b"])
def test_a_name_is_1_to_24_ascii_letters_digits_or_dashes(tmp_path, name):
    with pytest.raises(ValueError, match="name"):
        write_vectors(tmp_path, {name: (twice_and_sum(), images(1))})


# --- a front that keeps a state (front.md, 6) ----------------------------------------------------------------------

def test_a_front_with_no_state_has_an_empty_one_that_never_changes():
    f = twice_and_sum()
    assert start_front(f) == b""
    units, state = step_front(f, images(2), b"")
    assert state == b"" and np.array_equal(units[0], run_front(f, images(2))[0])


def test_a_stateful_front_runs_its_inputs_in_order_from_the_state_it_is_given():
    f, x = now_and_before(), images(5)
    first, state = step_front(f, x[:3], start_front(f))
    second, state = step_front(f, x[3:], state)
    before = np.vstack([first[1], second[1]])
    assert np.array_equal(before[1:], x.reshape(5, 6)[:-1])                      # carried across the two calls
    assert len(state) == f.declared.state_bytes > 0
    fresh = run_front(f, x[3:])[1]                                               # run_front starts fresh
    assert np.array_equal(fresh[1:], second[1][1:]) and not np.array_equal(fresh[0], second[1][0])


def test_a_state_of_another_size_than_declared_is_refused():
    f = now_and_before()
    with pytest.raises(ValueError, match="state"):
        step_front(f, images(1), bytes(f.declared.state_bytes + 4))
