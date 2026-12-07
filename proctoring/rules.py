"""Rule engine: turns per-frame observations into debounced events."""
from collections import deque
from dataclasses import dataclass
from typing import Optional

import numpy as np

import config


@dataclass
class Observation:
    person_count: int
    face_visible: bool
    direction: Optional[str]
    mouth_ratio: Optional[float]
    phone_conf: float   # 0 if no phone
    book_conf: float    # 0 if no book


class Hold:
    """Fires once when a condition has been true for `hold` seconds, then waits `cooldown`."""

    def __init__(self, hold: float, cooldown: float):
        self.hold, self.cooldown = hold, cooldown
        self.since: Optional[float] = None
        self.last = float("-inf")

    def update(self, active: bool, now: float) -> bool:
        if not active:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        if now - self.since >= self.hold and now - self.last >= self.cooldown:
            self.last = now
            return True
        return False


class RuleEngine:
    def __init__(self):
        cd = config.EVENT_COOLDOWN_SECONDS
        self.holds = {
            "NO_PERSON": Hold(config.NO_PERSON_SECONDS, cd),
            "MULTIPLE_PERSONS": Hold(config.MULTIPLE_PERSONS_SECONDS, cd),
            "FACE_NOT_VISIBLE": Hold(config.FACE_MISSING_THRESHOLD_SECONDS, cd),
            "LOOKING_AWAY": Hold(config.HEAD_AWAY_THRESHOLD_SECONDS, cd),
            "PHONE_DETECTED": Hold(config.PHONE_SECONDS, cd),
            "BOOK_DETECTED": Hold(config.BOOK_SECONDS, cd),
            "POSSIBLE_TALKING": Hold(0.0, cd),   # sustained-ness comes from the mouth window
            "FREQUENT_HEAD_MOVEMENT": Hold(0.0, cd),
        }
        self.last_dir: Optional[str] = None
        self.changes: deque = deque()   # timestamps of direction changes
        self.mouth: deque = deque()     # (timestamp, ratio)
        self.possible_talking = False

    def update(self, now: float, o: Observation) -> list[tuple[str, float, str]]:
        """Return a list of (event_type, confidence, details). Rule-based events use confidence 1.0."""
        out: list[tuple[str, float, str]] = []

        def fire(name, active, conf, text):
            if self.holds[name].update(active, now):
                out.append((name, conf, text))

        # head movement history
        if o.face_visible and o.direction:
            if self.last_dir is not None and o.direction != self.last_dir:
                self.changes.append(now)
            self.last_dir = o.direction
        while self.changes and now - self.changes[0] > config.HEAD_MOVEMENT_WINDOW_SECONDS:
            self.changes.popleft()

        # mouth history
        if o.face_visible and o.mouth_ratio is not None:
            self.mouth.append((now, o.mouth_ratio))
        else:
            self.mouth.clear()
        while self.mouth and now - self.mouth[0][0] > config.MOUTH_WINDOW_SECONDS:
            self.mouth.popleft()
        span = self.mouth[-1][0] - self.mouth[0][0] if len(self.mouth) > 1 else 0
        self.possible_talking = (len(self.mouth) >= 8 and span >= config.MOUTH_WINDOW_SECONDS * 0.6
                                 and float(np.std([r for _, r in self.mouth])) > config.MOUTH_MOVEMENT_THRESHOLD)

        fire("NO_PERSON", o.person_count == 0, 1.0, "No person detected in camera frame")
        fire("MULTIPLE_PERSONS", o.person_count >= 2, 1.0, f"{o.person_count} persons detected in camera frame")
        fire("FACE_NOT_VISIBLE", not o.face_visible, 1.0, "Face not visible to the landmark model")
        fire("LOOKING_AWAY", o.face_visible and o.direction not in (None, "FORWARD"), 1.0,
             f"Head turned {o.direction} for over {config.HEAD_AWAY_THRESHOLD_SECONDS:g}s")
        fire("PHONE_DETECTED", o.phone_conf > 0, o.phone_conf, "Cell phone detected in camera frame")
        fire("BOOK_DETECTED", o.book_conf > 0, o.book_conf, "Book detected in camera frame")
        fire("POSSIBLE_TALKING", self.possible_talking, 1.0, "Sustained mouth movement (may not be talking)")
        fire("FREQUENT_HEAD_MOVEMENT", len(self.changes) >= config.HEAD_MOVEMENT_COUNT_THRESHOLD, 1.0,
             f"{len(self.changes)} direction changes in {config.HEAD_MOVEMENT_WINDOW_SECONDS:g}s")
        return out
