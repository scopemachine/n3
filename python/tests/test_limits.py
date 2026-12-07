"""A device's limits (deployment.md, "A device's limits"): what its bundle needs, the header a firmware compiles n³
with, and the memory n³ takes at those limits."""
import re
from dataclasses import replace
from pathlib import Path

import pytest

from n3 import limits
from n3._native import C, ffi
from n3.bundle import read_device_bundle

ROOT = Path(__file__).resolve().parents[2]
DEVICE = (ROOT / "spec" / "vectors" / "device_v1" / "device.n3b").read_bytes()
HOST = limits.Limits(nodes=C.N3_DEVICE_MAX_NODES, readers=C.N3_DEVICE_MAX_READERS, natural=C.N3_DEVICE_MAX_NATURAL,
                     scratch=C.N3_DEVICE_SCRATCH, health=C.N3_MAX_HEALTH_NODES, commissioning=C.N3_MAX_COMMISSIONING,
                     names=C.N3_DEVICE_MAX_NAMES, acting=C.N3_DEVICE_MAX_ACTING)


def test_a_devices_limits_are_what_its_bundle_holds():
    got, bundle = limits.of(DEVICE), read_device_bundle(DEVICE)
    nodes = sum(p.kind == "node" for p in bundle.parts)
    readers = sum(p.kind == "reader" for p in bundle.parts)
    assert (got.nodes, got.readers) == (nodes, readers)
    assert got.names == max(len(bundle.inputs), len(bundle.outputs), len(bundle.feedback))
    assert got.commissioning == bundle.commissioning_nights and got.health == (nodes if got.commissioning else 0)
    assert 0 < got.natural <= readers and got.scratch > 0


def test_the_header_defines_every_limit_once_and_at_least_one():
    text = limits.Limits(nodes=3, readers=2, natural=0, scratch=512, health=0, commissioning=0, names=4).header("room")
    defines = dict(re.findall(r"^#define (N3_\w+) (\d+)", text, re.MULTILINE))
    assert defines == {"N3_DEVICE_MAX_NODES": "3", "N3_DEVICE_MAX_READERS": "2", "N3_DEVICE_MAX_NATURAL": "1",
                       "N3_DEVICE_SCRATCH": "512", "N3_MAX_HEALTH_NODES": "1", "N3_MAX_COMMISSIONING": "1",
                       "N3_DEVICE_MAX_NAMES": "4", "N3_DEVICE_MAX_ACTING": "1"}
    assert "room" in text and re.search(r"^#ifndef N3_LIMITS_ROOM_H", text, re.MULTILINE)


def test_the_memory_at_the_bindings_limits_is_what_the_binding_lays_out():
    assert limits.memory(HOST) == ffi.sizeof("n3_device_t") + ffi.sizeof("n3_device_report_t")


def test_memory_grows_with_the_parts_and_with_the_statistics_a_device_holds():
    device = limits.of(DEVICE)
    assert limits.memory(replace(device, nodes=device.nodes + 2, health=device.health + 2)) > limits.memory(device)
    assert limits.memory(replace(device, natural=0)) < limits.memory(device)


def test_a_device_whose_state_exceeds_its_bytes_is_refused_with_the_reason():
    device = limits.of(DEVICE)
    need = limits.memory(device)
    limits.check(device, "board", stated=need)
    limits.check(device, "board", stated=None)                               # unstated: nothing to check
    with pytest.raises(ValueError, match=rf"devices\.board\.bytes.*{need:,}"):
        limits.check(device, "board", stated=need - 1)


def test_the_binding_holds_any_device_a_bundle_can_describe():
    assert C.N3_DEVICE_MAX_NODES + C.N3_DEVICE_MAX_READERS >= C.N3_MAX_HOSTED
    assert C.N3_MAX_HEALTH_NODES >= C.N3_DEVICE_MAX_NODES and C.N3_DEVICE_MAX_NAMES == 16


def test_a_local_snapshot_is_what_the_bundle_fixes_and_the_device_keeps_at_least_that():
    from n3.runtime import DeviceLoop
    need = limits.snapshot_bytes(DEVICE)
    assert need == len(DeviceLoop(DEVICE).snapshot("local")) > len(DeviceLoop(DEVICE).snapshot("copy"))
    assert limits.check_kept(DEVICE, "board", need) == need
    assert limits.check_kept(DEVICE, "board", None) == need and limits.check_kept(DEVICE, "board", 0) == need
    with pytest.raises(ValueError, match=rf"devices\.board\.kept_bytes is {need - 1:,}.*{need:,}"):
        limits.check_kept(DEVICE, "board", need - 1)
