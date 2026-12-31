import json
import logging
import os
import re
import threading
from datetime import datetime
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

import config
from proctoring.scoring import compute_trust_score

log = logging.getLogger("proctor.events")


class StorageError(RuntimeError):
    """Stored data could not be read safely."""


def _atomic_write(path: Path, value) -> None:
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=path.name + ".", suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            json.dump(value, stream, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _finite_float(value: str) -> float:
    number = float(value)
    if not isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


class EventManager:
    """Single-process JSON store. Invalid input requires explicit recovery."""

    def __init__(self, path=None):
        self.path = Path(path if path is not None else config.EVENTS_FILE)
        self.counter_path = self.path.with_suffix(".counter")
        self.lock = threading.Lock()
        self.recent: list[dict] = []   # events added since server start (for WebSocket push)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write([])

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"),
                              parse_float=_finite_float, parse_constant=_finite_float)
        except (ValueError, OSError) as exc:
            raise StorageError("Cannot read event history") from exc
        required = ("session_id", "timestamp", "event_type", "severity", "details")
        if not isinstance(data, list) or any(
            not isinstance(row, dict)
            or any(not isinstance(row.get(key), str) for key in required)
            or row.get("mode", "interview") not in config.VALID_MODES
            for row in data
        ):
            raise StorageError("Invalid event history structure")
        return data

    def _write(self, events: list[dict]) -> None:
        _atomic_write(self.path, events)

    def reserve_session_number(self, current: int) -> int:
        with self.lock:
            number = max(current, self._max_number()) + 1
            _atomic_write(self.counter_path, number)
            return number

    def add(self, session_id: str, event_type: str, confidence: float, details: str, *, mode: str = "interview") -> dict:
        event, _ = self.add_with_summary(session_id, event_type, confidence, details, mode=mode)
        return event

    def add_with_summary(self, session_id: str, event_type: str, confidence: float,
                         details: str, *, mode: str) -> tuple[dict, dict]:
        # Validate before rounding. Historical rows retain their original labels and weights.
        if (not isinstance(session_id, str) or not session_id.strip()
                or not isinstance(event_type, str) or event_type not in config.SEVERITY
                or not isinstance(details, str) or mode not in config.VALID_MODES
                or type(confidence) not in (float, int) or not 0 <= confidence <= 1):
            raise ValueError("Invalid event fields")
        event = {
            "session_id": session_id,
            "mode": mode,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "event_type": event_type,
            "severity": config.SEVERITY[event_type],
            "confidence": round(float(confidence), 2),
            "details": details,
        }
        with self.lock:
            events = self._read()
            events.append(event)
            summary = compute_trust_score([e for e in events if e["session_id"] == session_id], mode)
            self._write(events)
            self.recent.append(event)
        log.info("EVENT %s %s", event_type, event["severity"])
        return event, summary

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
        with self.lock:
            return self._max_number()

    def _max_number(self) -> int:
        try:
            counter = json.loads(self.counter_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            counter = 0
        except (ValueError, OSError) as exc:
            raise StorageError("Cannot read session counter") from exc
        if type(counter) is not int or counter < 0:
            raise StorageError("Invalid session counter")
        nums = [int(m.group(1)) for e in self._read() if (m := re.match(r"PROCTOR-(\d+)$", str(e.get("session_id"))))]
        return max(counter, max(nums, default=0))
