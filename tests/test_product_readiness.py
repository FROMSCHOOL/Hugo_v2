"""Integration tests for product-level API metrics, care dataset, admin auth, and backpressure."""

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from hugo.companion import detect_caregiver_call, parse_reminder_request
from hugo.config import HugoSettings
from hugo.sensors.scheduler import MonitoringSchedule, SensorReading, compare_to_baseline
from hugo.server.app import ConnectionManager, create_admin_app, create_tablet_app
from hugo.server.orchestrator import HugoOrchestrator


class TestProductReadiness(unittest.TestCase):
    def test_medical_profile_and_ecg_emg_mq135_monitoring(self) -> None:
        ms = MonitoringSchedule(ecg_interval_s=30, emg_interval_s=60, mq135_interval_s=45)
        due = ms.due_checks(now=100.0)
        self.assertEqual(due, ["ECG", "EMG", "MQ135"])
        self.assertEqual(ms.due_checks(now=110.0), [])
        self.assertEqual(ms.due_checks(now=131.0), ["ECG"])

        bad = compare_to_baseline(SensorReading(ecg_raw=1800, ecg_leads_off=True, emg_raw=2900, mq135_raw=2500))
        self.assertTrue(bad.has_anomaly)
        self.assertIn("emg_raw", bad.summary)
        self.assertIn("mq135_raw", bad.summary)
        self.assertIn("ECG leads", bad.summary)

    def test_caregiver_call_and_reminder_parsers(self) -> None:
        self.assertTrue(detect_caregiver_call("Hugo please call my caregiver now"))
        self.assertTrue(detect_caregiver_call("call mom"))
        self.assertFalse(detect_caregiver_call("what is today's news"))

        self.assertEqual(parse_reminder_request("remind me to drink water in 10 minutes"), ("drink water", 600))
        self.assertEqual(parse_reminder_request("remind me take medicine in 30 seconds"), ("take medicine", 30))

    def test_metrics_care_dataset_and_admin_token_auth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = HugoSettings(
                db_path=str(Path(tmp) / "test.db"),
                mock_serial=True,
                tts_backend="mock",
                admin_token="secret-hugo-token",
            )
            orch = HugoOrchestrator(settings=cfg)
            orch.store.save_care_dataset_entry(
                person_id="usr_1",
                user_name="Hiro",
                pain_rating=4,
                problem_text="mild headache",
                care_response="Rest and hydrate; consider tulsi tea or paracetamol if needed.",
                remedies=["Drink warm water", "Rest eyes"],
            )
            tablet_mgr = ConnectionManager()
            admin_mgr = ConnectionManager()
            tablet_app = create_tablet_app(orch, tablet_mgr, cfg)
            admin_app = create_admin_app(orch, admin_mgr, tablet_mgr, cfg)

            with TestClient(tablet_app) as tc, TestClient(admin_app) as ac:
                self.assertEqual(tc.get("/health").status_code, 200)
                metrics = tc.get("/api/metrics")
                self.assertEqual(metrics.status_code, 200)
                self.assertIn("uptime_seconds", metrics.json())
                self.assertIn("drive", metrics.json())

                ds = tc.get("/api/care-dataset").json()
                self.assertEqual(len(ds["entries"]), 1)
                self.assertEqual(ds["entries"][0]["user_name"], "Hiro")

                cg = tc.post("/api/caregiver/alert", json={"reason": "need help"})
                self.assertEqual(cg.status_code, 200)
                self.assertTrue(cg.json()["ok"])
                self.assertEqual(tc.get("/api/reminders").status_code, 200)
                sched = tc.post("/api/monitoring/schedule", json={"ecg_interval_s": 30, "mq135_interval_s": 45})
                self.assertEqual(sched.status_code, 200)
                self.assertEqual(sched.json()["schedule"]["ecg_interval_s"], 30.0)

                # Admin routes reject missing/wrong token when admin_token is set
                self.assertEqual(ac.get("/api/admin/overview").status_code, 401)
                self.assertEqual(
                    ac.get("/api/admin/overview", headers={"X-Admin-Token": "wrong"}).status_code,
                    401,
                )
                ok = ac.get("/api/admin/overview", headers={"X-Admin-Token": "secret-hugo-token"})
                self.assertEqual(ok.status_code, 200)

                drv = ac.post(
                    "/api/admin/drive",
                    json={"mode": "FOLLOW_ME"},
                    headers={"X-Admin-Token": "secret-hugo-token"},
                )
                self.assertEqual(drv.status_code, 200)
                self.assertEqual(drv.json()["drive"]["mode"], "FOLLOW_ME")

            orch.store.close()


if __name__ == "__main__":
    unittest.main()
