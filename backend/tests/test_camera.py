import pytest

from camera import Camera, CameraError


def test_open_read_release(world):
    camera = Camera()
    camera.open()
    assert camera.read().shape == (360, 640, 3)
    camera.release()
    assert world["released"] and world["open_now"] == 0


def test_a_camera_that_cannot_open_raises_and_is_not_left_open(world):
    world["can_open"] = False
    with pytest.raises(CameraError, match="Could not open the camera"):
        Camera().open()
    assert world["open_now"] == 0


def test_a_camera_that_stops_sending_frames_raises(world):
    camera = Camera()
    camera.open()
    camera._cap.read = lambda: (False, None)
    with pytest.raises(CameraError, match="stopped sending frames"):
        camera.read()
    camera.release()


def test_reading_before_opening_raises(world):
    with pytest.raises(CameraError):
        Camera().read()


def test_release_can_be_called_twice_or_before_open(world):
    camera = Camera()
    camera.release()
    camera.open()
    camera.release()
    camera.release()
    assert world["open_now"] == 0
