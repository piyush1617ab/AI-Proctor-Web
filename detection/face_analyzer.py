import time
from dataclasses import dataclass
from typing import Optional

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

import config


@dataclass
class FaceResult:
    visible: bool
    direction: Optional[str] = None      # FORWARD / LEFT / RIGHT / UP / DOWN
    mouth_ratio: Optional[float] = None  # lip gap / face height
    nose_xy: Optional[tuple] = None      # normalized, for drawing


class FaceAnalyzer:
    """MediaPipe Face Landmarker in VIDEO mode (tracks across frames).

    Head direction is approximated from landmark geometry: where the nose tip sits between
    the cheeks (yaw) and between forehead and chin (pitch).
    """

    def __init__(self):
        if not config.FACE_MODEL_PATH.exists():
            raise FileNotFoundError(
                f"MediaPipe model not found at {config.FACE_MODEL_PATH}. Run: python scripts/setup_models.py"
            )
        opts = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(config.FACE_MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
        )
        self.landmarker = vision.FaceLandmarker.create_from_options(opts)
        self._t0 = time.monotonic()
        self._last_ts = -1

    def analyze(self, bgr) -> FaceResult:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts = max(int((time.monotonic() - self._t0) * 1000), self._last_ts + 1)  # must increase
        self._last_ts = ts
        res = self.landmarker.detect_for_video(image, ts)
        if not res.face_landmarks:
            return FaceResult(False)

        lm = res.face_landmarks[0]
        width = lm[454].x - lm[234].x           # cheek to cheek
        height = lm[152].y - lm[10].y           # forehead to chin
        if width < 1e-4 or height < 1e-4:
            return FaceResult(False)
        yaw = (lm[1].x - lm[234].x) / width
        pitch = (lm[1].y - lm[10].y) / height
        mouth = abs(lm[14].y - lm[13].y) / height

        if yaw < config.YAW_LEFT:
            direction = "LEFT"
        elif yaw > config.YAW_RIGHT:
            direction = "RIGHT"
        elif pitch < config.PITCH_UP:
            direction = "UP"
        elif pitch > config.PITCH_DOWN:
            direction = "DOWN"
        else:
            direction = "FORWARD"
        return FaceResult(True, direction, mouth, (lm[1].x, lm[1].y))

    def close(self) -> None:
        self.landmarker.close()
