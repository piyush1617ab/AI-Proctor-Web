"""AI-Based Online Exam Proctoring System - FastAPI backend.

Run:  uvicorn app:app --reload
"""
import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
from detection.camera import Camera
from detection.face_analyzer import FaceAnalyzer
from detection.yolo_detector import YoloDetector
from proctoring.event_manager import EventManager
from proctoring.rules import Observation, RuleEngine
from proctoring.session import SessionManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("proctor")

events = EventManager()
session = SessionManager(events.max_session_number())

COLORS = {"person": (80, 170, 60), "cell phone": (50, 50, 220), "book": (30, 150, 230)}


class SessionResponse(BaseModel):
    ok: bool
    session_id: str | None = None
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
        return {"session_active": False, "session_id": session.session_id, "started_at": None,
                "person_count": None, "face_visible": None, "phone_detected": None, "book_detected": None,
                "head_direction": None, "possible_talking": None,
                "risk_event_count": self.event_count, "fps": 0.0, "error": error}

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
                self.status = {
                    "session_active": True, "session_id": sid, "started_at": session.started_at,
                    "person_count": obs.person_count, "face_visible": face.visible,
                    "phone_detected": phone > 0, "book_detected": book > 0,
                    "head_direction": face.direction, "possible_talking": rules.possible_talking,
                    "risk_event_count": self.event_count, "fps": round(fps, 1), "error": None,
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


@app.get("/api/status")
def api_status():
    return pipeline.status


@app.get("/api/events")
def api_events(session_id: str | None = None):
    return events.all(session_id)


@app.post("/api/session/start", response_model=SessionResponse)
def start_session():
    if session.active:
        return SessionResponse(ok=True, session_id=session.session_id, message="Session already active")
    try:
        sid = session.start()
        pipeline.start(sid)
    except Exception as exc:
        session.stop()
        log.error("Could not start session: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
    return SessionResponse(ok=True, session_id=sid, message="Session started")


@app.post("/api/session/stop", response_model=SessionResponse)
def stop_session():
    sid = session.session_id
    session.stop()
    pipeline.stop()
    return SessionResponse(ok=True, session_id=sid, message="Session stopped")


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
