"""Checks / downloads the two model files. Run from the project root: python scripts/setup_models.py"""
import shutil
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
MODELS.mkdir(exist_ok=True)
# Official MediaPipe Face Landmarker bundle (see ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker)
FACE_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
            "face_landmarker/float16/1/face_landmarker.task")


def setup_yolo() -> bool:
    dest = MODELS / "yolo26n.pt"
    if dest.exists():
        print("[ok] YOLO model present:", dest)
        return True
    try:
        from ultralytics import YOLO
        YOLO("yolo26n.pt")  # Ultralytics downloads its official checkpoint
        for cand in (Path("yolo26n.pt"), ROOT / "yolo26n.pt"):
            if cand.exists():
                shutil.move(str(cand), dest)
                print("[ok] YOLO model downloaded to", dest)
                return True
    except Exception as exc:
        print("[error] YOLO download failed:", exc)
    print("[missing] Get yolo26n.pt from https://docs.ultralytics.com/models/yolo26/ and put it in models/")
    return False


def setup_face() -> bool:
    dest = MODELS / "face_landmarker.task"
    if dest.exists():
        print("[ok] Face Landmarker present:", dest)
        return True
    try:
        print("Downloading Face Landmarker from the official MediaPipe source...")
        urllib.request.urlretrieve(FACE_URL, dest)
        print("[ok] Saved", dest)
        return True
    except Exception as exc:
        dest.unlink(missing_ok=True)
        print("[error] Download failed:", exc)
        print("[missing] Download face_landmarker.task manually from the MediaPipe Face Landmarker docs"
              " page and put it in models/")
        return False


if __name__ == "__main__":
    ok = setup_yolo() & setup_face()
    print("\nAll models ready." if ok else "\nSome models are missing - see messages above.")
