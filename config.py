"""Central configuration. Tune thresholds here, nowhere else."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
YOLO_MODEL_PATH = BASE_DIR / "models" / "yolo26n.pt"
FACE_MODEL_PATH = BASE_DIR / "models" / "face_landmarker.task"
EVENTS_FILE = BASE_DIR / "data" / "events.json"

# Camera
CAMERA_INDEX = 0
FRAME_WIDTH, FRAME_HEIGHT = 640, 480

# YOLO
YOLO_CONFIDENCE = 0.45
INFERENCE_SIZE = 640
YOLO_EVERY_N_FRAMES = 2          # frame skipping: run YOLO on every 2nd frame
TARGET_CLASSES = ("person", "cell phone", "book")  # COCO names

# How long a condition must persist before an event is logged (seconds)
NO_PERSON_SECONDS = 2.0
MULTIPLE_PERSONS_SECONDS = 2.0
FACE_MISSING_THRESHOLD_SECONDS = 2.0
HEAD_AWAY_THRESHOLD_SECONDS = 2.0
PHONE_SECONDS = 1.0
BOOK_SECONDS = 1.5

# Minimum gap between two events of the same type
EVENT_COOLDOWN_SECONDS = 10.0
BROWSER_EVENT_COOLDOWN_SECONDS = 5.0

# Head direction (nose position ratios from landmarks; ~0.5 yaw / ~0.62 pitch when facing camera)
YAW_LEFT, YAW_RIGHT = 0.36, 0.64
PITCH_UP, PITCH_DOWN = 0.50, 0.76

# Mouth movement: std-dev of (lip gap / face height) over the window
MOUTH_WINDOW_SECONDS = 3.0
MOUTH_MOVEMENT_THRESHOLD = 0.008

# Frequent head movement: N direction changes within the window
HEAD_MOVEMENT_WINDOW_SECONDS = 8.0
HEAD_MOVEMENT_COUNT_THRESHOLD = 4

SEVERITY = {
    "NO_PERSON": "HIGH",
    "MULTIPLE_PERSONS": "HIGH",
    "PHONE_DETECTED": "HIGH",
    "TAB_SWITCH": "HIGH",
    "FULLSCREEN_EXIT": "HIGH",
    "DEVTOOLS_OPEN": "HIGH",
    "FACE_NOT_VISIBLE": "MEDIUM",
    "LOOKING_AWAY": "MEDIUM",
    "FREQUENT_HEAD_MOVEMENT": "MEDIUM",
    "WINDOW_BLUR": "MEDIUM",
    "CLIPBOARD_EVENT": "MEDIUM",
    "BOOK_DETECTED": "LOW",
    "POSSIBLE_TALKING": "LOW",
}

TRUST_SCORE_WEIGHTS = {
    "HIGH": 15,
    "MEDIUM": 7,
    "LOW": 3,
    "INFO": 0,
}

VALID_MODES = ("interview", "strict_exam")
