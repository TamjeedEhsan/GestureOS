import sys
import types
from collections import namedtuple

import pytest

from system_control import SystemControl


@pytest.fixture
def pg(monkeypatch):
    """A fake pyautogui that records the keys pressed."""
    fake = types.ModuleType("pyautogui")
    fake.PAUSE = 1
    fake.hotkeys, fake.presses, fake.moves, fake.clicks = [], [], [], []
    fake.size = lambda: namedtuple("Size", "width height")(1920, 1080)
    fake.position = lambda: namedtuple("Point", "x y")(10, 20)
    fake.hotkey = lambda *keys: fake.hotkeys.append(keys)
    fake.press = fake.presses.append
    fake.moveTo = lambda x, y: fake.moves.append((x, y))
    fake.click = lambda: fake.clicks.append(1)
    monkeypatch.setitem(sys.modules, "pyautogui", fake)
    return fake


def test_nothing_is_imported_until_it_is_needed():
    SystemControl()          # works even where pyautogui or pycaw are not installed


def test_mouse_and_keys_go_to_pyautogui(pg):
    system = SystemControl()
    assert system.screen_size() == (1920, 1080) and system.mouse_position() == (10, 20)
    system.move_mouse(5, 6)
    system.click()
    system.press_key("playpause")
    assert pg.moves == [(5, 6)] and pg.clicks == [1] and pg.presses == ["playpause"]
    assert pg.PAUSE == 0


def test_zoom_in_presses_the_magnifier_shortcut_once_per_step(pg):
    system = SystemControl()
    system.set_zoom(3)
    assert pg.hotkeys == [("win", "add")] * 2
    system.set_zoom(3)
    assert len(pg.hotkeys) == 2                          # no change, no keys


def test_zoom_out_steps_down_and_closes_at_normal_size(pg):
    system = SystemControl()
    system.set_zoom(3)
    pg.hotkeys.clear()
    system.set_zoom(2)
    assert pg.hotkeys == [("win", "subtract")]
    pg.hotkeys.clear()
    system.set_zoom(1)
    assert pg.hotkeys == [("win", "esc")]


def test_zoom_never_goes_past_the_limit(pg):
    system = SystemControl()
    system.set_zoom(99)
    assert pg.hotkeys == [("win", "add")] * 4            # from 1 to the maximum of 5


def test_reset_zoom_only_closes_the_magnifier_if_it_was_opened(pg):
    system = SystemControl()
    system.reset_zoom()
    assert pg.hotkeys == []
    system.set_zoom(2)
    pg.hotkeys.clear()
    system.reset_zoom()
    assert pg.hotkeys == [("win", "esc")]
    system.reset_zoom()
    assert pg.hotkeys == [("win", "esc")]                # not again


def test_volume_is_kept_between_0_and_1(monkeypatch):
    class Endpoint:
        level = 0.4

        def GetMasterVolumeLevelScalar(self):
            return self.level

        def SetMasterVolumeLevelScalar(self, level, context):
            self.level = level

    endpoint = Endpoint()
    comtypes, pycaw, pycaw_inner = (types.ModuleType(n) for n in ("comtypes", "pycaw", "pycaw.pycaw"))
    comtypes.CLSCTX_ALL = 0
    pycaw_inner.AudioUtilities = types.SimpleNamespace(
        GetSpeakers=lambda: types.SimpleNamespace(EndpointVolume=endpoint))
    pycaw_inner.IAudioEndpointVolume = object
    for name, module in (("comtypes", comtypes), ("pycaw", pycaw), ("pycaw.pycaw", pycaw_inner)):
        monkeypatch.setitem(sys.modules, name, module)

    system = SystemControl()
    assert system.get_volume() == 0.4
    system.set_volume(1.5)
    assert endpoint.level == 1.0
    system.set_volume(-1)
    assert endpoint.level == 0.0
