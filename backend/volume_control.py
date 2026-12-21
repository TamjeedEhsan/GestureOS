import numpy as np

# How fast the volume may change: a share of the whole range per second. 0.35 = 35 points per second,
# so a sweep from 0 to 100 takes about three seconds. It is the same going up and going down.
MAX_RATE = 0.35
# The hand has to come this close to the current volume before it takes hold (a share of the range).
PICKUP = 0.05
# A pause longer than this (a stalled camera, say) counts as this much, so one slow frame cannot jump the volume.
MAX_STEP_SECONDS = 0.1


class VolumeController:
    """The distance between thumb and index sets the volume. Pinky up locks it.

    The hand does not grab the volume. It has to "pick it up": the volume only follows the hand
    once the hand is where the volume is (or has crossed it). Entering the mode, losing the hand and
    unlocking with the pinky all start over, so the volume never jumps to wherever the hand happens to be.
    Once it follows, it moves at most MAX_RATE per second, so even a fast hand gives a smooth change.
    """

    def __init__(self, system, min_ratio=0.25, max_ratio=1.4, max_rate=MAX_RATE, pickup=None):
        self.system = system
        self.min_ratio, self.max_ratio = min_ratio, max_ratio
        self.max_rate = max_rate
        self.pickup = PICKUP if pickup is None else pickup
        self.level = 0.0
        self._reset_hold()

    def _reset_hold(self):
        self.engaged = False
        self._last_diff = None      # where the hand was compared with the volume, one picture ago
        self._smooth = None         # the hand's target with the jitter taken out

    def activate(self):
        self.level = self.system.get_volume()      # start from the real volume, and do not touch it
        self._reset_hold()
        self._last_time = None

    def deactivate(self):
        pass

    def update(self, hand, now):
        last = getattr(self, "_last_time", None)
        dt = 0.0 if last is None else min(max(now - last, 0.0), MAX_STEP_SECONDS)
        self._last_time = now

        locked = False
        ratio = target = None
        if hand is None:
            self._reset_hold()                      # a hand that comes back has to pick the volume up again
        else:
            ratio = hand.pinch_ratio
            locked = hand.fingers[4] == 1          # pinky up = lock the volume
            if locked:
                self._reset_hold()
            else:
                target = float(np.interp(ratio, (self.min_ratio, self.max_ratio), (0.0, 1.0)))
                diff = target - self.level
                if not self.engaged:
                    crossed = self._last_diff is not None and self._last_diff * diff <= 0
                    if abs(diff) <= self.pickup or crossed:
                        self.engaged = True
                        self._smooth = target
                    self._last_diff = diff
                if self.engaged:
                    self._smooth += (target - self._smooth) * 0.3
                    if abs(target - self._smooth) < 0.005:
                        self._smooth = target           # land exactly, so 0% and 100% can be reached
                    goal = self._smooth
                    step = self.max_rate * dt
                    self.level = min(1.0, max(0.0, self.level + max(-step, min(step, goal - self.level))))
                    self.system.set_volume(self.level)
        return {"level": self.level, "locked": locked, "ratio": ratio, "target": target,
                "engaged": self.engaged}
