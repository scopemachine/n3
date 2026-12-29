"""A device's block (deployment.md, "A device's block"): what its bundle needs, and the refusals on it."""
from pathlib import Path

import pytest

from n3e import limits
from n3e.runtime import DeviceLoop

ROOT = Path(__file__).resolve().parents[2]
DEVICE = (ROOT / "spec" / "vectors" / "device_v1" / "device.n3b").read_bytes()


def test_a_devices_block_is_what_the_runtime_asks_for_its_bundle():
    need = limits.block_bytes(DEVICE)
    assert need == DeviceLoop(DEVICE).needs and need > 0 and need % 8 == 0


def test_a_device_whose_block_exceeds_its_bytes_is_refused_with_the_reason():
    need = limits.block_bytes(DEVICE)
    assert limits.check(DEVICE, "board", stated=need) == need
    assert limits.check(DEVICE, "board", stated=None) == need                   # unstated: nothing to check
    with pytest.raises(ValueError, match=rf"devices\.board\.bytes is {need - 1:,}.*{need:,}"):
        limits.check(DEVICE, "board", stated=need - 1)


def test_a_local_snapshot_is_what_the_bundle_fixes_and_the_device_keeps_at_least_that():
    need = limits.snapshot_bytes(DEVICE)
    assert need == len(DeviceLoop(DEVICE).snapshot("local")) > len(DeviceLoop(DEVICE).snapshot("copy"))
    assert limits.check_kept(DEVICE, "board", need) == need
    assert limits.check_kept(DEVICE, "board", None) == need and limits.check_kept(DEVICE, "board", 0) == need
    with pytest.raises(ValueError, match=rf"devices\.board\.kept_bytes is {need - 1:,}.*{need:,}"):
        limits.check_kept(DEVICE, "board", need - 1)
