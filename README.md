# AI Proctor | Local interview and exam prototype

This project explores how a FastAPI backend combines camera observations and browser events into a review timeline. Use synthetic scenarios and fictional identifiers only. The score is a hand-written rule output. It cannot establish misconduct, identity or suitability for a job.

## Start with a camera-free walkthrough

With Python 3.11+ and FastAPI, Pydantic, HTTPX, NumPy and OpenCV already available, run from the repository root

```bash
python -B -m unittest discover -s tests -p test_proctoring.py -v
```

HTTPX is a test dependency also installed by the CI workflow. The tests use FastAPI TestClient in process, replace the event path before application startup and use synthetic observations. They require no listening server, model weights, Chrome or camera. Do not run the model setup script for this walkthrough.

With Node.js 22 available, run `node tests/popup.test.cjs` and `node tests/content.test.cjs` to exercise the popup and page telemetry with simulated DOM, Chrome and HTTP APIs. The Python suite also runs a worker thread with a fake camera that raises on read. These checks do not validate Chrome or a camera driver.

1. Trace a phone observation through `proctoring/rules.py`. A one-second hold filters brief detections. A continuing signal can fire again after ten seconds.
2. Compare the same mouth movement in both modes. The raw event is LOW. Scoring counts it as INFO in interview mode (100 points remaining) and LOW in strict exam mode (97 remaining). The historical report test reloads the store after switching sessions.
3. Follow a browser event through `extension/content.js`, `background.js` and `app.py`. An active session requires its matching ID and a supported browser event. A repeated event of the same type within five seconds is ignored. The server supplies the description and severity.

## Scope and tradeoffs

- The Chrome overlay targets only the local `/exam` page on localhost or 127.0.0.1 at port 8000. The content script defers visible-page blur with a zero-delay timer. If the page hides before that callback, only TAB_SWITCH is sent. Blur while hidden is ignored. A later hide, separate demo tabs or other clients can still produce both penalties. The API cannot infer one physical action from two timestamps. Historical events are unchanged. Strict exam mode also reports copy/paste actions and fullscreen exits. The extension sends the event type and session ID without tab titles, URLs or clipboard contents. Older clients lacking the ID need updating.
- YOLO supplies object detections and MediaPipe supplies facial landmarks. Direction and mouth movement are heuristics. Rule confidence 1.0 indicates a triggered rule. It is not a calibrated probability. Missing frames, lighting and natural movement can distort results. An empty log scores 100 even if observation failed.
- Scores start at 100 and subtract 15, 7 or 3 per HIGH, MEDIUM or LOW event, floored at zero. Labels change at 80 and 50. Weights and thresholds have no demonstrated accuracy or fairness.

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

## Optional live demo prerequisites

The following setup involves package and model downloads. Starting a session opens a webcam. Keep the service on loopback in an isolated demo environment. Browser integration, model compatibility and hardware behavior require separate validation. Use one worker only.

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
4. Pin **AI Proctor** to your toolbar, enter a fictional alias & mode (`Interview` or `Strict Exam`), and click **Start Proctoring** or **Live Side Panel**.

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
| `GET` | `/api/events` | List logged events across sessions (filterable by `?session_id=`) |
| `GET` | `/api/sessions` | Summary list of sessions with stored events with Trust Scores |
| `GET` | `/api/report/{session_id}` | Export report (`?format=json\|csv\|markdown`) |
| `GET` | `/video_feed` | Annotated MJPEG camera stream |
| `WS` | `/ws` | Real-time status + event stream (0.5s interval) |

---

## Lifecycle and storage recovery

- Starting twice while active returns the existing session. Before opening the camera, the backend reserves the next number above both stored event IDs and the last reservation in `data/events.counter`. Failed starts can leave gaps. Empty sessions still have no historical report. Keep the counter with the event file when restoring a backup. Losing it can allow reuse of numbers absent from the event history.
- If startup raises, the backend restores the previous session metadata. Stop signals the worker and waits up to three seconds. If the worker is still alive, stop returns HTTP 503, browser event intake stops and a new start returns 409. Use **Retry Stop** in the extension popup (or `POST /api/session/stop`) after the worker exits to complete cleanup. A permanently blocked driver may require process shutdown. An in-flight write can still finish during shutdown.
- An unexpected worker exception or more than 100 consecutive missing frames ends monitoring, clears the preview and triggers a camera release attempt. Status reports `monitoring_failed` and `shutdown_pending`. Use **Retry Stop** to finish cleanup before restarting. A release error leaves cleanup pending. A read that never returns cannot trigger the missing-frame threshold. Individual frame-processing errors still follow the existing retry behavior.
- A new event file starts as `[]`. An existing blank file, malformed JSON, invalid basic event structure or invalid counter blocks normal use. Startup can fail or a running API request can return 503. Stop the process, retain the originals privately and restore a known-good pair before restarting. There is no automatic repair or migration.
- New events require a nonblank session ID, a configured event type and mode, text details and numeric confidence in [0, 1] before rounding. The server generates timestamps and severity. Non-finite JSON numbers can break reports and block reading the store until repaired. Legacy timestamp strings, unfamiliar labels, severity strings and missing confidence remain readable. No supported legacy format establishes tighter rules for these fields. Stored severity continues through the existing scoring rules.
- Writes use a unique temporary file in the same directory, flush and sync its contents, then replace the destination. Only successful event writes enter the live queue. The two files are independent. There is no cross-file transaction, directory sync or power-loss guarantee. Interrupted writes may leave temporary files.
- Regression tests simulate failed startup, delayed shutdown, duplicate requests, counter reload, invalid files and write errors. They do not exercise a physical device, thread scheduling under load, filesystem crashes or multi-process writers.

## Privacy and remaining work

- No authentication or per-session access control. Anyone able to reach the service may access reports, status and live video or control sessions. Removing wildcard CORS does not protect WebSockets or authenticate clients. Session IDs are predictable. Do not expose the service or use real participant data.
- The pipeline keeps annotated JPEGs in memory and streams them to clients. Event timestamps, session IDs, modes, descriptions and scores derived from events can reveal behavior. The JSON store (`data/events.json`), any legacy corruption backups and downloaded reports have no automatic expiry. The dashboard loads historical events. Exports can include the current alias. Treat old free-text exports as untrusted.
- New events store mode without a candidate name. Older records missing mode default to interview for historical scoring. Original mode cannot be recovered from those records. The extension no longer saves names or full status snapshots. Existing browser storage and historical files are unchanged.
- Each append scores the session from the same event list written to disk. The status lock prevents a delayed, lower-count summary from overwriting a newer one. Frame updates merge observation fields without rescoring. This assumes a single process and append-only history during a session. The whole file is still rewritten per event and the live queue grows for the process lifetime. Status and feed delivery are not a single transaction. Camera events lost during write errors are not automatically replayed.
- Separately verify Chrome permissions, overlay scope, polling delays and duplicate blur/visibility signals. Measure false alerts and missed events on labeled, consented evaluation material before making any performance claims.
