import time

import config


class SessionManager:
    """Tracks the current proctoring session. IDs: PROCTOR-001, PROCTOR-002, ..."""

    def __init__(self, last_number: int = 0):
        self.counter = last_number
        self.active = False
        self.session_id: str | None = None
        self.started_at: float | None = None
        self.candidate_name: str = "Candidate"
        self.mode: str = "interview"

    def start(self, candidate_name: str | None = None, mode: str = "interview",
              *, reserved_number: int | None = None) -> str:
        if reserved_number is not None and reserved_number <= self.counter:
            raise ValueError("Session numbers must increase")
        self.counter = reserved_number if reserved_number is not None else self.counter + 1
        self.session_id = f"PROCTOR-{self.counter:03d}"
        self.started_at = time.time()
        self.candidate_name = (candidate_name or "Candidate").strip() or "Candidate"
        self.mode = mode if mode in config.VALID_MODES else "interview"
        self.active = True
        return self.session_id

    def stop(self) -> None:
        self.active = False
