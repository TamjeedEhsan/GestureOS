import numpy as np

import mode_settings

# How fast the volume may change: a share of the whole range per second. 0.35 = 35 points per second,
# so a sweep from 0 to 100 takes about three seconds. It is the same going up and going down.
MAX_RATE = 0.35
# The hand has to come this close to the current volume before it takes hold (a share of the range).
PICKUP = 0.05
# Holding three fingers up (index, middle and ring, pinky down) for this long mutes or unmutes.
MUTE_HOLD_SECONDS = 0.8
MUTE_COOLDOWN_SECONDS = 1.5
# A pause longer than this (a stalled camera, say) counts as this much, so one slow frame cannot jump the volume.
MAX_STEP_SECONDS = 0.1


class VolumeController:
    """The distance between thumb and index sets the volume. Pinky up locks it.

    The hand does not grab the volume. It has to "pick it up": the volume only follows the hand
    once the hand is where the volume is (or has crossed it). Entering the mode, losing the hand and
    unlocking with the pinky all start over, so the volume never jumps to wherever the hand happens to be.
    Once it follows, it moves at most MAX_RATE per second, so even a fast hand gives a smooth change.

    Three fingers up (index, middle, ring) held for MUTE_HOLD_SECONDS mutes or unmutes, where the
    computer supports it. The volume does not follow the hand while that shape is shown.
    """

    def __init__(self, system, min_ratio=0.25, max_ratio=1.4, max_rate=MAX_RATE, pickup=None):
        self.system = system
        self.min_ratio, self.max_ratio = min_ratio, max_ratio
        self.max_rate = max_rate
        self.pickup = PICKUP if pickup is None else pickup
        self.level = 0.0
        self.muted = None               # None: this computer cannot say
        self._reset_hold()
        self._reset_mute()

    def configure(self, **values):
        for name, value in mode_settings.validate("volume", values).items():
            if name == "speed":
                self.max_rate = value / 100.0

    def _reset_mute(self):
        self._mute_start = None
        self._mute_last = float("-inf")
        self._seen_other_shape = False

    @staticmethod
    def _mute_pose(hand):
        return tuple(hand.fingers[1:5]) == (1, 1, 1, 0)

    def _reset_hold(self):
        self.engaged = False
        self._last_diff = None      # where the hand was compared with the volume, one picture ago
        self._smooth = None         # the hand's target with the jitter taken out

    def activate(self):
        self.level = self.system.get_volume()      # start from the real volume, and do not touch it
        self._reset_hold()
        self._reset_mute()
        self._last_time = None
        try:
            self.muted = bool(self.system.get_mute())
        except Exception:               # a computer that cannot tell: no mute gesture
            self.muted = None

    def deactivate(self):
        pass

    def update(self, hand, now):
        last = getattr(self, "_last_time", None)
        dt = 0.0 if last is None else min(max(now - last, 0.0), MAX_STEP_SECONDS)
        self._last_time = now

        locked = False
        ratio = target = None
        mute_progress = 0.0
        if hand is None:
            self._reset_hold()                      # a hand that comes back has to pick the volume up again
            self._mute_start = None
        else:
            ratio = hand.pinch_ratio
            muting = self.muted is not None and self._mute_pose(hand)
            mute_progress = self._mute(hand, muting, now)
            locked = hand.fingers[4] == 1          # pinky up = lock the volume
            if locked or muting:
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
                "engaged": self.engaged, "muted": self.muted, "mute_progress": round(mute_progress, 3)}

    def _mute(self, hand, muting, now):
        """Counts the hold of the mute shape and toggles the mute. Returns how far along the hold is (0 to 1)."""
        if not muting:
            self._seen_other_shape = True
            self._mute_start = None
            return 0.0
        if not self._seen_other_shape or now - self._mute_last < MUTE_COOLDOWN_SECONDS:
            return 0.0                              # a shape held since the mode started does not count
        if self._mute_start is None:
            self._mute_start = now
        progress = min(1.0, (now - self._mute_start) / MUTE_HOLD_SECONDS)
        if progress >= 1.0:
            self.system.set_mute(not self.muted)
            self.muted = not self.muted
            self._mute_last, self._mute_start = now, None
            return 0.0
        return progress
