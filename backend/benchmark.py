"""Measures how long each step of the tracking loop takes on THIS computer, with the real webcam and MediaPipe.

Run it from this folder (stop server.py first, only one program can use the webcam):

    python benchmark.py            # 10 seconds
    python benchmark.py 30         # 30 seconds

It never touches the mouse, volume or keyboard (the engine gets no system object). It prints, for each step,
the average and the slowest 1% of frames in milliseconds. 30 frames per second leaves 33 ms for everything.
"""
import statistics
import sys
import time

import cv2

from camera import Camera, CameraError
from engine import Engine

WIDTH, HEIGHT = 1280, 720


def summary(name, values):
    values = sorted(values)
    p99 = values[min(len(values) - 1, int(len(values) * 0.99))]
    print(f"  {name:<26} average {statistics.mean(values):6.1f} ms   slowest 1%: {p99:6.1f} ms")


def main(seconds=10.0):
    camera = Camera(0, WIDTH, HEIGHT)
    try:
        camera.open()
    except CameraError as exc:
        print(f"Camera problem: {exc}")
        return 1
    engine = None
    steps = {"camera read + flip": [], "hand tracking + gestures": [], "JPEG preview": [], "whole frame": []}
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
    return 0


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 10.0))
