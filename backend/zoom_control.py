import numpy as np

import mode_settings


class ZoomController:
    """The distance between thumb and index sets the screen zoom. Pinky up locks it.

    The zoom the hand asks for is smooth (level). The screen only zooms in whole steps,
    so a step is changed once the level has moved clearly past the halfway point.

    Like the volume, the zoom is not grabbed: it only follows the hand once the hand has "picked it
    up" (come within PICKUP of the current level, or crossed it). Entering the mode, losing the hand
    and unlocking with the pinky all start over, so the screen never jumps to where the hand happens to be.
    """

    PICKUP = 0.5

    def __init__(self, system=None, min_ratio=0.25, max_ratio=1.4, max_zoom=5.0):
        self.system = system
        self.level = 1.0
        self.steps = 1
        self.min_ratio, self.max_ratio = min_ratio, max_ratio
        self.max_zoom = max_zoom
        self._reset_hold()

    def configure(self, **values):
        for name, value in mode_settings.validate("zoom", values).items():
            if name == "max_zoom":
                self.max_zoom = float(value)
                if self.steps > value:                      # already zoomed more than the new limit
                    self.steps = int(value)
                    self.level = min(self.level, float(value))
                    if self.system is not None:
                        self.system.set_zoom(self.steps)

    def _reset_hold(self):
        self.engaged = False
        self._last_diff = None

    def activate(self):
        # the zoom stays as it is when you come back to this mode, and the hand must pick it up again
        self._reset_hold()

    def deactivate(self):
        pass        # ...and when you leave it, so you can use the mouse on the zoomed screen

    def reset(self):
        """Give the screen back at normal size."""
        self.level, self.steps = 1.0, 1
        self._reset_hold()
        if self.system is not None:
            self.system.reset_zoom()

    def update(self, hand, now):
        locked = False
        if hand is None:
            self._reset_hold()
        else:
            locked = hand.fingers[4] == 1
            if locked:
                self._reset_hold()
            else:
                target = float(np.interp(hand.pinch_ratio, (self.min_ratio, self.max_ratio),
                                         (1.0, self.max_zoom)))
                diff = target - self.level
                if not self.engaged:
                    crossed = self._last_diff is not None and self._last_diff * diff <= 0
                    self.engaged = abs(diff) <= self.PICKUP or crossed
                    self._last_diff = diff
                if self.engaged:
                    self.level += (target - self.level) * 0.2
                    if abs(self.level - self.steps) >= 0.6:
                        self.steps = min(int(self.max_zoom), max(1, round(self.level)))
                        if self.system is not None:
                            self.system.set_zoom(self.steps)
        return {"level": self.level, "steps": self.steps, "locked": locked, "engaged": self.engaged}
