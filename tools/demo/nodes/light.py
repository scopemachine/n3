"""The demo's node type: a photoresistor's light, read by a leaky bank (n3.plugins.leaky_bank) on a linear scale."""
from n3.v1 import NodeV1, Reading
from n3.plugins.leaky_bank import LeakyBank

READING_MAX = 4095


class LightLevel(NodeV1):
    """The light's level, its changes against slower means, and its jitter."""

    reads = Reading(kind="photoresistor", range=(0, READING_MAX))

    def __init__(self, time_constants_s, jitter_s=()):
        self.time_constants_s, self.jitter_s = tuple(time_constants_s), tuple(jitter_s)

    def sample(self, reading):
        return reading * 255 // READING_MAX

    def front(self, build):
        return LeakyBank(self.time_constants_s, self.jitter_s, tick_s=build.tick_s)
