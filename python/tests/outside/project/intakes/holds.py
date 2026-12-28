"""How hard each pad is pressed, and for how long it has been held."""
import numpy as np

from n3e.v1 import Frame, Intake

PADS = 4


class Holds(Intake):
    takes = Frame("touch", (1, PADS, 1))
    gives = {"pressure": PADS, "held": PADS}
    keeps = {"ticks": PADS}
    fades = {"ticks": 1}                 # a pad held before a moment nobody saw is held still; before a long one, who knows
    core = "holds.c"

    def __init__(self, longest_s):
        self.longest_s = longest_s

    def settings(self, build):
        return {"longest": round(self.longest_s / build.tick_s)}

    def experience(self, build):
        """Each pad pressed lightly and hard, for a moment and for three seconds, and let go."""
        frames = np.zeros((4 * PADS, 40, PADS), np.uint8)
        for k in range(4 * PADS):
            frames[k, :5 if k % 2 else 30, k // 4] = 90 if k % 4 < 2 else 255
        return frames.reshape(-1, 1, PADS, 1)
