import base64
import sys
import threading
import time

import cv2

from gestures import GestureReader

WIDTH, HEIGHT = 1280, 720
JPEG_QUALITY = 75


class CameraStream:
    def __init__(self, camera_index=0):
        self.camera_index = camera_index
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

    def _run(self, stop):
        # A previous session may still be shutting down (the page left and came back quickly).
        # Wait for it to give the webcam back instead of fighting it for the camera.
        if not self._device.acquire(timeout=5):
            self.error = "The camera is still shutting down. Please try again."
            return
        try:
            self._capture(stop)
        except Exception as exc:        # never die silently: the page would wait forever
            if not stop.is_set():
                self.error = f"The camera stopped unexpectedly: {exc}"
        finally:
            self._device.release()

    def _capture(self, stop):
        from hand_tracking import HandTracker

        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.camera_index, backend)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        if not cap.isOpened():
            self.error = "Could not open the camera. Is another program using it?"
            return

        tracker = None
        try:
            tracker = HandTracker()
            reader = GestureReader()
            while not stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    if not stop.is_set():
                        self.error = "The camera stopped sending frames."
                    return
                frame = cv2.flip(frame, 1)                 
                tracker.find_hands(frame, draw=False)      
                self._publish(frame, tracker, reader)
        finally:
            cap.release()
            if tracker is not None:
                tracker.hands.close()

    def _publish(self, frame, tracker, reader):
        h, w = frame.shape[:2]
        landmarks = tracker.get_landmarks(frame)          

        hands, fingers = [], []
        if landmarks:
            hands.append([[round(x / w, 4), round(y / h, 4)] for _, x, y in landmarks]) 
            fingers.append(tracker.fingers_up(landmarks))

        gesture = reader.update(fingers[0] if fingers else None, time.monotonic())

        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not ok:
            return
        with self._lock:
            self._frame_id += 1
            if gesture["command"]:
                self._event = {"seq": self._event["seq"] + 1, "name": gesture["command"]}
            self._latest = {
                "type": "frame",
                "id": self._frame_id,
                "width": w,
                "height": h,
                "image": base64.b64encode(jpeg).decode("ascii"),
                "hands": hands,
                "fingers": fingers,
                "state": {"pose": gesture["pose"], "pen": gesture["pen"]},
            }