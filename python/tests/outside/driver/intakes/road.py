"""How far the road ahead is clear."""
import numpy as np

from n3e.v1 import Intake, Reading, ops


class Road(Intake):
    takes = Reading("distance", (0, 255))

    def sample(self, reading):
        return reading

    def runs(self, x, build):
        return {"clear": ops.scale(x, 1)}

    def experience(self, build):
        return np.tile(np.arange(256), 4)
