import json
import threading
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import config
import app as app_module
from proctoring.event_manager import EventManager, StorageError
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
    def test_invalid_new_fields_never_reach_storage_or_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EventManager(Path(tmp) / "events.json")
            valid = dict(session_id="PROCTOR-001", event_type="TAB_SWITCH",
                         confidence=1, details="fixture", mode="interview")
            for change in [
                {"confidence": value} for value in
                (-0.001, 1.001, True, "1", float("nan"), float("inf"))
            ] + [{"event_type": "UNKNOWN"}, {"mode": "invalid"}, {"details": None},
                 {"session_id": ""}]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    store.add(**{**valid, **change})
            self.assertEqual(store.all(), [])
            self.assertEqual(store.cursor(), 0)

    def test_nonfinite_history_is_left_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = EventManager(Path(tmp) / "events.json")
            row = store.add("PROCTOR-001", "TAB_SWITCH", 1, "fixture")
            for number in ("NaN", "Infinity", "1e999"):
                raw = json.dumps({**row, "confidence": "NUMBER"}).replace('"NUMBER"', number)
                store.path.write_text("[" + raw + "]")
                before = store.path.read_bytes()
                with self.assertRaises(StorageError):
                    store.all()
                self.assertEqual(store.path.read_bytes(), before)

    def test_invalid_history_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.json"
            store = EventManager(path)
            for raw in (b"", b"{", b"{}", b"[null]", b"[{}]", bytes([255])):
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    with self.assertRaises(StorageError):
                        store.add("PROCTOR-001", "TAB_SWITCH", 1, "fixture")
                    self.assertEqual(path.read_bytes(), raw)
                    self.assertEqual(store.cursor(), 0)

    def test_failed_replace_preserves_history_and_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.json"
            store = EventManager(path)
            store.add("PROCTOR-009", "TAB_SWITCH", 1, "fixture")
            before = path.read_bytes()
            with patch.object(Path, "replace", side_effect=OSError("simulated")):
                with self.assertRaises(OSError):
                    store.add("PROCTOR-009", "WINDOW_BLUR", 1, "fixture")
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(store.since(1), ([], 1))
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_counter_recovers_from_history_and_rejects_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.json"
            store = EventManager(path)
            store.add("PROCTOR-009", "TAB_SWITCH", 1, "fixture")
            self.assertEqual(store.reserve_session_number(0), 10)
            self.assertEqual(EventManager(path).reserve_session_number(0), 11)
            store.counter_path.write_text("false")
            with self.assertRaises(StorageError):
                store.reserve_session_number(0)
            self.assertEqual(store.counter_path.read_text(), "false")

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
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(config, "EVENTS_FILE", self.events_path))
        self.client = self.enterContext(TestClient(app_module.app))
        self.test_session = app_module.session

    def test_failed_start_releases_camera_and_restores_previous_session(self):
        pipeline = app_module.pipeline
        previous = self.test_session.start(mode="strict_exam")
        self.test_session.stop()
        pipeline.status = pipeline.idle_status()
        camera = Mock()
        camera.open.side_effect = RuntimeError("synthetic failure")
        with patch.object(pipeline, "load_models"), patch.object(pipeline, "_make_camera", return_value=camera):
            response = self.client.post("/api/session/start", json={})
        self.assertEqual(response.status_code, 500)
        camera.release.assert_called_once()
        self.assertFalse(self.test_session.active)
        self.assertEqual(self.test_session.session_id, previous)
        self.assertEqual(pipeline.status["session_id"], previous)
        self.assertIsNone(pipeline.thread)
        self.assertEqual(EventManager(self.events_path).max_session_number(), 2)

    def test_camera_read_failure_stops_monitoring_and_allows_cleanup(self):
        pipeline = app_module.pipeline
        camera = Mock()
        camera.read.side_effect = RuntimeError("private fixture text")
        with patch.object(pipeline, "load_models"), patch.object(pipeline, "_make_camera", return_value=camera):
            response = self.client.post("/api/session/start", json={})
            self.assertEqual(response.status_code, 200)
            pipeline.thread.join(timeout=2)
            self.assertFalse(pipeline.thread.is_alive())
        status = self.client.get("/api/status").json()
        self.assertFalse(status["session_active"])
        self.assertFalse(self.client.get("/api/health").json()["session_active"])
        self.assertTrue(status["monitoring_failed"])
        self.assertTrue(status["shutdown_pending"])
        self.assertNotIn("private fixture text", status["error"])
        self.assertIsNone(pipeline.jpeg)
        event = {"session_id": response.json()["session_id"], "event_type": "TAB_SWITCH"}
        self.assertFalse(self.client.post("/api/browser-event", json=event).json()["logged"])
        camera.release.assert_called_once()
        self.assertEqual(self.client.post("/api/session/stop").status_code, 200)
        camera.release.assert_called_once()
        self.assertFalse(self.client.get("/api/status").json()["shutdown_pending"])
        self.assertIsNone(pipeline.thread)

    def test_repeated_missing_frames_and_failed_release_are_retryable(self):
        pipeline = app_module.pipeline
        sid = self.test_session.start()
        camera = pipeline.camera = Mock()
        camera.read.return_value = None
        camera.failures = 101
        camera.release.side_effect = [RuntimeError(), RuntimeError(), None]
        pipeline.jpeg = b"old frame"
        pipeline._run(sid)
        self.assertIsNone(pipeline.jpeg)
        self.assertFalse(self.test_session.active)
        self.assertTrue(pipeline.status["monitoring_failed"])
        self.assertEqual(self.client.post("/api/session/stop").status_code, 503)
        self.assertTrue(pipeline.status["shutdown_pending"])
        self.assertEqual(self.client.post("/api/session/stop").status_code, 200)
        self.assertFalse(pipeline.status["shutdown_pending"])
        self.assertIsNone(pipeline.camera)

    def test_timed_out_stop_blocks_restart_until_retry(self):
        pipeline = app_module.pipeline
        self.test_session.start()
        worker = pipeline.thread = Mock()
        camera = pipeline.camera = Mock()
        worker.is_alive.return_value = True
        pipeline.jpeg = b"fixture"
        with patch.object(pipeline, "start") as start:
            self.assertEqual(self.client.post("/api/session/stop").status_code, 503)
            self.assertIsNone(pipeline.jpeg)
            camera.release.assert_not_called()
            status = self.client.get("/api/status").json()
            self.assertTrue(status["shutdown_pending"])
            self.assertFalse(status["session_active"])
            self.assertFalse(status["monitoring_failed"])
            self.assertFalse(self.test_session.active)
            self.assertEqual(self.client.post("/api/session/start").status_code, 409)
            start.assert_not_called()
            worker.is_alive.return_value = False
            for _ in range(2):
                self.assertEqual(self.client.post("/api/session/stop").status_code, 200)
            camera.release.assert_called_once()
            self.assertIsNone(pipeline.thread)
            self.assertFalse(self.client.get("/api/status").json()["shutdown_pending"])

    def test_empty_session_reservation_and_duplicate_start(self):
        with patch.object(app_module.pipeline, "start") as start:
            for _ in range(2):
                response = self.client.post("/api/session/start", json={})
                self.assertEqual(response.json()["session_id"], "PROCTOR-001")
            start.assert_called_once_with("PROCTOR-001")
            self.client.post("/api/session/stop")
        self.assertEqual(EventManager(self.events_path).max_session_number(), 1)
        self.assertEqual(app_module.events.all(), [])

    def test_storage_error_does_not_consume_browser_cooldown(self):
        sid = self.test_session.start()
        payload = {"session_id": sid, "event_type": "TAB_SWITCH"}
        with patch.object(app_module.events, "_write", side_effect=OSError("synthetic")):
            response = self.client.post("/api/browser-event", json=payload)
            self.assertEqual(response.status_code, 503)
        self.assertEqual(app_module.pipeline.status["risk_event_count"], 0)
        self.assertTrue(self.client.post("/api/browser-event", json=payload).json()["logged"])

    def test_browser_event_policy(self):
        sid = self.test_session.start()
        for kind, target, code in [
            ("PHONE_DETECTED", sid, 400),
            ("CLIPBOARD_EVENT", sid, 400),
            ("FULLSCREEN_EXIT", sid, 400),
            ("TAB_SWITCH", "PROCTOR-000", 409),
            ("TAB_SWITCH", None, 409),
        ]:
            with self.subTest(kind=kind, target=target):
                response = self.client.post("/api/browser-event", json={
                    "event_type": kind, "session_id": target,
                })
                self.assertEqual(response.status_code, code)
        self.assertEqual(app_module.events.all(), [])

    def test_strict_clipboard_debounce(self):
        sid = self.test_session.start(mode="strict_exam")
        payload = {"session_id": sid, "event_type": "CLIPBOARD_EVENT"}
        for expected in (True, False):
            response = self.client.post("/api/browser-event", json=payload)
            self.assertEqual(response.json()["logged"], expected)
        self.assertEqual(len(app_module.events.all()), 1)

    def test_historical_mode_survives_store_reload(self):
        sid = self.test_session.start(mode="strict_exam")
        app_module.events.add(sid, "POSSIBLE_TALKING", 1, "fixture", mode="strict_exam")
        self.test_session.stop()
        self.test_session.start(mode="interview")
        with patch.object(app_module, "events", EventManager(self.events_path)):
            report = self.client.get(f"/api/report/{sid}").json()
            self.assertEqual(report["mode"], "strict_exam")
            self.assertEqual(report["trust_score"], 97)
            self.assertEqual(self.client.get("/api/sessions").json()[0]["trust_score"], 97)

    def test_late_camera_summary_cannot_replace_newer_browser_score(self):
        sid = self.test_session.start()
        pipeline = app_module.pipeline
        pipeline.status = {**pipeline.idle_status(), "session_active": True}
        committed, resume = threading.Event(), threading.Event()
        append = app_module.events.add_with_summary

        def delay_first(*args, **kwargs):
            result = append(*args, **kwargs)
            if result[1]["total_events"] == 1:
                committed.set()
                self.assertTrue(resume.wait(5))
            return result

        with patch.object(app_module.events, "add_with_summary", side_effect=delay_first):
            with ThreadPoolExecutor(max_workers=1) as pool:
                camera = pool.submit(pipeline.record_event, sid, "BOOK_DETECTED", 0.8, "fixture")
                try:
                    self.assertTrue(committed.wait(5))
                    payload = {"session_id": sid, "event_type": "TAB_SWITCH"}
                    response = self.client.post("/api/browser-event", json=payload)
                    self.assertEqual(response.json()["trust_score"], 82)
                    pipeline._publish_frame(person_count=1, fps=12.0)
                finally:
                    resume.set()
                camera.result(timeout=5)
        status = self.client.get("/api/status").json()
        self.assertEqual(status["risk_event_count"], 2)
        self.assertEqual(status["trust_score"], 82)
        self.assertEqual(status["person_count"], 1)
        self.assertEqual(status["trust_score"], self.client.get(f"/api/report/{sid}").json()["trust_score"])

    def test_legacy_report_preserves_stored_severity_and_unknown_label(self):
        row = {"session_id": "PROCTOR-009", "timestamp": "2020-01-01T12:00:00",
               "event_type": "OLD_SIGNAL", "severity": "MEDIUM", "details": "fixture"}
        self.events_path.write_text(json.dumps([row]))
        before = self.events_path.read_bytes()
        report = self.client.get("/api/report/PROCTOR-009").json()
        self.assertEqual(report["events"], [row])
        self.assertEqual(report["trust_score"], 93)
        for fmt in ("csv", "markdown"):
            response = self.client.get(f"/api/report/PROCTOR-009?format={fmt}")
            self.assertIn("OLD_SIGNAL", response.text)
        self.assertEqual(self.events_path.read_bytes(), before)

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

        r_ok = self.client.post(
            "/api/browser-event",
            json={"event_type": "TAB_SWITCH", "session_id": sid, "details": "synthetic-title", "url": "https://example.invalid"},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(r_ok.json()["logged"])
        self.assertEqual(r_ok.json()["trust_score"], 85)

        for value in ("synthetic-title", "example.invalid"):
            self.assertNotIn(value, self.events_path.read_text())
            self.assertNotIn(value, r_ok.text)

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
