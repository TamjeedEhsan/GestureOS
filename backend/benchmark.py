"""Measures how long each step of the tracking loop takes on THIS computer, with the real webcam and MediaPipe.

Run it from this folder (stop server.py first, only one program can use the webcam):

    python benchmark.py            # 10 seconds
    python benchmark.py 30         # 30 seconds
    python benchmark.py camera     # how many pictures per second the webcam itself delivers, in a few settings

It never touches the mouse, volume or keyboard (the engine gets no system object). It prints, for each step,
the average and the slowest 1% of frames in milliseconds. 30 frames per second leaves 33 ms for everything.
"""
import statistics
import sys
import time

import cv2

from camera import Camera, CameraError
from engine import Engine
from hand_tracking import HandTracker

WIDTH, HEIGHT = 1280, 720


def summary(name, values):
    values = sorted(values)
    p99 = values[min(len(values) - 1, int(len(values) * 0.99))]
    print(f"  {name:<26} average {statistics.mean(values):6.1f} ms   slowest 1%: {p99:6.1f} ms")


# (name, frame width, frame height, picture format or None, fps request or None)
CAMERA_SETTINGS = [
    ("1280x720, webcam default", 1280, 720, None, None),
    ("1280x720, ask for 30 fps", 1280, 720, None, 30),
    ("1280x720, MJPG, 30 fps", 1280, 720, "MJPG", 30),
    ("640x480, webcam default", 640, 480, None, None),
    ("640x480, MJPG, 30 fps", 640, 480, "MJPG", 30),
]


def camera_rates(seconds=3.0, index=0):
    """Reads the webcam alone (no tracking) in several settings and prints how many pictures per second it delivers.
    If this is low, the camera is the limit and no change to the tracking code can help."""
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    for name, width, height, fourcc, fps in CAMERA_SETTINGS:
        cap = cv2.VideoCapture(index, backend)
        try:
            if not cap.isOpened():
                print(f"  {name:<28} could not open the camera")
                return 1
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            if fourcc:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
            if fps:
                cap.set(cv2.CAP_PROP_FPS, fps)
            for _ in range(5):                      # let the camera settle (exposure, format change)
                cap.read()
            count, start = 0, time.perf_counter()
            while time.perf_counter() - start < seconds:
                ok, _ = cap.read()
                count += 1 if ok else 0
            actual = f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}"
            print(f"  {name:<28} {count / (time.perf_counter() - start):5.1f} pictures/s   (got {actual})")
        finally:
            cap.release()
    return 0


def breakdown(frames):
    """Splits the hand tracking step: picture conversion, MediaPipe itself, and MediaPipe on a smaller picture."""
    tracker = HandTracker()
    parts = {"BGR to RGB (full size)": [], "MediaPipe (full size)": [], "resize to 640 wide": [], "MediaPipe (640 wide)": []}
    try:
        for frame in frames:
            t0 = time.perf_counter()
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            t1 = time.perf_counter()
            tracker.hands.process(rgb)
            t2 = time.perf_counter()
            small = cv2.resize(frame, (640, int(frame.shape[0] * 640 / frame.shape[1])), interpolation=cv2.INTER_AREA)
            t3 = time.perf_counter()
            tracker.hands.process(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
            t4 = time.perf_counter()
            for name, value in zip(parts, ((t1 - t0), (t2 - t1), (t3 - t2), (t4 - t3))):
                parts[name].append(value * 1000)
    finally:
        tracker.close()
    return parts


def main(seconds=10.0):
    camera = Camera(0, WIDTH, HEIGHT)
    try:
        camera.open()
    except CameraError as exc:
        print(f"Camera problem: {exc}")
        return 1
    engine = None
    steps = {"camera read + flip": [], "hand tracking + gestures": [], "JPEG preview": [], "whole frame": []}
    samples = []
    try:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            t0 = time.perf_counter()
            frame = cv2.flip(camera.read(), 1)
            t1 = time.perf_counter()
            if engine is None:
                engine = Engine(frame.shape[1], frame.shape[0])   # no system object: it cannot act on the computer
            engine.process(frame, time.monotonic())
            t2 = time.perf_counter()
            cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
            t3 = time.perf_counter()
            for name, value in zip(steps, ((t1 - t0), (t2 - t1), (t3 - t2), (t3 - t0))):
                steps[name].append(value * 1000)
            if len(samples) < 60:
                samples.append(frame)
    except CameraError as exc:
        print(f"The camera stopped: {exc}")
    finally:
        camera.release()
        if engine is not None:
            engine.close()
    frames = len(steps["whole frame"])
    if frames < 10:
        print("Too few frames to measure.")
        return 1
    print(f"{frames} frames in {seconds:.0f} s")
    for name, values in steps.items():
        summary(name, values)
    print(f"  that is {frames / seconds:.1f} frames per second when the steps run one after another")
    if len(samples) >= 10:
        print("What hand tracking is made of (the same frames, measured separately):")
        for name, values in breakdown(samples[10:]).items():
            summary(name, values)
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "camera":
        print("What the webcam delivers on its own:")
        sys.exit(camera_rates())
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 10.0))
