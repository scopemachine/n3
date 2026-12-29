"""What `n3 try` plays to the device: what it senses, and what its person wants of it meanwhile."""
import numpy as np

from n3e.v1 import Trial

DIM = 0.35                  # this person wants the lamp on below this much light
MINUTES = 20


class Evenings(Trial):
    notice_s = 2            # a lamp wrong for this long gets a press

    def play(self, tick_s, rng):
        """Called to teach it, and again with other chances to see what it learnt: nothing here may be the same by design."""
        seconds = np.arange(round(MINUTES * 60 / tick_s)) * tick_s
        light = 0.5 + 0.45 * np.sin(2 * np.pi * (seconds / rng.uniform(200, 400) + rng.uniform()))
        readings = np.clip(np.rint(4095 * light + rng.normal(0, 20, len(light))), 0, 4095).astype(int)
        return {"light": readings}, {"lamp": np.where(light < DIM, "on", "off")}
