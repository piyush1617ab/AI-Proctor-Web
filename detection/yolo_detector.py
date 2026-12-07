import logging
from dataclasses import dataclass

import config

log = logging.getLogger("proctor.yolo")


@dataclass
class Detection:
    label: str
    conf: float
    box: tuple  # x1, y1, x2, y2


class YoloDetector:
    """Pretrained YOLO (no training). Uses GPU if available, else CPU."""

    def __init__(self):
        if not config.YOLO_MODEL_PATH.exists():
            raise FileNotFoundError(
                f"YOLO model not found at {config.YOLO_MODEL_PATH}. Run: python scripts/setup_models.py"
            )
        import torch
        from ultralytics import YOLO

        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.model = YOLO(str(config.YOLO_MODEL_PATH))
        names = self.model.names
        self.class_ids = [i for i, n in names.items() if n in config.TARGET_CLASSES]
        missing = set(config.TARGET_CLASSES) - {names[i] for i in self.class_ids}
        if missing:
            log.warning("Model has no classes: %s", missing)
        log.info("YOLO loaded on device=%s classes=%s", self.device, self.class_ids)

    def detect(self, frame) -> list[Detection]:
        res = self.model.predict(frame, imgsz=config.INFERENCE_SIZE, conf=config.YOLO_CONFIDENCE,
                                 classes=self.class_ids, device=self.device, verbose=False)[0]
        out = []
        for b in res.boxes:
            x1, y1, x2, y2 = (int(v) for v in b.xyxy[0].tolist())
            out.append(Detection(self.model.names[int(b.cls[0])], float(b.conf[0]), (x1, y1, x2, y2)))
        return out
