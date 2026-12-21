import numpy as np

import benchmark
from camera import CameraError


class FakeCamera:
    fail_open = False

    def __init__(self, *args):
        self.released = False

    def open(self):
        if FakeCamera.fail_open:
            raise CameraError("Could not open the camera.")

    def read(self):
        return np.zeros((72, 128, 3), np.uint8)

    def release(self):
        self.released = True


class FakeEngine:
    closed = False

    def __init__(self, width, height, **kwargs):
        assert "system" not in kwargs        # the benchmark must never be able to touch the computer

    def process(self, frame, now):
        return {}

    def close(self):
        FakeEngine.closed = True


class FakeTracker:
    closed = False

    class hands:
        @staticmethod
        def process(rgb):
            assert rgb.shape[2] == 3

    def close(self):
        FakeTracker.closed = True


def test_benchmark_reports_every_step_and_cleans_up(monkeypatch, capsys):
    FakeCamera.fail_open = False
    monkeypatch.setattr(benchmark, "Camera", FakeCamera)
    monkeypatch.setattr(benchmark, "Engine", FakeEngine)
    monkeypatch.setattr(benchmark, "HandTracker", FakeTracker)
    assert benchmark.main(0.2) == 0
    out = capsys.readouterr().out
    for step in ("camera read + flip", "hand tracking + gestures", "JPEG preview", "whole frame"):
        assert step in out
    for part in ("BGR to RGB (full size)", "MediaPipe (full size)", "MediaPipe (640 wide)", "frames per second"):
        assert part in out
    assert FakeEngine.closed and FakeTracker.closed


def test_benchmark_says_when_the_camera_is_unavailable(monkeypatch, capsys):
    FakeCamera.fail_open = True
    monkeypatch.setattr(benchmark, "Camera", FakeCamera)
    assert benchmark.main(0.2) == 1
    assert "Camera problem" in capsys.readouterr().out
    FakeCamera.fail_open = False


def test_camera_rates_tries_every_setting_and_gives_the_camera_back(monkeypatch, capsys):
    opened, released, sets = [], [], []

    class Cap:
        def __init__(self, *args):
            opened.append(1)

        def isOpened(self):
            return True

        def set(self, prop, value):
            sets.append((prop, value))

        def get(self, prop):
            return 640

        def read(self):
            return True, None

        def release(self):
            released.append(1)

    monkeypatch.setattr(benchmark.cv2, "VideoCapture", Cap)
    assert benchmark.camera_rates(seconds=0.01) == 0
    out = capsys.readouterr().out
    assert len(opened) == len(released) == len(benchmark.CAMERA_SETTINGS)
    assert "MJPG, 30 fps" in out and "pictures/s" in out
    assert any(value == 30 for _, value in sets)


def test_camera_rates_says_when_the_camera_cannot_be_opened(monkeypatch, capsys):
    class Cap:
        def __init__(self, *args):
            pass

        def isOpened(self):
            return False

        def release(self):
            pass

    monkeypatch.setattr(benchmark.cv2, "VideoCapture", Cap)
    assert benchmark.camera_rates(seconds=0.01) == 1
    assert "could not open the camera" in capsys.readouterr().out
