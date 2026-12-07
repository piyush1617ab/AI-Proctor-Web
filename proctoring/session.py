import time


class SessionManager:
    """Tracks the current proctoring session. IDs: PROCTOR-001, PROCTOR-002, ..."""

    def __init__(self, last_number: int = 0):
        self.counter = last_number
        self.active = False
        self.session_id: str | None = None
        self.started_at: float | None = None

    def start(self) -> str:
        self.counter += 1
        self.session_id = f"PROCTOR-{self.counter:03d}"
        self.started_at = time.time()
        self.active = True
        return self.session_id

    def stop(self) -> None:
        self.active = False
