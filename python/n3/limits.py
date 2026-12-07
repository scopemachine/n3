"""A device's limits (deployment.md, "A device's limits"; decision 62).

    of(bundle)        the limits a device bundle needs: what it holds, read by the runtime that opens it
    Limits.header     the header a firmware compiles n³ with (N3_LIMITS)
    memory(limits)    the bytes n³'s state takes at those limits, as the host's C compiler lays it out
    check(...)        refuses a device whose state exceeds its stated bytes
    snapshot_bytes(bundle)  the length of the device's local snapshot, which its bundle fixes
    check_kept(...)   refuses a device whose local snapshot exceeds the bytes it keeps
"""
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from n3._native import include_flags
from n3.runtime import DeviceLoop

_NOT_NATURAL = 255


@dataclass(frozen=True)
class Limits:
    nodes: int
    readers: int
    natural: int          # readers whose statistics the device keeps
    scratch: int          # the largest scratch a node needs
    health: int           # nodes health scores: every node, or none without health
    commissioning: int    # nights of commissioning, 0 without health
    names: int            # the most of the inputs, outputs and feedback sources
    acting: int = 0       # readers that act, whose rows the device keeps (arithmetic.md, 16l)

    def defines(self):
        """Each limit as n3.h names it; at least 1, since C has no empty arrays."""
        return {"N3_DEVICE_MAX_NODES": self.nodes, "N3_DEVICE_MAX_READERS": self.readers,
                "N3_DEVICE_MAX_NATURAL": self.natural, "N3_DEVICE_SCRATCH": self.scratch,
                "N3_MAX_HEALTH_NODES": self.health, "N3_MAX_COMMISSIONING": self.commissioning,
                "N3_DEVICE_MAX_NAMES": self.names, "N3_DEVICE_MAX_ACTING": self.acting}

    def header(self, device):
        guard = "N3_LIMITS_" + "".join(c if c.isalnum() else "_" for c in device.upper()) + "_H"
        lines = [f"/* {device}: n3's limits for its bundle, written by n3 build (deployment.md, \"A device's limits\").",
                 f" * A firmware compiles n3 with it, named by its absolute path: -DN3_LIMITS=<path>. */",
                 f"#ifndef {guard}", f"#define {guard}"]
        lines += [f"#define {name} {max(1, value)}" for name, value in self.defines().items()]
        return "\n".join(lines + [f"#endif /* {guard} */", ""])


def of(bundle):
    """The limits a device bundle needs, read from the device the runtime opens from it."""
    device = DeviceLoop(bundle)._device
    nodes, readers = device.n_nodes, device.n_readers
    return Limits(nodes=nodes, readers=readers,
                  natural=sum(device.reader_kept[k] != _NOT_NATURAL for k in range(readers)),
                  scratch=max([device.nodes[k].scratch_bytes for k in range(nodes)] or [0]),
                  health=nodes if device.commissioning else 0, commissioning=device.commissioning,
                  names=max(device.n_inputs, device.n_outputs, device.n_feedback),
                  acting=sum(device.reader_acting[k] != _NOT_NATURAL for k in range(readers)))


_PROBE = """#include <stdio.h>
#include "n3.h"
int main(void) {
    printf("%lu %lu\\n", (unsigned long)sizeof(n3_device_t), (unsigned long)sizeof(n3_device_report_t));
    return 0;
}
"""


def memory(limits):
    """The device's state, with its readers' statistics and the refit's work area, and a tick's report: the bytes the
    firmware holds for n³, as the host's compiler ($CC, else cc) lays them out at `limits`."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "probe.limits.h").write_text(limits.header("probe"))
        (folder / "probe.c").write_text(_PROBE)
        compiler = os.environ.get("CC", "cc")
        subprocess.run([compiler, "-std=c99", *(f for f in include_flags() if f.startswith("-I")), f"-DN3_LIMITS=\"{folder / 'probe.limits.h'}\"",
                        "-o", str(folder / "probe"), str(folder / "probe.c")], check=True, capture_output=True)
        device, report = (int(v) for v in subprocess.run([str(folder / "probe")], check=True,
                                                         capture_output=True, text=True).stdout.split())
    return device + report


def check(limits, device, stated):
    """Refuses a device whose state exceeds `stated` bytes (devices.<name>.bytes); unstated, nothing to check."""
    need = memory(limits)
    if stated is not None and need > stated:
        raise ValueError(f"devices.{device}.bytes is {stated:,}, and n3 needs {need:,} bytes on it for "
                         f"{limits.nodes} nodes and {limits.readers} readers ({limits.natural} natural)")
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
