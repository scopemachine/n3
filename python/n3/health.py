"""What a device's health needs from its deployment (spec/arithmetic.md, section 16g; decision 34). Health itself
runs in the C runtime (n3.runtime.Health)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class HealthSettings:
    """What a device's health needs from its deployment: the input (sensor) each hosted node reads, by sender id; the
    day's ticks; the nights of commissioning."""
    inputs: dict
    day_ticks: int
    commissioning_nights: int
