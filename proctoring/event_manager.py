import json
import logging
import re
import threading
from datetime import datetime
from pathlib import Path

import config

log = logging.getLogger("proctor.events")


class EventManager:
    """Stores events in a JSON file. Tolerates missing, empty and corrupted files."""

    def __init__(self, path=config.EVENTS_FILE):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.recent: list[dict] = []   # events added since server start (for WebSocket push)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write([])

    def _read(self) -> list[dict]:
        try:
            text = self.path.read_text(encoding="utf-8").strip()
            data = json.loads(text) if text else []
            return data if isinstance(data, list) else []
        except FileNotFoundError:
            return []
        except json.JSONDecodeError:
            backup = self.path.with_suffix(".corrupt.json")
            self.path.replace(backup)
            log.error("events.json was corrupted; moved to %s and started fresh", backup)
            return []

    def _write(self, events: list[dict]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(events, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, session_id: str, event_type: str, confidence: float, details: str) -> dict:
        event = {
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "event_type": event_type,
            "severity": config.SEVERITY.get(event_type, "INFO"),
            "confidence": round(float(confidence), 2),
            "details": details,
        }
        with self.lock:
            events = self._read()
            events.append(event)
            self._write(events)
            self.recent.append(event)
        log.info("EVENT %s %s", event_type, event["severity"])
        return event

    def all(self, session_id: str | None = None) -> list[dict]:
        with self.lock:
            events = self._read()
        return [e for e in events if session_id is None or e.get("session_id") == session_id]

    def since(self, cursor: int):
        with self.lock:
            return self.recent[cursor:], len(self.recent)

    def cursor(self) -> int:
        return len(self.recent)

    def max_session_number(self) -> int:
        nums = [int(m.group(1)) for e in self.all() if (m := re.match(r"PROCTOR-(\d+)$", str(e.get("session_id"))))]
        return max(nums, default=0)
