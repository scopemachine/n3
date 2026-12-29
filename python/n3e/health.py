"""What a device's health needs from its deployment (spec/arithmetic.md, section 16g; decision 34). Health itself
runs in the C runtime (n3e.runtime.Health)."""
from dataclasses import dataclass


MUTE_NONE, MUTE_NIGHT, MUTE_DAY = 0, 1, 2


@dataclass(frozen=True)
class HealthSettings:
    """What a device's health needs from its deployment: the input (sensor) each hosted view reads, by sender id; the
    day's ticks; the nights of commissioning; the mute (bundle.md, 17)."""
    inputs: dict
    day_ticks: int
    commissioning_nights: int
    mute: int = MUTE_NONE
