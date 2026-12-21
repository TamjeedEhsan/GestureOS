"""The gesture engine: hand tracking + gesture rules + the controls, for one picture at a time.

It does not touch the webcam, open windows, or know about the web. Give it a frame and a
time; it gives back what the hands are doing. Cameras, the desktop app and the API all use
it the same way:

    engine = Engine(width, height, system=SystemControl())
    engine.set_mode("draw")
    result = engine.process(frame, time.monotonic())
    engine.close()

result is:
    mode    the active mode
    armed   whether the controls may act on the computer (see set_armed)
    hands   a list of hands, each 21 [x, y] points between 0 and 1  (one hand for now)
    fingers a list with [thumb, index, middle, ring, pinky] (1 = up) for each hand
    state   what the active mode reports (pose and pen in draw mode, volume level, ...)
    events  commands that just happened, such as "undo" or "redo"

Every control has the same three methods: activate(), deactivate() and update(hand, now).
"""
import logging

from gestures import DrawMode
from media_control import MediaController
from mouse_control import MouseController
from virtual_keyboard import VirtualKeyboard
from volume_control import VolumeController
from zoom_control import ZoomController

logger = logging.getLogger(__name__)

MODES = ("draw", "keyboard", "mouse", "volume", "zoom", "media")

# What the API tells the page about each mode: (name, one-line description).
MODE_INFO = {
    "draw": ("Draw", "Draw in the air with your index finger. Hold a fist to undo, an open hand to redo."),
    "keyboard": ("Keyboard", "Type on an on-screen keyboard: hover a key with your index finger and pinch."),
    "mouse": ("Mouse", "Move the cursor with your index finger. Pinch thumb and index to click."),
    "volume": ("Volume", "Set the computer volume with the distance between thumb and index finger."),
    "zoom": ("Zoom", "Zoom the screen with the distance between thumb and index finger."),
    "media": ("Media", "Hold a hand shape to play or pause, or to skip to the next or previous track."),
}

# These change things on the real computer. They need a SystemControl, and they only run
# while the engine is "armed", so nothing happens to the computer by accident.
SYSTEM_MODES = ("mouse", "volume", "zoom", "media")


class Engine:
    def __init__(self, width, height, system=None, tracker=None, mode="draw"):
        self.width, self.height = width, height
        self.system = system
        if tracker is None:
            from hand_tracking import HandTracker      # loaded here so tests can fake MediaPipe
            tracker = HandTracker()
        self.tracker = tracker

        self.controls = {
            "draw": DrawMode(),
            "keyboard": VirtualKeyboard(width, frame_h=height),
            "mouse": MouseController(width, height, system),
            "volume": VolumeController(system),
            "zoom": ZoomController(system),
            "media": MediaController(system),
        }
        self.mode = None
        self.armed = False
        self.hand = None            # the newest tracked Hand (pixel coordinates), or None
        self._closed = False
        self.set_mode(mode)

    # --- modes -------------------------------------------------------------------------
    def _live(self, mode):
        """Is this mode allowed to run right now?"""
        return mode not in SYSTEM_MODES or self.armed

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError(f"unknown mode: {mode!r}")
        if mode in SYSTEM_MODES and self.system is None:
            raise ValueError(f"mode {mode!r} needs system control, which this engine does not have")
        if mode == self.mode:
            return
        if self.mode is not None and self._live(self.mode):
            self.controls[self.mode].deactivate()
        self.mode = mode
        if self._live(mode):
            self.controls[mode].activate()

    def set_armed(self, armed):
        """Allow or forbid the controls to act on the computer. Off at the start."""
        armed = bool(armed)
        if armed == self.armed:
            return
        in_system_mode = self.mode in SYSTEM_MODES
        if armed:
            self.armed = True
            if in_system_mode:
                self.controls[self.mode].activate()
        else:
            if in_system_mode:
                self.controls[self.mode].deactivate()
            self.armed = False
            self.controls["zoom"].reset()      # hand the screen back at normal size

    # --- one picture -------------------------------------------------------------------
    def process(self, frame, now, draw=False):
        """Track the hands in one frame and run the active mode. draw=True also paints the
        hand skeleton onto the frame (for the desktop window)."""
        if self._closed:
            raise RuntimeError("the engine is closed")

        hands = self.tracker.track(frame, draw=draw)
        self.hand = hands[0] if hands else None     # one hand for now

        result = {
            "mode": self.mode,
            "armed": self.armed,
            "hands": [h.normalized() for h in hands],
            "fingers": [h.fingers for h in hands],
            "state": {},
            "events": [],
        }
        if self._live(self.mode):
            try:
                state = self.controls[self.mode].update(self.hand, now)
            except Exception as exc:        # a failing mouse or volume call must not stop tracking
                logger.exception("mode %s failed", self.mode)
                state = {"error": str(exc)}
            result["events"] = state.pop("events", [])
            result["state"] = state
        return result

    def close(self):
        """Stop everything and give the screen back. Safe to call more than once."""
        if self._closed:
            return
        self._closed = True
        if self.mode is not None and self._live(self.mode):
            self.controls[self.mode].deactivate()
        self.armed = False
        try:
            self.controls["zoom"].reset()
        finally:
            self.tracker.close()
