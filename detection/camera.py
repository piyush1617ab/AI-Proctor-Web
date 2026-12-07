import logging
import os

import cv2

import config

log = logging.getLogger("proctor.camera")


class Camera:
    """Thin OpenCV webcam wrapper. Frames are mirrored so LEFT/RIGHT match what the user sees."""

    def __init__(self, index: int = config.CAMERA_INDEX):
        self.index = index
        self.cap = None
        self.failures = 0  # consecutive failed reads

    def open(self) -> None:
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        self.cap = cv2.VideoCapture(self.index, backend)
        if not self.cap.isOpened():
            self.release()
            raise RuntimeError(
                f"Cannot open camera {self.index}. Close other apps using it, "
                "check OS camera permissions, or change CAMERA_INDEX in config.py."
            )
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
        log.info("Camera %s opened", self.index)

    def read(self):
        """Return a mirrored BGR frame, or None on a (temporary) read failure."""
        if self.cap is None:
            return None
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.failures += 1
            return None
        self.failures = 0
        return cv2.flip(frame, 1)

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            log.info("Camera released")
