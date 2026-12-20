import base64
import threading
import time

import cv2
import numpy as np

import camera_stream
from camera_stream import CameraStream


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


class RecordingEngine:
    """An engine stand-in, to check how CameraStream uses the real interface."""

    def __init__(self, width, height, fail_at=None):
        self.size, self.frames, self.closed, self.fail_at = (width, height), 0, False, fail_at

    def process(self, frame, now):
        self.frames += 1
        if self.fail_at and self.frames >= self.fail_at:
            raise RuntimeError("engine crashed")
        events = ["redo"] if self.frames == 2 else []
        return {"mode": "keyboard", "armed": False, "hands": [], "fingers": [],
                "state": {"hover": "Q"}, "events": events}

    def close(self):
        self.closed = True


def test_the_engine_is_built_from_the_real_frame_size_and_its_result_is_published(world):
    engines = []
    cam = CameraStream(engine_factory=lambda w, h: engines.append(RecordingEngine(w, h)) or engines[-1])
    cam.acquire()
    try:
        assert wait_for(lambda: cam.event()["seq"] == 1)
        frame = cam.latest()
        assert engines[0].size == (640, 360)
        assert frame["mode"] == "keyboard" and frame["state"] == {"hover": "Q"}
        assert cam.event()["name"] == "redo"
    finally:
        cam.release()
    assert wait_for(lambda: engines[0].closed and world["released"])


def test_an_engine_crash_is_reported_and_everything_is_given_back(world):
    engines = []
    cam = CameraStream(engine_factory=lambda w, h: engines.append(RecordingEngine(w, h, fail_at=3)) or engines[-1])
    cam.acquire()
    try:
        assert wait_for(lambda: cam.error is not None)
        assert "engine crashed" in cam.error
        assert wait_for(lambda: engines[0].closed and world["released"])
    finally:
        cam.release()


def test_an_engine_that_cannot_be_built_gives_the_camera_back(world):
    def broken(width, height):
        raise RuntimeError("no model")

    cam = CameraStream(engine_factory=broken)
    cam.acquire()
    try:
        assert wait_for(lambda: cam.error is not None and "no model" in cam.error)
        assert wait_for(lambda: world["released"])
    finally:
        cam.release()
