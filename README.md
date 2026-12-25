# AI Proctor — Interview & Exam Integrity Suite

[![CI](https://github.com/piyush1617ab/AI-Proctor-Web/actions/workflows/ci.yml/badge.svg)](https://github.com/piyush1617ab/AI-Proctor-Web/actions/workflows/ci.yml)

A ready-to-use **Chrome MV3 Extension + FastAPI Computer Vision Backend** for real-time technical interview and online assessment proctoring. Combines **YOLO26n** object detection, **MediaPipe Face Landmarker**, **Chrome browser telemetry** (tab switching, window focus loss, clipboard & fullscreen monitoring), **real-time Trust Score (0–100)** computation, and **exportable CSV/Markdown/JSON candidate reports**.

---

## Key Capabilities

- **Chrome MV3 Extension (`extension/`)**:
  - **Live Side Panel**: Embedded MJPEG camera stream, real-time Trust Score pill, live detection grid, and scrolling integrity event feed without leaving your interview tab.
  - **Universal Interview & Exam Overlay**: Non-intrusive floating status pill across **Google Meet, Zoom Web, Microsoft Teams, HackerRank, LeetCode, CodeSignal, CoderPad**, or any active tab when a session is running.
  - **Browser Telemetry**: Background service worker (`chrome.alarms` + `chrome.storage.local`) tracks `TAB_SWITCH` and `WINDOW_BLUR`, plus `CLIPBOARD_EVENT` and `FULLSCREEN_EXIT` in Strict Exam mode, with desktop notifications on `HIGH`-severity alerts and live action badge counters.
- **Interview vs. Strict Exam Modes**:
  - **`interview` mode**: Candidates are expected to speak—`POSSIBLE_TALKING` is logged as `INFO` with zero Trust Score penalty.
  - **`strict_exam` mode**: Enforces clipboard copy/paste, fullscreen exit, and talking penalties.
- **Computer Vision & Rule Engine (`detection/`, `proctoring/`)**:
  - **YOLO26n**: Multi-person detection (`MULTIPLE_PERSONS`), absence (`NO_PERSON`), `PHONE_DETECTED`, `BOOK_DETECTED`.
  - **MediaPipe Face Landmarker**: Face visibility, head pose direction (`FORWARD/LEFT/RIGHT/UP/DOWN`), frequent head movement, and lip-movement variance.
  - **Debounced Hold + Cooldown Engine**: Prevents noisy frame-level false alarms.
- **Trust Score & Exportable Reports (`proctoring/scoring.py`, `/api/report/{session_id}`)**:
  - Dynamic `0–100` Trust Score with verdicts (`HIGH_INTEGRITY`, `REVIEW_RECOMMENDED`, `FLAGGED`) and one-click **CSV / Markdown / JSON** report export.

---

## Architecture

```text
+-------------------------------------------------------------------+
| Chrome MV3 Extension (extension/)                                 |
|  - Popup (quick controls, mode, candidate name)                   |
|  - Side Panel (live MJPEG feed, trust score, event log, export)   |
|  - Service Worker (alarms, badge, tab-switch & window-blur hooks) |
|  - Content Script (floating status pill, visibility/clipboard)    |
+---------------------------------+---------------------------------+
                                  | HTTP + WebSocket (localhost:8000)
                                  v
+-------------------------------------------------------------------+
| FastAPI Backend (app.py)                                          |
|  - /api/session/{start,stop}  /api/browser-event  /api/report     |
|  - Pipeline Thread: OpenCV -> YOLO26n + MediaPipe -> RuleEngine   |
|  - Trust Score Engine (proctoring/scoring.py) -> JSON Event Store |
+-------------------------------------------------------------------+
```

---

## Quick Start

### 1. Backend Setup (Python 3.11+)
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
# source venv/bin/activate

pip install -r requirements.txt
python scripts/setup_models.py
uvicorn app:app --reload
```

### 2. Load the Chrome Extension
1. Open `chrome://extensions` in Google Chrome.
2. Enable **Developer mode** (top right).
3. Click **Load unpacked** and select the `extension/` folder.
4. Pin **AI Proctor** to your toolbar, enter the candidate name & mode (`Interview` or `Strict Exam`), and click **Start Proctoring** or **Live Side Panel**.

### 3. Web Dashboard
Open `http://127.0.0.1:8000/dashboard` for the full interviewer monitor, live WebSocket event feed, and CSV/Markdown report downloads.

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Backend health check & active session status |
| `GET` | `/api/status` | Live CV metrics, Trust Score, verdict, FPS |
| `POST` | `/api/session/start` | Start session (`{"candidate_name": "...", "mode": "interview"}`) |
| `POST` | `/api/session/stop` | Stop session and release webcam |
| `POST` | `/api/browser-event` | Ingest extension telemetry (`TAB_SWITCH`, `WINDOW_BLUR`, etc.) |
| `GET` | `/api/events` | List logged events (filterable by `?session_id=`) |
| `GET` | `/api/sessions` | Summary list of all recorded sessions with Trust Scores |
| `GET` | `/api/report/{session_id}` | Export report (`?format=json\|csv\|markdown`) |
| `GET` | `/video_feed` | Annotated MJPEG camera stream |
| `WS` | `/ws` | Real-time status + event stream (0.5s interval) |

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Privacy & Limitations

- All video processing runs **100% locally** on your machine; frames are never uploaded or saved to disk, and no microphone audio is recorded.
- Events are **indicators for human review** (not automated misconduct verdicts). YOLO26n COCO weights detect `person`, `cell phone`, and `book`—it does not detect earphones, smartwatches, or loose handwritten notes.
