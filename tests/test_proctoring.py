import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

# Allow running API tests in lightweight environments without mediapipe/ultralytics
for _mod, _cls in (
    ("detection.camera", "Camera"),
    ("detection.face_analyzer", "FaceAnalyzer"),
    ("detection.yolo_detector", "YoloDetector"),
):
    if _mod not in sys.modules:
        stub = types.ModuleType(_mod)
        setattr(stub, _cls, type(_cls, (), {}))
        sys.modules[_mod] = stub

import app as app_module
from proctoring.event_manager import EventManager
from proctoring.rules import Observation, RuleEngine
from proctoring.scoring import compute_trust_score
from proctoring.session import SessionManager


class TestScoring(unittest.TestCase):
    def test_empty_events_full_score(self):
        res = compute_trust_score([], mode="interview")
        self.assertEqual(res["score"], 100)
        self.assertEqual(res["verdict"], "HIGH_INTEGRITY")

    def test_interview_mode_ignores_talking_penalty(self):
        evs = [{"event_type": "POSSIBLE_TALKING", "severity": "LOW"}] * 5
        res_interview = compute_trust_score(evs, mode="interview")
        res_exam = compute_trust_score(evs, mode="strict_exam")
        self.assertEqual(res_interview["score"], 100)
        self.assertEqual(res_exam["score"], 85)

    def test_high_severity_flags_session(self):
        evs = [
            {"event_type": "PHONE_DETECTED", "severity": "HIGH"},
            {"event_type": "TAB_SWITCH", "severity": "HIGH"},
            {"event_type": "MULTIPLE_PERSONS", "severity": "HIGH"},
            {"event_type": "LOOKING_AWAY", "severity": "MEDIUM"},
        ]
        res = compute_trust_score(evs, mode="interview")
        self.assertEqual(res["score"], 48)
        self.assertEqual(res["verdict"], "FLAGGED")


class TestRuleEngine(unittest.TestCase):
    def test_hold_and_cooldown(self):
        engine = RuleEngine()
        obs_phone = Observation(1, True, "FORWARD", 0.01, 0.90, 0.0)
        self.assertEqual(engine.update(0.0, obs_phone), [])
        fired = engine.update(1.1, obs_phone)
        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0][0], "PHONE_DETECTED")
        # Within cooldown -> should not fire again
        self.assertEqual(engine.update(2.0, obs_phone), [])

    def test_no_person_threshold(self):
        engine = RuleEngine()
        obs = Observation(0, False, None, None, 0.0, 0.0)
        engine.update(0.0, obs)
        fired = engine.update(2.5, obs)
        types = [t for t, _, _ in fired]
        self.assertIn("NO_PERSON", types)
        self.assertIn("FACE_NOT_VISIBLE", types)


class TestEventAndSessionManagers(unittest.TestCase):
    def test_event_persistence_and_session_increment(self):
        with tempfile.TemporaryDirectory() as tmp:
            em = EventManager(Path(tmp) / "events.json")
            sm = SessionManager(em.max_session_number())
            sid = sm.start(candidate_name="Alice", mode="strict_exam")
            self.assertEqual(sid, "PROCTOR-001")
            self.assertEqual(sm.candidate_name, "Alice")
            self.assertEqual(sm.mode, "strict_exam")
            em.add(sid, "TAB_SWITCH", 1.0, "Switched tab")
            self.assertEqual(len(em.all(sid)), 1)
            self.assertEqual(em.max_session_number(), 1)


class TestFastAPIEndpoints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.events_path = Path(self.tmp.name) / "events.json"
        self.test_events = EventManager(self.events_path)
        self.test_session = SessionManager(0)
        self.p1 = patch.object(app_module, "events", self.test_events)
        self.p2 = patch.object(app_module, "session", self.test_session)
        self.p1.start()
        self.p2.start()
        self.client = TestClient(app_module.app)

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        self.tmp.cleanup()

    def test_health_and_status(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        s = self.client.get("/api/status")
        self.assertEqual(s.status_code, 200)
        self.assertIn("trust_score", s.json())

    def test_browser_event_and_report_export(self):
        # Inactive session should not log
        r_idle = self.client.post("/api/browser-event", json={"event_type": "TAB_SWITCH", "details": "Test"})
        self.assertEqual(r_idle.status_code, 200)
        self.assertFalse(r_idle.json()["logged"])

        # Activate session directly (without opening physical webcam)
        sid = self.test_session.start(candidate_name="Bob", mode="interview")
        with app_module._browser_lock:
            app_module._browser_cooldowns.clear()

        r_ok = self.client.post(
            "/api/browser-event",
            json={"event_type": "TAB_SWITCH", "details": "Switched to Google", "url": "https://google.com"},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(r_ok.json()["logged"])
        self.assertEqual(r_ok.json()["trust_score"], 85)

        # JSON report
        rep = self.client.get(f"/api/report/{sid}?format=json")
        self.assertEqual(rep.status_code, 200)
        self.assertEqual(rep.json()["candidate_name"], "Bob")
        self.assertEqual(rep.json()["total_events"], 1)

        # CSV & Markdown export
        csv_rep = self.client.get(f"/api/report/{sid}?format=csv")
        self.assertEqual(csv_rep.status_code, 200)
        self.assertIn("TAB_SWITCH", csv_rep.text)

        md_rep = self.client.get(f"/api/report/{sid}?format=markdown")
        self.assertEqual(md_rep.status_code, 200)
        self.assertIn("# Interview Proctoring Report", md_rep.text)


if __name__ == "__main__":
    unittest.main()
