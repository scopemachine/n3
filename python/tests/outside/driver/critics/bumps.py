"""A bump says the wheel erred towards what the last thing near lay by."""
from n3e.v1 import Critic


class Bumps(Critic):
    core = "bumps.c"
    keeps = {"near": 1, "since": 1}

    def __init__(self, waits_s):
        self.waits_s = waits_s

    def settings(self, build):
        return {"waits": round(self.waits_s / build.tick_s)}
