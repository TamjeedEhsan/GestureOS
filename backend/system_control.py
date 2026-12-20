"""Everything the engine does to the real computer: mouse, keys, volume, screen zoom.

The controls never import pyautogui or pycaw themselves. They are given one of these
objects (or a fake one in tests), so they can be tested without moving your mouse.
The libraries are imported only when first needed, so this file loads on any system.

The methods are the whole interface:
    screen_size() -> (width, height)        mouse_position() -> (x, y)
    move_mouse(x, y)                        click()
    press_key(name)                         get_volume() -> 0.0 .. 1.0
    set_volume(level)                       set_zoom(steps)   (1 = no zoom)
    reset_zoom()
"""

MAX_ZOOM_STEPS = 5


class SystemControl:
    def __init__(self):
        self._pg = None
        self._endpoint = None
        self._zoom_steps = 1

    def _pyautogui(self):
        if self._pg is None:
            import pyautogui
            pyautogui.PAUSE = 0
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

    def press_key(self, name):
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
