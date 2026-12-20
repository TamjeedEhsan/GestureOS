import base64
import sys
import threading
import time
import types

import cv2
import numpy as np
import pytest

import camera_stream
from camera_stream import CameraStream

# 21 made-up hand points (0..1): wrist low in the picture, index fingertip up high
POINTS = [(0.5, 0.5)] * 21
POINTS[0] = (0.5, 0.9)
POINTS[6], POINTS[8] = (0.5, 0.5), (0.5, 0.2)


@pytest.fixture
def world(monkeypatch):
    """Fake webcam and fake MediaPipe, so the test needs no hardware."""
    state = {"hand": True, "can_open": True, "released": False, "tracker_closed": False,
             "open_now": 0, "max_open": 0, "release_delay": 0, "read_error": None,
             "tracker_error": None, "fingers": None}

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

    monkeypatch.setattr(camera_stream.cv2, "VideoCapture", FakeCapture)

    # Optionally pretend the hand is in a given pose, whatever the fake points look like.
    import hand_tracking
    real_fingers_up = hand_tracking.HandTracker.fingers_up
    monkeypatch.setattr(hand_tracking.HandTracker, "fingers_up",
                        lambda self, lm: state["fingers"] or real_fingers_up(self, lm))
    return state


def wait_for(condition, seconds=3):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def test_frame_has_image_and_normalised_hand(world):
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.latest() is not None)
        frame = cam.latest()
        assert frame["type"] == "frame" and frame["width"] == 640 and frame["height"] == 360

        picture = cv2.imdecode(np.frombuffer(base64.b64decode(frame["image"]), np.uint8), 1)
        assert picture.shape == (360, 640, 3)
        assert picture[180, 600].mean() > picture[180, 40].mean()    # mirrored: bright half now on the right

        assert len(frame["hands"]) == 1 and len(frame["hands"][0]) == 21
        assert all(0 <= v <= 1 for point in frame["hands"][0] for v in point)
        assert frame["fingers"] == [[0, 1, 0, 0, 0]]                 # only the index finger is up
    finally:
        cam.release()


def test_no_hand_gives_empty_lists(world):
    world["hand"] = False
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.latest() is not None)
        assert cam.latest()["hands"] == [] and cam.latest()["fingers"] == []
    finally:
        cam.release()


def test_camera_runs_until_the_last_page_leaves(world):
    cam = CameraStream()
    cam.acquire()
    cam.acquire()
    assert wait_for(lambda: cam.latest() is not None)
    cam.release()
    time.sleep(0.1)
    assert not world["released"]                    # one page is still watching
    cam.release()
    assert wait_for(lambda: world["released"] and world["tracker_closed"])


def test_unopenable_camera_reports_error_and_can_retry(world):
    world["can_open"] = False
    cam = CameraStream()
    cam.acquire()
    assert wait_for(lambda: cam.error is not None)
    cam.release()

    world["can_open"] = True
    cam.acquire()
    try:
        assert wait_for(lambda: cam.latest() is not None)
        assert cam.error is None
    finally:
        cam.release()


def test_frame_state_says_the_index_finger_is_drawing(world):
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.latest() is not None)
        assert cam.latest()["state"] == {"pose": "pen", "pen": True}
    finally:
        cam.release()


def test_holding_a_fist_sends_one_undo_command(world, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(camera_stream.time, "monotonic", lambda: clock[0])
    world["fingers"] = [0, 0, 0, 0, 0]
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.latest() is not None)
        assert cam.event()["seq"] == 0
        clock[0] += 1.0                                     # one second later, still a fist
        assert wait_for(lambda: cam.event()["seq"] == 1)
        assert cam.event()["name"] == "undo"
        clock[0] += 0.2
        time.sleep(0.1)
        assert cam.event()["seq"] == 1                      # holding on does not repeat it
    finally:
        cam.release()


def test_a_crash_inside_the_camera_thread_is_reported(world):
    world["read_error"] = RuntimeError("driver exploded")
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.error is not None)
        assert "driver exploded" in cam.error
        assert wait_for(lambda: world["released"])
    finally:
        cam.release()


def test_camera_is_given_back_if_the_tracker_cannot_start(world):
    world["tracker_error"] = RuntimeError("no model")
    cam = CameraStream()
    cam.acquire()
    try:
        assert wait_for(lambda: cam.error is not None and "no model" in cam.error)
        assert wait_for(lambda: world["released"])
    finally:
        cam.release()


def test_leaving_and_coming_back_quickly_never_opens_the_camera_twice(world):
    world["release_delay"] = 0.3                            # the old session is slow to let go
    cam = CameraStream()
    cam.acquire()
    assert wait_for(lambda: cam.latest() is not None)
    leaving = threading.Thread(target=cam.release)
    leaving.start()
    time.sleep(0.05)                                        # the old session is now shutting down
    cam.acquire()                                           # the page comes straight back
    try:
        assert wait_for(lambda: cam.latest() is not None, seconds=5)
        assert cam.error is None
        assert world["max_open"] == 1
    finally:
        leaving.join()
        cam.release()
