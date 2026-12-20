"""The webcam, and nothing else: open it, read frames, give it back."""
import sys

import cv2


class CameraError(Exception):
    """The camera could not be opened, or stopped working. str(error) is meant for the user."""


class Camera:
    def __init__(self, index=0, width=1280, height=720, fps=None):
        self.index, self.width, self.height, self.fps = index, width, height, fps
        self._cap = None

    def open(self):
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.index, backend)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if self.fps:
            cap.set(cv2.CAP_PROP_FPS, self.fps)
        if not cap.isOpened():
            cap.release()
            raise CameraError("Could not open the camera. Is another program using it?")
        self._cap = cap

    def read(self):
        """The next frame (a BGR picture). Raises CameraError if the camera has stopped."""
        if self._cap is None:
            raise CameraError("The camera is not open.")
        ok, frame = self._cap.read()
        if not ok:
            raise CameraError("The camera stopped sending frames.")
        return frame

    def release(self):
        """Give the webcam back. Safe to call more than once."""
        cap, self._cap = self._cap, None
        if cap is not None:
            cap.release()
