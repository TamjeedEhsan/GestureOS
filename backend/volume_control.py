import numpy as np


class VolumeController:
    """The distance between thumb and index sets the volume. Pinky up locks it."""

    def __init__(self, system, min_ratio=0.25, max_ratio=1.4):
        self.system = system
        self.min_ratio, self.max_ratio = min_ratio, max_ratio
        self.level = 0.0

    def activate(self):
        self.level = self.system.get_volume()      # start from the real volume

    def deactivate(self):
        pass

    def update(self, hand, now):
        locked = False
        ratio = None
        if hand is not None:
            ratio = hand.pinch_ratio
            locked = hand.fingers[4] == 1          # pinky up = lock the volume
            if not locked:
                target = float(np.interp(ratio, (self.min_ratio, self.max_ratio), (0.0, 1.0)))
                self.level += (target - self.level) * 0.3
                self.system.set_volume(self.level)
        return {"level": self.level, "locked": locked, "ratio": ratio}
