import base64
import sys
import threading
import time

import cv2

from camera import Camera, CameraError

WIDTH, HEIGHT = 1280, 720
JPEG_QUALITY = 75


class CameraStream:
    def __init__(self, camera_index=0, engine_factory=None):
        self.camera_index = camera_index
        self._engine_factory = engine_factory or self._default_engine
        self.error = None           
        self._lock = threading.Lock()
        self._clients = 0           
        self._thread = None
        self._stop = None           
        self._latest = None
        self._frame_id = 0
        self._device = threading.Lock()   # held while the webcam is open: one camera session at a time
        self._event = {"seq": 0, "name": None}    # the newest gesture command (undo / redo)

    def acquire(self):
        """A page wants frames. The first one switches the camera on."""
        with self._lock:
            self._clients += 1
            if self._thread is None or not self._thread.is_alive():
                self.error = None
                self._latest = None
                self._stop = threading.Event()
                self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
                self._thread.start()

    def release(self):
        """A page stopped. The last one switches the camera off (so the webcam light goes out)."""
        with self._lock:
            self._clients = max(0, self._clients - 1)
            if self._clients > 0 or self._thread is None:
                return
            thread, stop = self._thread, self._stop
            self._thread = None
        stop.set()
        thread.join(timeout=3)

    def latest(self):
        """The newest frame as a dict ready to send, or None if there is none yet."""
        with self._lock:
            return self._latest

    def event(self):
        """The newest gesture command. seq goes up by one for every new command, so each
        page can tell which ones it has already received."""
        with self._lock:
            return dict(self._event)

    @staticmethod
    def _default_engine(width, height):
        from engine import Engine        # loaded here: it needs MediaPipe
        return Engine(width, height)     # draw mode; no control over the computer

    def _run(self, stop):
        # A previous session may still be shutting down (the page left and came back quickly).
        # Wait for it to give the webcam back instead of fighting it for the camera.
        if not self._device.acquire(timeout=5):
            self.error = "The camera is still shutting down. Please try again."
            return
        try:
            self._capture(stop)
        except CameraError as exc:
            if not stop.is_set():
                self.error = str(exc)
        except Exception as exc:        # never die silently: the page would wait forever
            if not stop.is_set():
                self.error = f"The camera stopped unexpectedly: {exc}"
        finally:
            self._device.release()

    def _capture(self, stop):
        camera = Camera(self.camera_index, WIDTH, HEIGHT)
        camera.open()
        engine = None
        try:
            while not stop.is_set():
                frame = cv2.flip(camera.read(), 1)
                if engine is None:
                    engine = self._engine_factory(frame.shape[1], frame.shape[0])
                result = engine.process(frame, time.monotonic())
                self._publish(frame, result)
        finally:
            camera.release()
            if engine is not None:
                engine.close()

    def _publish(self, frame, result):
        h, w = frame.shape[:2]
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        with self._lock:
            for name in result["events"]:       # a command is never lost, even if the picture is
                self._event = {"seq": self._event["seq"] + 1, "name": name}
            if not ok:
                return
            self._frame_id += 1
            self._latest = {
                "type": "frame",
                "id": self._frame_id,
                "width": w,
                "height": h,
                "image": base64.b64encode(jpeg).decode("ascii"),
                "mode": result["mode"],
                "hands": result["hands"],
                "fingers": result["fingers"],
                "state": result["state"],
            }