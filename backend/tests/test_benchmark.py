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


def test_benchmark_reports_every_step_and_cleans_up(monkeypatch, capsys):
    FakeCamera.fail_open = False
    monkeypatch.setattr(benchmark, "Camera", FakeCamera)
    monkeypatch.setattr(benchmark, "Engine", FakeEngine)
    assert benchmark.main(0.2) == 0
    out = capsys.readouterr().out
    for step in ("camera read + flip", "hand tracking + gestures", "JPEG preview", "whole frame"):
        assert step in out
    assert FakeEngine.closed


def test_benchmark_says_when_the_camera_is_unavailable(monkeypatch, capsys):
    FakeCamera.fail_open = True
    monkeypatch.setattr(benchmark, "Camera", FakeCamera)
    assert benchmark.main(0.2) == 1
    assert "Camera problem" in capsys.readouterr().out
    FakeCamera.fail_open = False
