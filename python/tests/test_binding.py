"""The binding under n3.runtime: n3._native declares n3.h to cffi, so it is checked against what the
compiler makes of that header, and n3.runtime is then checked against the golden vectors."""
import json
import shutil
import subprocess
import weakref
from pathlib import Path

import numpy as np
import pytest

from n3 import _native, runtime
from n3.conformance import check_vectors

COMMITTED = Path(__file__).resolve().parents[2] / "spec" / "vectors"
SETS = sorted(p.parent.name for p in COMMITTED.glob("*/manifest.json"))


def test_every_struct_has_the_compilers_size_and_field_offsets(tmp_path):
    """cffi lays the structs out from the declarations alone: each size and offset must be gcc's."""
    probes = _native.layout_probes()
    assert {"n3_node_t", "n3_node_state_t", "n3_reader_state_t", "n3_natural_t", "n3_health_t"} <= {t for t, _ in probes}
    program = tmp_path / "layout.c"
    program.write_text('#include <stddef.h>\n#include <stdio.h>\n#include "n3.h"\n#include "n3_core.h"\n'
                       '#include "n3_plugins.h"\n#include "n3_reward.h"\nint main(void) {\n'
                       + "".join(f'    printf("%zu\\n", (size_t)({_native.layout_expression(t, f)}));\n' for t, f in probes)
                       + "    return 0;\n}\n")
    binary = tmp_path / "layout"
    subprocess.run(["gcc", "-std=c99", *_native.include_flags(), "-o", str(binary), str(program)], check=True)
    compiled = [int(line) for line in subprocess.run([str(binary)], capture_output=True, text=True, check=True).stdout.split()]
    assert compiled == [_native.layout_value(t, f) for t, f in probes]


def test_the_constants_are_the_headers():
    assert (runtime.N3_OK, runtime.N3_ERR_BUNDLE, runtime.N3_MAX_HOSTED, runtime.N3_CARD_BYTES) == (0, -1, 253, 16)
    assert runtime.N3_NATURAL_FEATURES == 128 and runtime.N3_ACT_FEATURES == 256


@pytest.mark.parametrize("name", SETS)
def test_every_committed_set_holds_on_the_runtime(name):
    """Every set, n³'s and the plug-ins' own, through the harness the reference goes through."""
    assert check_vectors(COMMITTED / name, runtime=runtime.RUNTIME) == []


def test_a_slices_round_memory_lives_while_the_round_hears(monkeypatch):
    """n3_round_t keeps pointers into the memory n3_receiver_begin is given: freed early, hear writes into free heap."""
    given = []
    allocate = runtime._words

    def tracked(n):
        memory = allocate(n)
        given.append(weakref.ref(memory))
        return memory

    monkeypatch.setattr(runtime, "_words", tracked)
    folder = COMMITTED / "slice_v1"
    path = runtime.Slice((folder / "node.n3b").read_bytes(), (folder / "receiver.n3b").read_bytes())
    alive = []

    def heard():
        alive.append(given[-1]() is not None)
        yield from ()

    path.decide(heard())
    assert alive == [True]


def test_a_plugin_the_c_runtime_does_not_offer_is_refused_as_unsupported():
    blob = (COMMITTED / "leaky_bank_v1" / "probe.blob").read_bytes()
    with pytest.raises(runtime.N3Error) as refused:
        runtime.Front("graph", 1, blob)
    assert refused.value.code == runtime.N3_ERR_UNSUPPORTED
    assert [p.units for p in runtime.Front("graph", 2, blob).ports] == [1, 14, 2]


def test_a_damaged_plugin_case_is_named_on_the_runtime(tmp_path):
    shutil.copytree(COMMITTED / "leaky_bank_v1", tmp_path / "set")
    units = tmp_path / "set" / "two-means.units.bin"
    data = bytearray(units.read_bytes())
    data[8] ^= 1
    units.write_bytes(bytes(data))
    assert check_vectors(tmp_path / "set", runtime=runtime.RUNTIME) == ["two-means"]


def test_a_damaged_bundle_is_refused_with_the_runtimes_own_error():
    data = bytearray((COMMITTED / "node_v1" / "node.n3b").read_bytes())
    data[0] ^= 0xFF
    with pytest.raises(runtime.N3Error) as refused:
        runtime.Node(bytes(data))
    assert refused.value.code == runtime.N3_ERR_BUNDLE


def test_a_device_block_that_does_not_fit_is_refused_before_anything_is_written():
    """The C call under runtime.DeviceLoop takes the block its caller gives (deployment.md, "A device's block")."""
    ffi, lib = _native.ffi, _native.lib
    data = (COMMITTED / "device_v1" / "device.n3b").read_bytes()
    bundle = ffi.new("uint32_t[]", (len(data) + 3) // 4)
    ffi.memmove(bundle, data, len(data))
    data_ptr, needs, device = ffi.cast("uint8_t *", bundle), ffi.new("size_t *"), ffi.new("n3_device_t **")
    assert lib.n3_device_needs(data_ptr, len(data), _native.offered(), needs, ffi.NULL) == runtime.N3_OK
    block = ffi.new("uint64_t[]", needs[0] // 8 + 1)
    ffi.memmove(block, b"\xa5" * ffi.sizeof(block), ffi.sizeof(block))
    assert (lib.n3_device_open(block, needs[0] - 8, data_ptr, len(data), _native.offered(), device, ffi.NULL)
            == runtime.N3_ERR_BUFFER)
    misaligned = ffi.cast("uint8_t *", block) + 4
    assert (lib.n3_device_open(misaligned, needs[0], data_ptr, len(data), _native.offered(), device, ffi.NULL)
            == runtime.N3_ERR_ARGUMENT)
    assert set(bytes(ffi.buffer(block))) == {0xA5} and device[0] == ffi.NULL
    assert (lib.n3_device_open(block, needs[0], data_ptr, len(data), _native.offered(), device, ffi.NULL)
            == runtime.N3_OK)


def test_a_wrong_frame_is_refused_before_anything_changes():
    node = runtime.Node((COMMITTED / "node_v1" / "node.n3b").read_bytes())
    device = runtime.Device(40, nodes=[node])
    with pytest.raises(ValueError, match="bytes"):
        device.step({node.sender_id: np.zeros(3, np.uint8)})
    assert device.step({node.sender_id: np.zeros((14, 14), np.uint8)}).nodes[node.sender_id].sent == runtime.SENT_PORTS


def test_a_reader_on_the_runtime_hears_and_is_muted_by_sender_id():
    reader = runtime.Reader((COMMITTED / "resolver_v1" / "resolver.n3b").read_bytes())
    heard = sorted(reader.senders)
    assert heard and all(reader.hears(s) for s in heard) and not reader.hears(250)
    reader.mute(heard[0])
    assert reader.muted == {heard[0]}
    reader.unmute(heard[0])
    assert reader.muted == set()
    with pytest.raises(runtime.N3Error):
        reader.mute(250)


def test_a_node_tick_in_three_calls_is_the_tick_in_one():
    """sense, listen, finish: what a device of several nodes needs, the same reports as step's, refused out of order."""
    data = (COMMITTED / "node_v1" / "node.n3b").read_bytes()
    inputs = np.frombuffer((COMMITTED / "node_v1" / "inputs.bin").read_bytes(), np.uint8).reshape(-1, 14, 14)
    whole, phased = runtime.Node(data), runtime.Node(data)
    with pytest.raises(runtime.N3Error) as refused:
        phased.listen()
    assert refused.value.code == runtime.N3_ERR_STATE
    for x in inputs[:30]:
        out = phased.sense(x)
        with pytest.raises(runtime.N3Error):
            phased.sense(x)
        phased.listen()
        report, expected = phased.finish(), whole.step(x)
        assert report == expected and out == expected.out
