"""AI-Based Online Exam Proctoring System - FastAPI backend.

Run:  uvicorn app:app --reload
"""
import asyncio
import csv
import io
import logging
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager

import cv2
import numpy as np
from fastapi import Body, FastAPI, HTTPException, Query, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
from detection.camera import Camera
from detection.face_analyzer import FaceAnalyzer
from detection.yolo_detector import YoloDetector
from proctoring.event_manager import EventManager
from proctoring.rules import Observation, RuleEngine
from proctoring.scoring import compute_trust_score
from proctoring.session import SessionManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("proctor")

events = EventManager()
session = SessionManager(events.max_session_number())
_browser_cooldowns: dict[str, float] = defaultdict(lambda: float("-inf"))
_browser_lock = threading.Lock()

COLORS = {"person": (80, 170, 60), "cell phone": (50, 50, 220), "book": (30, 150, 230)}


class SessionStartRequest(BaseModel):
    candidate_name: str = "Candidate"
    mode: str = "interview"


class BrowserEventRequest(BaseModel):
    event_type: str
    details: str = ""
    url: str = ""
    source: str = "extension"


class SessionResponse(BaseModel):
    ok: bool
    session_id: str | None = None
    candidate_name: str = "Candidate"
    mode: str = "interview"
    message: str = ""


def _placeholder(text: str) -> bytes:
    img = np.full((480, 640, 3), 40, np.uint8)
    cv2.putText(img, text, (150, 245), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
    return cv2.imencode(".jpg", img)[1].tobytes()


PLACEHOLDER = _placeholder("Camera off")


class Pipeline:
    """Background thread: camera -> YOLO + MediaPipe -> rules -> events + annotated JPEG."""

    def __init__(self):
        self.yolo = None
        self.face = None
        self.camera: Camera | None = None
        self.thread: threading.Thread | None = None
        self.stop_flag = threading.Event()
        self.jpeg: bytes | None = None
        self.event_count = 0
        self.status = self.idle_status()

    def idle_status(self, error: str | None = None) -> dict:
        sid = session.session_id
        summary = compute_trust_score(events.all(sid) if sid else [], session.mode)
        return {"session_active": False, "session_id": sid, "started_at": None,
                "candidate_name": session.candidate_name, "mode": session.mode,
                "person_count": None, "face_visible": None, "phone_detected": None, "book_detected": None,
                "head_direction": None, "possible_talking": None,
                "risk_event_count": self.event_count, "trust_score": summary["score"],
                "verdict": summary["verdict"], "fps": 0.0, "error": error}

    def load_models(self) -> None:
        if self.yolo is None:
            self.yolo = YoloDetector()
        if self.face is None:
            self.face = FaceAnalyzer()

    def start(self, sid: str) -> None:
        self.load_models()
        cam = Camera()
        cam.open()
        self.camera = cam
        self.event_count = 0
        self.stop_flag.clear()
        self.thread = threading.Thread(target=self._run, args=(sid,), daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_flag.set()
        if self.thread:
            self.thread.join(timeout=3)
        if self.camera:
            self.camera.release()
        self.camera, self.thread, self.jpeg = None, None, None
        self.status = self.idle_status()

    def _run(self, sid: str) -> None:
        rules = RuleEngine()
        dets, n, fps, error = [], 0, 0.0, None
        t_prev = time.monotonic()
        while not self.stop_flag.is_set():
            frame = self.camera.read()
            if frame is None:
                if self.camera.failures > 100:
                    error = "Camera stopped returning frames"
                time.sleep(0.05)
                self.status = {**self.status, "error": error}
                continue
            try:
                now = time.monotonic()
                if n % config.YOLO_EVERY_N_FRAMES == 0:
                    dets = self.yolo.detect(frame)
                face = self.face.analyze(frame)
                persons = [d for d in dets if d.label == "person"]
                phone = max((d.conf for d in dets if d.label == "cell phone"), default=0.0)
                book = max((d.conf for d in dets if d.label == "book"), default=0.0)
                obs = Observation(len(persons), face.visible, face.direction, face.mouth_ratio, phone, book)
                for etype, conf, details in rules.update(now, obs):
                    events.add(sid, etype, conf, details)
                    self.event_count += 1
                self._draw(frame, dets, face)
                dt = now - t_prev
                t_prev = now
                fps = 0.9 * fps + 0.1 / dt if fps else 1.0 / max(dt, 1e-3)
                self.jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                error = None
                summary = compute_trust_score(events.all(sid), session.mode)
                self.status = {
                    "session_active": True, "session_id": sid, "started_at": session.started_at,
                    "candidate_name": session.candidate_name, "mode": session.mode,
                    "person_count": obs.person_count, "face_visible": face.visible,
                    "phone_detected": phone > 0, "book_detected": book > 0,
                    "head_direction": face.direction, "possible_talking": rules.possible_talking,
                    "risk_event_count": self.event_count, "trust_score": summary["score"],
                    "verdict": summary["verdict"], "fps": round(fps, 1), "error": None,
                }
            except Exception as exc:  # one bad frame must not kill the session
                log.exception("Frame processing failed")
                error = f"Frame processing error: {exc}"
                self.status = {**self.status, "error": error}
            n += 1

    @staticmethod
    def _draw(frame, dets, face) -> None:
        for d in dets:
            c = COLORS.get(d.label, (200, 200, 200))
            x1, y1, x2, y2 = d.box
            cv2.rectangle(frame, (x1, y1), (x2, y2), c, 2)
            cv2.putText(frame, f"{d.label} {d.conf:.2f}", (x1, max(y1 - 6, 12)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, 1, cv2.LINE_AA)
        h, w = frame.shape[:2]
        if face.visible and face.nose_xy:
            cv2.circle(frame, (int(face.nose_xy[0] * w), int(face.nose_xy[1] * h)), 3, (255, 255, 255), -1)
        label = f"Head: {face.direction}" if face.visible else "Face: not visible"
        cv2.putText(frame, label, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


pipeline = Pipeline()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    pipeline.stop()


app = FastAPI(title="AI Proctoring System", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static", StaticFiles(directory=config.BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return RedirectResponse("/exam")


@app.get("/exam")
def exam_page():
    return FileResponse(config.BASE_DIR / "templates" / "exam.html")


@app.get("/dashboard")
def dashboard_page():
    return FileResponse(config.BASE_DIR / "templates" / "dashboard.html")


@app.get("/api/health")
def api_health():
    return {"ok": True, "version": "2.0.0", "session_active": session.active, "session_id": session.session_id}


@app.get("/api/status")
def api_status():
    return pipeline.status


@app.get("/api/events")
def api_events(session_id: str | None = None):
    return events.all(session_id)


@app.post("/api/browser-event")
def api_browser_event(payload: BrowserEventRequest):
    if not session.active or not session.session_id:
        return {"ok": False, "logged": False, "message": "No active proctoring session"}
    etype = payload.event_type.strip().upper()
    if etype not in config.SEVERITY:
        raise HTTPException(status_code=400, detail=f"Unsupported browser event_type: {etype}")
    now = time.monotonic()
    with _browser_lock:
        if now - _browser_cooldowns[etype] < config.BROWSER_EVENT_COOLDOWN_SECONDS:
            return {"ok": True, "logged": False, "message": "Debounced by cooldown"}
        _browser_cooldowns[etype] = now
    detail = payload.details.strip() or f"Browser telemetry ({payload.source})"
    if payload.url:
        detail = f"{detail} [{payload.url[:80]}]"
    ev = events.add(session.session_id, etype, 1.0, detail)
    pipeline.event_count += 1
    summary = compute_trust_score(events.all(session.session_id), session.mode)
    pipeline.status = {
        **pipeline.status,
        "risk_event_count": pipeline.event_count,
        "trust_score": summary["score"],
        "verdict": summary["verdict"],
    }
    return {"ok": True, "logged": True, "event": ev, "trust_score": summary["score"], "verdict": summary["verdict"]}


@app.get("/api/sessions")
def api_sessions():
    grouped: dict[str, list[dict]] = defaultdict(list)
    for ev in events.all():
        sid = ev.get("session_id")
        if sid:
            grouped[sid].append(ev)
    out = []
    for sid in sorted(grouped.keys(), reverse=True):
        evs = grouped[sid]
        summary = compute_trust_score(evs, session.mode if sid == session.session_id else "interview")
        out.append({
            "session_id": sid,
            "event_count": len(evs),
            "trust_score": summary["score"],
            "verdict": summary["verdict"],
            "counts": summary["counts"],
            "first_event": evs[0].get("timestamp"),
            "last_event": evs[-1].get("timestamp"),
        })
    return out


@app.get("/api/report/{session_id}")
def api_report(session_id: str, format: str = Query("json", pattern="^(json|csv|markdown)$")):
    evs = events.all(session_id)
    if not evs and session_id != session.session_id:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    mode = session.mode if session_id == session.session_id else "interview"
    candidate = session.candidate_name if session_id == session.session_id else "Candidate"
    summary = compute_trust_score(evs, mode)
    report = {
        "session_id": session_id,
        "candidate_name": candidate,
        "mode": mode,
        "trust_score": summary["score"],
        "verdict": summary["verdict"],
        "severity_counts": summary["counts"],
        "event_breakdown": summary["breakdown"],
        "total_events": summary["total_events"],
        "events": evs,
    }
    if format == "json":
        return report
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["session_id", "timestamp", "event_type", "severity", "confidence", "details"])
        for e in evs:
            writer.writerow([e.get("session_id"), e.get("timestamp"), e.get("event_type"),
                             e.get("severity"), e.get("confidence"), e.get("details")])
        return PlainTextResponse(
            buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{session_id}_report.csv"'},
        )
    lines = [
        f"# Interview Proctoring Report: {session_id}",
        f"- **Candidate:** {candidate}",
        f"- **Mode:** {mode}",
        f"- **Trust Score:** {summary['score']}/100 ({summary['verdict']})",
        f"- **Total Events:** {summary['total_events']} (HIGH: {summary['counts']['HIGH']}, MEDIUM: {summary['counts']['MEDIUM']}, LOW: {summary['counts']['LOW']})",
        "",
        "| Timestamp | Event | Severity | Confidence | Details |",
        "|---|---|---|---|---|",
    ]
    for e in evs:
        lines.append(f"| {e.get('timestamp')} | {e.get('event_type')} | {e.get('severity')} | {e.get('confidence')} | {e.get('details')} |")
    return PlainTextResponse(
        "\n".join(lines) + "\n",
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{session_id}_report.md"'},
    )


@app.post("/api/session/start", response_model=SessionResponse)
def start_session(req: SessionStartRequest | None = Body(default=None)):
    if session.active:
        return SessionResponse(
            ok=True, session_id=session.session_id,
            candidate_name=session.candidate_name, mode=session.mode,
            message="Session already active",
        )
    cname = req.candidate_name if req else "Candidate"
    mode = req.mode if req else "interview"
    try:
        sid = session.start(candidate_name=cname, mode=mode)
        with _browser_lock:
            _browser_cooldowns.clear()
        pipeline.start(sid)
    except Exception as exc:
        session.stop()
        log.error("Could not start session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
    return SessionResponse(
        ok=True, session_id=sid,
        candidate_name=session.candidate_name, mode=session.mode,
        message="Session started",
    )


@app.post("/api/session/stop", response_model=SessionResponse)
def stop_session():
    sid = session.session_id
    cname = session.candidate_name
    mode = session.mode
    session.stop()
    pipeline.stop()
    return SessionResponse(ok=True, session_id=sid, candidate_name=cname, mode=mode, message="Session stopped")


@app.get("/video_feed")
def video_feed():
    def gen():
        while True:
            jpg = pipeline.jpeg or PLACEHOLDER
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.04)
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    cursor = events.cursor()
    try:
        while True:
            new, cursor = events.since(cursor)
            await ws.send_json({"type": "update", "status": pipeline.status, "new_events": new})
            await asyncio.sleep(0.5)
    except Exception:
        pass  # client disconnected
