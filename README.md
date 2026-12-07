# AI-Based Online Exam Proctoring System (college prototype)

A local web app that uses the laptop webcam, YOLO and MediaPipe to log **suspicious-looking events for human review**.
It never decides that anyone is cheating, and it can produce false positives.

## Features (all implemented from real detection output)
Live annotated camera (MJPEG), person count, face visibility, approximate head direction (FORWARD/LEFT/RIGHT/UP/DOWN),
possible talking (lip-landmark movement), frequent head movement, phone and book detection, debounced timestamped events
in `data/events.json`, WebSocket live dashboard, mock exam page, Chrome MV3 extension (popup + status panel).

## Architecture
```
Chrome extension / Exam page / Dashboard  <--HTTP + WebSocket-->  FastAPI
FastAPI thread: OpenCV webcam -> YOLO26n + MediaPipe Face Landmarker -> Rule engine -> Event manager (JSON)
```
The backend owns the camera. The extension is only a UI/session-control client (no Python, no `.pt` in the browser).

## Installation (Windows, Python 3.11)
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python scripts/setup_models.py
```
Linux/macOS: `source venv/bin/activate` instead of the activate line.

## Model setup
`scripts/setup_models.py` checks/downloads `models/yolo26n.pt` (Ultralytics official) and
`models/face_landmarker.task` (official MediaPipe model bundle, not a `.pt`). If a download fails it prints manual
instructions. The app shows a clear error on Start if either file is missing. GPU is used automatically if PyTorch sees CUDA.

## Running
```bash
uvicorn app:app --reload
```
Open http://127.0.0.1:8000/exam and http://127.0.0.1:8000/dashboard, then press **Start session** on the dashboard
(or in the extension popup). If `--reload` restarts the server mid-session, click Start again.

## Chrome extension
1. Open `chrome://extensions`  2. Enable Developer mode  3. Load unpacked -> choose the `extension` folder
4. Start the backend  5. Open the exam page (a status strip appears bottom-left)  6. Use the popup to start/stop.

## API
```
GET  /api/status          live status JSON
GET  /api/events          all events (optional ?session_id=PROCTOR-001)
POST /api/session/start   starts camera + session
POST /api/session/stop    stops session, releases camera, keeps events
GET  /video_feed          MJPEG annotated stream
WS   /ws                  status + new events every 0.5s
```

## Pretrained model limitations
YOLO26n (COCO) can detect `person`, `cell phone`, `book`. It **cannot** reliably detect loose paper, notes,
headphones/earphones, smartwatches or hidden devices; those are not implemented and not shown as detections.
- Head pose is approximate (landmark ratios, tunable in `config.py` - check them on your own face/camera).
- Mouth movement is only an indicator; it does not prove talking. Looking away is only an indicator.
- Multiple-person detection may fire on posters, photos or reflections.
- Poor lighting and occlusion (masks, hands, glasses glare) reduce face-landmark quality.
- Rule-based events (everything except phone/book) log confidence 1.0, meaning "rule triggered", not model certainty.
- This is a prototype and must not be the sole basis for academic misconduct decisions.

## Privacy
Camera use needs your permission and is visible (live preview). Processing is local; frames are not uploaded and not
saved. No microphone, no covert recording. Only event metadata is stored in `data/events.json`.

## Key settings (`config.py`)
`YOLO_CONFIDENCE`, `INFERENCE_SIZE`, `YOLO_EVERY_N_FRAMES` (speed), `*_SECONDS` (how long a condition must last),
`EVENT_COOLDOWN_SECONDS`, `YAW_*`/`PITCH_*` (direction thresholds), `MOUTH_MOVEMENT_THRESHOLD`, `SEVERITY`.

## Suggested demo
Normal (Person 1, Face Visible, FORWARD) -> turn head left 3s (LOOKING_AWAY) -> move out of frame
(NO_PERSON / FACE_NOT_VISIBLE) -> second person enters (MULTIPLE_PERSONS) -> hold up a phone (PHONE_DETECTED)
-> look left/right repeatedly (FREQUENT_HEAD_MOVEMENT).

## Testing checklist
- Camera: starts on Start, light turns off on Stop, dashboard shows image.
- YOLO: person box appears; phone/book boxes when shown.
- Face: visible/missing; LEFT/RIGHT/UP/DOWN labels match your movement (adjust thresholds if not).
- Events: one event per occurrence, cooldown respected, timestamps correct, session ID increments, file persists after restart.
- API: `/api/status`, `/api/events`, start, stop, `/ws` (browser devtools -> Network -> WS).
- UI: exam page navigation/timer, dashboard live updates and event log.
- Extension: loads, popup shows backend state, start/stop work, panel appears on `/exam`.

## Troubleshooting
- **Camera unavailable**: close Zoom/Teams/browser tabs using it; allow camera access in OS privacy settings; try `CAMERA_INDEX = 1`.
- **Model not found**: run `python scripts/setup_models.py`.
- **MediaPipe model missing**: download `face_landmarker.task` into `models/` (see script output).
- **Slow / CPU**: raise `YOLO_EVERY_N_FRAMES`, lower `INFERENCE_SIZE` (e.g. 320); install CUDA PyTorch for GPU.
- **WebSocket errors**: backend not running or port differs from 8000; dashboard auto-retries every 2s.
- **Extension "Not reachable"**: start uvicorn on 127.0.0.1:8000 and reload the extension.
