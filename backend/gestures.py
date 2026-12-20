"""Hand-gesture rules for drawing. The rules are the same as in main.py.

fingers is [thumb, index, middle, ring, pinky], each 1 (up) or 0 (down).

    index finger only         -> pose "pen"   (draw)
    index and middle finger   -> pose "lift"  (pen up, move without drawing)
    fist, held 0.7 seconds    -> command "undo"
    open hand, held 0.7 s     -> command "redo"
"""

HOLD_SECONDS = 0.7       # how long a fist or open hand must be held
COOLDOWN_SECONDS = 1.0   # pause after a command before the next one can fire


class GestureReader:
    def __init__(self):
        self._candidate = None      # the command pose we are timing ("fist" or "palm")
        self._since = 0.0           # when that pose started
        self._last_fired = None     # stops one long hold from firing again and again
        self._cooldown_until = 0.0

    def update(self, fingers, now):
        """Read one frame. now is a time in seconds (time.monotonic()).

        fingers is the five values, or None / [] when no hand is visible.
        Returns {"pose": str, "pen": bool, "command": "undo" | "redo" | None}.
        pose is one of: "none" (no hand), "fist", "palm", "lift", "pen", "idle".
        """
        if not fingers or len(fingers) != 5:
            self._candidate = None
            self._last_fired = None
            return {"pose": "none", "pen": False, "command": None}

        if not any(fingers):
            pose = "fist"
        elif all(fingers):
            pose = "palm"
        elif fingers[1] == 1 and fingers[2] == 1:
            pose = "lift"
        elif fingers[1] == 1 and fingers[2] == 0:
            pose = "pen"
        else:
            pose = "idle"

        command = None
        if pose in ("fist", "palm"):
            if pose != self._candidate:
                self._candidate = pose
                self._since = now
            elif (now - self._since >= HOLD_SECONDS
                  and self._last_fired != pose
                  and now >= self._cooldown_until):
                command = "undo" if pose == "fist" else "redo"
                self._last_fired = pose
                self._cooldown_until = now + COOLDOWN_SECONDS
        else:
            self._candidate = None
            self._last_fired = None

        return {"pose": pose, "pen": pose == "pen", "command": command}


class DrawMode:
    """Draw mode as the engine sees it. The drawing itself lives in the page; this only
    says what the hand is doing, and sends undo and redo when they are asked for."""

    def __init__(self):
        self.reader = GestureReader()

    def activate(self):
        self.reader = GestureReader()

    def deactivate(self):
        pass

    def update(self, hand, now):
        result = self.reader.update(hand.fingers if hand is not None else None, now)
        state = {"pose": result["pose"], "pen": result["pen"]}
        if result["command"]:
            state["events"] = [result["command"]]
        return state
