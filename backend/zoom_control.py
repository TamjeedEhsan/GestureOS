import numpy as np


class ZoomController:
    """The distance between thumb and index sets the screen zoom. Pinky up locks it.

    The zoom the hand asks for is smooth (level). The screen only zooms in whole steps,
    so a step is changed once the level has moved clearly past the halfway point.
    """

    def __init__(self, system=None, min_ratio=0.25, max_ratio=1.4, max_zoom=5.0):
        self.system = system
        self.level = 1.0
        self.steps = 1
        self.min_ratio, self.max_ratio = min_ratio, max_ratio
        self.max_zoom = max_zoom

    def activate(self):
        pass        # the zoom stays as it is when you come back to this mode

    def deactivate(self):
        pass        # ...and when you leave it, so you can use the mouse on the zoomed screen

    def reset(self):
        """Give the screen back at normal size."""
        self.level, self.steps = 1.0, 1
        if self.system is not None:
            self.system.reset_zoom()

    def update(self, hand, now):
        locked = False
        if hand is not None:
            locked = hand.fingers[4] == 1
            if not locked:
                target = float(np.interp(hand.pinch_ratio, (self.min_ratio, self.max_ratio),
                                         (1.0, self.max_zoom)))
                self.level += (target - self.level) * 0.2
                if abs(self.level - self.steps) >= 0.6:
                    self.steps = min(int(self.max_zoom), max(1, round(self.level)))
                    if self.system is not None:
                        self.system.set_zoom(self.steps)
        return {"level": self.level, "steps": self.steps, "locked": locked}
