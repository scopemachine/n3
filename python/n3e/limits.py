"""A device's block (deployment.md, "A device's block"; decision 68).

    block_bytes(bundle)     the bytes n³ needs to run a device bundle, as the runtime lays them out (n3_device_needs)
    check(...)              refuses a device whose block exceeds its stated bytes
    snapshot_bytes(bundle)  the length of the device's local snapshot, which its bundle fixes
    check_kept(...)         refuses a device whose local snapshot exceeds the bytes it keeps
"""
from n3e.runtime import DeviceLoop


def block_bytes(bundle):
    """The block a device bundle needs: what the runtime that opens it asks for, with the tick's report apart."""
    return DeviceLoop(bundle).needs


def check(bundle, device, stated):
    """Refuses a device whose block exceeds `stated` bytes (devices.<name>.bytes); unstated, nothing to check."""
    need = block_bytes(bundle)
    if stated is not None and need > stated:
        raise ValueError(f"devices.{device}.bytes is {stated:,}, and n3 needs {need:,} bytes for this device")
    return need


def snapshot_bytes(bundle):
    """The length of the device's local snapshot (arithmetic.md, 16i), the largest it writes: fixed by the bundle, so
    asked of the runtime rather than laid out again here."""
    return len(DeviceLoop(bundle).snapshot("local"))


def check_kept(bundle, device, stated):
    """Refuses a device whose local snapshot exceeds `stated` bytes (devices.<name>.kept_bytes). With none stated, or 0
    (the device keeps nothing), there is nothing to check."""
    need = snapshot_bytes(bundle)
    if stated and need > stated:
        raise ValueError(f"devices.{device}.kept_bytes is {stated:,}, and its local snapshot takes {need:,} bytes")
    return need
