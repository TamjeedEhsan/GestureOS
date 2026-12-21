"""Everything the engine does to the real computer: mouse, keys, volume, screen zoom.

The controls never import pyautogui or pycaw themselves. They are given one of these
objects (or a fake one in tests), so they can be tested without moving your mouse.
The libraries are imported only when first needed, so this file loads on any system.

The methods are the whole interface:
    screen_size() -> (width, height)        mouse_position() -> (x, y)
    move_mouse(x, y)                        click()
    press_key(name)                         get_volume() -> 0.0 .. 1.0
    set_volume(level)                       set_zoom(steps)   (1 = no zoom)
    reset_zoom()                            mouse_down()      mouse_up()
    scroll(lines)  (positive = up)          get_mute() -> bool     set_mute(muted)
    capabilities() -> {mode: (works, reason)}

Nothing here runs a command or opens a program. The only keys it will press are the ones in
ALLOWED_KEYS, so a bug (or a bad message) cannot type arbitrary text into the computer.
"""
import importlib.util
import sys

MAX_ZOOM_STEPS = 5
MAX_SCROLL_LINES = 20       # one call never scrolls more than this
ALLOWED_KEYS = frozenset({"playpause", "nexttrack", "prevtrack", "volumemute"})


class SystemControl:
    def __init__(self):
        self._pg = None
        self._endpoint = None
        self._zoom_steps = 1

    def _pyautogui(self):
        if self._pg is None:
            import pyautogui
            pyautogui.PAUSE = 0
            # pyautogui's own "mouse in a corner aborts" rule is switched off. With it on, a real mouse resting in a
            # corner makes every move fail and the hand cannot get the cursor out. The fist (2 s), Esc, the Stop button
            # and Ctrl+C are the ways to stop, and the cursor is kept 5 px away from the corners anyway.
            pyautogui.FAILSAFE = False
            self._pg = pyautogui
        return self._pg

    # --- mouse and keys -------------------------------------------------------------
    def screen_size(self):
        size = self._pyautogui().size()
        return size[0], size[1]

    def mouse_position(self):
        position = self._pyautogui().position()
        return position[0], position[1]

    def move_mouse(self, x, y):
        self._pyautogui().moveTo(x, y)

    def click(self):
        self._pyautogui().click()

    def mouse_down(self):
        self._pyautogui().mouseDown()

    def mouse_up(self):
        self._pyautogui().mouseUp()

    def scroll(self, lines):
        lines = int(max(-MAX_SCROLL_LINES, min(MAX_SCROLL_LINES, lines)))
        if lines:
            self._pyautogui().scroll(lines)

    def press_key(self, name):
        if name not in ALLOWED_KEYS:
            raise ValueError(f"key {name!r} is not allowed")
        self._pyautogui().press(name)

    # --- volume (Windows only) --------------------------------------------------------
    def _volume_endpoint(self):
        if self._endpoint is None:
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            speakers = AudioUtilities.GetSpeakers()
            if hasattr(speakers, "EndpointVolume"):
                self._endpoint = speakers.EndpointVolume
            else:
                interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self._endpoint = cast(interface, POINTER(IAudioEndpointVolume))
        return self._endpoint

    def get_volume(self):
        return float(self._volume_endpoint().GetMasterVolumeLevelScalar())

    def set_volume(self, level):
        level = min(1.0, max(0.0, level))
        self._volume_endpoint().SetMasterVolumeLevelScalar(level, None)

    def get_mute(self):
        return bool(self._volume_endpoint().GetMute())

    def set_mute(self, muted):
        self._volume_endpoint().SetMute(1 if muted else 0, None)

    # --- what works on this computer ----------------------------------------------------
    def capabilities(self):
        """{mode: (works, reason)} for the modes that act on the computer. The reason is shown to the person."""
        def has(name):
            try:
                return importlib.util.find_spec(name) is not None
            except (ImportError, ValueError):
                return False

        windows = sys.platform == "win32"
        pyautogui = has("pyautogui")
        need_gui = "The pyautogui package is not installed (pip install pyautogui)."
        only_windows = "This mode only works on Windows."
        result = {
            "mouse": (pyautogui, "" if pyautogui else need_gui),
            "media": (pyautogui, "" if pyautogui else need_gui),
        }
        if not windows:
            result["volume"] = (False, only_windows)
            result["zoom"] = (False, only_windows)
        else:
            audio = has("pycaw") and has("comtypes")
            result["volume"] = (audio, "" if audio else "The pycaw package is not installed (pip install pycaw).")
            result["zoom"] = (pyautogui, "" if pyautogui else need_gui)
        return result

    # --- screen zoom (Windows Magnifier) ----------------------------------------------
    # Windows has no "set zoom to X" call, so this presses the Magnifier shortcuts:
    # Win and + zoom in one step, Win and - zoom out one step, Win and Esc close it.
    def set_zoom(self, steps):
        pg = self._pyautogui()
        steps = min(MAX_ZOOM_STEPS, max(1, int(steps)))
        while self._zoom_steps < steps:
            pg.hotkey("win", "add")
            self._zoom_steps += 1
        while self._zoom_steps > steps:
            if steps == 1:
                pg.hotkey("win", "esc")
                self._zoom_steps = 1
            else:
                pg.hotkey("win", "subtract")
                self._zoom_steps -= 1

    def reset_zoom(self):
        """Close the magnifier, if this program opened it."""
        if self._zoom_steps > 1:
            self._pyautogui().hotkey("win", "esc")
        self._zoom_steps = 1
