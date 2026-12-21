"""Fakes shared by the tests: a webcam, MediaPipe, and the computer, so no hardware is needed."""
import sys
import time
import types

import numpy as np
import pytest

# 21 made-up hand points (0..1): wrist low in the picture, index fingertip up high
POINTS = [(0.5, 0.5)] * 21
POINTS[0] = (0.5, 0.9)
POINTS[6], POINTS[8] = (0.5, 0.5), (0.5, 0.2)


class FakeSystem:
    """Stands in for SystemControl and records what the controls asked it to do."""

    def __init__(self, volume=0.5, screen=(1920, 1080), mouse=(100, 100), muted=False):
        self.calls = []
        self.volume = volume
        self.muted = muted
        self.screen = screen
        self.mouse = mouse

    def screen_size(self):
        return self.screen

    def mouse_position(self):
        return self.mouse

    def move_mouse(self, x, y):
        self.calls.append(("move", x, y))
        self.mouse = (x, y)

    def click(self):
        self.calls.append(("click",))

    def press_key(self, name):
        self.calls.append(("key", name))

    def mouse_down(self):
        self.calls.append(("mouse_down",))

    def mouse_up(self):
        self.calls.append(("mouse_up",))

    def scroll(self, lines):
        self.calls.append(("scroll", lines))

    def get_mute(self):
        return self.muted

    def set_mute(self, muted):
        self.calls.append(("mute", muted))
        self.muted = muted

    def get_volume(self):
        return self.volume

    def set_volume(self, level):
        self.calls.append(("volume", level))
        self.volume = level

    def set_zoom(self, steps):
        self.calls.append(("zoom", steps))

    def reset_zoom(self):
        self.calls.append(("reset_zoom",))

    def named(self, name):
        return [c for c in self.calls if c[0] == name]


@pytest.fixture
def system():
    return FakeSystem()


@pytest.fixture
def world(monkeypatch):
    """Fake webcam and fake MediaPipe. The dict it returns lets a test change what they do."""
    state = {"hand": True, "can_open": True, "released": False, "tracker_closed": False,
             "open_now": 0, "max_open": 0, "release_delay": 0, "read_error": None,
             "tracker_error": None,
             "fingers": None}   # a list, or a function returning a list, to force the finger states

    class FakeHands:
        def __init__(self, **kwargs):
            if state["tracker_error"]:
                raise state["tracker_error"]

        def process(self, rgb):
            if not state["hand"]:
                return types.SimpleNamespace(multi_hand_landmarks=None)
            points = [types.SimpleNamespace(x=x, y=y) for x, y in POINTS]
            return types.SimpleNamespace(
                multi_hand_landmarks=[types.SimpleNamespace(landmark=points)])

        def close(self):
            state["tracker_closed"] = True

    mediapipe = types.ModuleType("mediapipe")
    mediapipe.solutions = types.SimpleNamespace(
        hands=types.SimpleNamespace(Hands=FakeHands, HAND_CONNECTIONS=[]),
        drawing_utils=types.SimpleNamespace(draw_landmarks=lambda *a, **k: None))
    monkeypatch.setitem(sys.modules, "mediapipe", mediapipe)
    monkeypatch.delitem(sys.modules, "hand_tracking", raising=False)   # re-import with the fake

    import camera

    class FakeCapture:
        def __init__(self, *args):
            self.opened = state["can_open"]
            state["open_now"] += 1
            state["max_open"] = max(state["max_open"], state["open_now"])

        def set(self, *args):
            pass

        def isOpened(self):
            return self.opened

        def read(self):
            if state["read_error"]:
                raise state["read_error"]
            time.sleep(0.005)
            frame = np.full((360, 640, 3), 90, np.uint8)
            frame[:, :320] = 200                      # left half bright, so a flip is visible
            return True, frame

        def release(self):
            time.sleep(state["release_delay"])
            state["open_now"] -= 1
            state["released"] = True

    monkeypatch.setattr(camera.cv2, "VideoCapture", FakeCapture)

    # Optionally pretend the hand is in a given pose, whatever the fake points look like.
    import hand_tracking
    real_fingers_up = hand_tracking.HandTracker.fingers_up

    def fingers_up(self, lm):
        forced = state["fingers"]
        forced = forced() if callable(forced) else forced
        return forced or real_fingers_up(self, lm)

    monkeypatch.setattr(hand_tracking.HandTracker, "fingers_up", fingers_up)
    return state


@pytest.fixture
def make_hand(world):
    """Builds a Hand (see hand_tracking.py) without a camera: make_hand(fingers=..., tip=..., pinch=...)."""
    from hand_tracking import Hand

    def build(fingers=(0, 1, 0, 0, 0), tip=(320, 180), pinch=0.8, frame=(640, 360)):
        w, h = frame
        wrist, knuckle = (320, 300), (320, 200)             # palm size = 100 px
        thumb = (tip[0] + int(pinch * 100), tip[1])         # pinch is thumb-to-index as a share of the palm
        points = {i: (320, 250) for i in range(21)}
        points.update({0: wrist, 9: knuckle, 8: tip, 4: thumb})
        return Hand([[i, *points[i]] for i in range(21)], list(fingers), w, h)

    return build


# --- the agent (API) ---------------------------------------------------------------------------
PAIRING_CODE = "ABCD-2345"


@pytest.fixture
def service(world, system):
    """A real TrackingService on the fake webcam and fake MediaPipe, allowed to use the fake computer."""
    from tracking_service import TrackingService
    svc = TrackingService(system=system, idle_grace=None)
    yield svc
    svc.shutdown()


@pytest.fixture
def sessions():
    from security import SessionStore
    return SessionStore(allow_system_control=True, code=PAIRING_CODE, lockout_seconds=60)


@pytest.fixture
def client(service, sessions):
    """A test client for the whole agent. Pretends to be a browser tab on the allowed origin."""
    from fastapi.testclient import TestClient
    from server import ALLOWED_ORIGINS, create_app
    app = create_app(service=service, sessions=sessions)
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"origin": ALLOWED_ORIGINS[0]}) as test_client:
        yield test_client


def pair(client, system_control=False):
    """Pair with the agent. Returns (session dict, headers to send with later requests)."""
    reply = client.post("/api/v1/session", json={"code": PAIRING_CODE, "system_control": system_control})
    assert reply.status_code == 201, reply.text
    session = reply.json()["session"]
    return session, {"Authorization": f"Bearer {session['token']}"}


def wait_for(condition, seconds=3):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False
