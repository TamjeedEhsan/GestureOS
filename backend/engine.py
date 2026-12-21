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
    events  commands that just happened, such as "undo" or "redo", or "emergency_stop"

Safety rules for the modes that act on the computer (SYSTEM_MODES). The keyboard mode only has the
exit fist (below), because it types into GestureOS and nowhere else.
  * Settle delay. For SETTLE_SECONDS after such a mode starts, the hand is ignored (state["settling"]
    counts down). Every control then also asks for a fresh gesture before it acts: the mouse needs an
    open hand before it clicks, media needs a different shape first, and volume and zoom need the
    hand to pick the value up.
  * Emergency stop. A fist held for EMERGENCY_SECONDS switches the controls off and goes back to draw
    mode (events gets "emergency_stop"). While a fist is shown the controls see no hand at all, so a
    closing hand cannot click or move the volume. state["emergency_progress"] runs from 0 to 1.
    Draw mode is not affected: there a fist is the undo gesture.
  * Keyboard exit. In keyboard mode a fist held for EXIT_SECONDS goes back to draw mode (events gets
    "exit_mode"; state["exit_progress"] counts up). The hand is hidden from the keyboard while the
    fist is shown, so closing the hand cannot type a key.

Every control has the same three methods: activate(), deactivate() and update(hand, now).
"""
import logging

import mode_settings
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

# Limits a person should know about, shown next to the mode.
MODE_NOTES = {
    "keyboard": "Types into GestureOS only, never into other programs.",
    "zoom": "Uses the Windows Magnifier (Win and +, Win and -, Win and Esc).",
    "volume": "Uses the Windows audio device.",
}

# These change things on the real computer. They need a SystemControl, and they only run
# while the engine is "armed", so nothing happens to the computer by accident.
SYSTEM_MODES = ("mouse", "volume", "zoom", "media")

SETTLE_SECONDS = 1.5        # after a system mode starts, hand actions are ignored for this long
EMERGENCY_SECONDS = 2.0     # a fist held this long in a system mode switches everything off
EMERGENCY_GRACE = 0.3       # the fist may flicker open for this long without starting over
EXIT_SECONDS = 1.5          # a fist held this long in keyboard mode goes back to draw mode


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
        self.settings = mode_settings.all_defaults()     # what each mode is set to, see mode_settings.py
        self.mode = None
        self.armed = False
        self.hand = None            # the newest tracked Hand (pixel coordinates), or None
        self._closed = False
        self._last_failure = None   # (mode, message) of the failure already logged
        self._restart_safety()
        self.set_mode(mode)

    # --- modes -------------------------------------------------------------------------
    def configure(self, mode, values):
        """Change the settings of one mode (validated again by the control). Works while the mode runs."""
        if mode not in MODES:
            raise ValueError(f"unknown mode: {mode!r}")
        clean = mode_settings.validate(mode, values)
        control = self.controls[mode]
        if clean and hasattr(control, "configure"):
            control.configure(**clean)
        self.settings[mode].update(clean)

    def apply_settings(self, all_settings):
        """Give every mode the settings it should start with."""
        for mode, values in all_settings.items():
            if values:
                self.configure(mode, values)

    def _restart_safety(self):
        """Forget the settle timer and any fist in progress (a mode started or stopped)."""
        self._settle_until = None       # set on the first picture after the mode starts
        self._fist_since = None
        self._fist_seen = None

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
        self._restart_safety()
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
        self._restart_safety()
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
            hand, safety = self.hand, {}
            if self.mode in SYSTEM_MODES or self.mode == "keyboard":
                hand, safety = self._safety(self.hand, now)
            if safety.get("stop"):
                self._emergency_stop(result)
                return result
            try:
                state = self.controls[self.mode].update(hand, now)
            except Exception as exc:        # a failing mouse or volume call must not stop tracking
                if (self.mode, str(exc)) != self._last_failure:     # once per problem, not 30 times a second
                    logger.exception("mode %s failed", self.mode)
                self._last_failure = (self.mode, str(exc))
                state = {"error": str(exc) or exc.__class__.__name__}
            else:
                self._last_failure = None
            result["events"] = state.pop("events", [])
            state.update(safety.get("state", {}))
            result["state"] = state
        return result

    # --- safety in the modes that act on the computer ----------------------------------------
    def _safety(self, hand, now):
        """Returns (the hand the control may see, {"state": ..., "stop": bool}).

        The control sees no hand while the mode is settling or while a fist is held."""
        system = self.mode in SYSTEM_MODES
        if self._settle_until is None:
            self._settle_until = now + (SETTLE_SECONDS if system else 0.0)
        settling = max(0.0, self._settle_until - now)
        hold = EMERGENCY_SECONDS if system else EXIT_SECONDS

        fist = hand is not None and not any(hand.fingers)
        if fist:
            if self._fist_since is None:
                self._fist_since = now
            self._fist_seen = now
        elif self._fist_since is not None and now - self._fist_seen > EMERGENCY_GRACE:
            self._fist_since = self._fist_seen = None       # the fist was let go: start over
        holding = self._fist_since is not None
        progress = min(1.0, (now - self._fist_since) / hold) if holding else 0.0

        if system:
            state = {"settling": round(settling, 3), "emergency_progress": round(progress, 3)}
        else:
            state = {"exit_progress": round(progress, 3)}
        stop = holding and progress >= 1.0
        # A fist has thumb and index close together: never let a control read it as a pinch.
        visible = None if (settling > 0 or holding) else hand
        return visible, {"state": state, "stop": stop}

    def _emergency_stop(self, result):
        """Switch the controls off and go back to draw mode."""
        event = "emergency_stop" if self.mode in SYSTEM_MODES else "exit_mode"
        logger.warning("%s: a fist was held in %s mode", event, self.mode)
        self.set_armed(False)
        self.set_mode("draw")
        result["mode"], result["armed"] = self.mode, self.armed
        result["state"] = {}
        result["events"] = [event]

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
