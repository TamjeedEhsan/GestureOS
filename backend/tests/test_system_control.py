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
    assert pg.FAILSAFE is False      # a mouse resting in a corner must not break hand control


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


# --- Phase 6: drag, scroll, mute, allowed keys, what works here ---------------------------------------
def test_mouse_buttons_and_scrolling_go_to_pyautogui(pg):
    pg.downs, pg.ups, pg.scrolls = [], [], []
    pg.mouseDown = lambda: pg.downs.append(1)
    pg.mouseUp = lambda: pg.ups.append(1)
    pg.scroll = pg.scrolls.append
    system = SystemControl()
    system.mouse_down()
    system.mouse_up()
    system.scroll(3)
    system.scroll(0)                                            # nothing to do: no call
    system.scroll(-4.9)
    assert (pg.downs, pg.ups, pg.scrolls) == ([1], [1], [3, -4])


def test_one_scroll_call_is_limited(pg):
    pg.scrolls = []
    pg.scroll = pg.scrolls.append
    system = SystemControl()
    system.scroll(10_000)
    system.scroll(-10_000)
    assert pg.scrolls == [20, -20]


@pytest.mark.parametrize("name", ["playpause", "nexttrack", "prevtrack", "volumemute"])
def test_the_media_keys_are_allowed(pg, name):
    SystemControl().press_key(name)
    assert pg.presses == [name]


@pytest.mark.parametrize("name", ["a", "enter", "win", "delete", "alt", "f4", "", "playpause ", "ctrl+c", None, 5])
def test_no_other_key_can_be_pressed(pg, name):
    with pytest.raises(ValueError, match="not allowed"):
        SystemControl().press_key(name)
    assert pg.presses == []


def test_mute_uses_the_audio_endpoint():
    system = SystemControl()
    calls = []
    system._endpoint = types.SimpleNamespace(GetMute=lambda: 1, SetMute=lambda value, ctx: calls.append(value))
    assert system.get_mute() is True
    system.set_mute(False)
    system.set_mute(True)
    assert calls == [0, 1]


def test_capabilities_say_what_works_and_why_not(monkeypatch):
    import system_control
    present = {"pyautogui": True, "pycaw": False, "comtypes": True}
    monkeypatch.setattr(system_control.importlib.util, "find_spec", lambda name: object() if present.get(name) else None)
    monkeypatch.setattr(system_control.sys, "platform", "win32")
    caps = SystemControl().capabilities()
    assert caps["mouse"] == (True, "") and caps["media"] == (True, "") and caps["zoom"] == (True, "")
    works, why = caps["volume"]
    assert works is False and "pycaw" in why
    monkeypatch.setattr(system_control.sys, "platform", "linux")
    caps = SystemControl().capabilities()
    assert caps["volume"][0] is False and caps["zoom"][0] is False and "Windows" in caps["zoom"][1]
    assert caps["mouse"] == (True, "")
    present["pyautogui"] = False
    assert SystemControl().capabilities()["mouse"][0] is False
