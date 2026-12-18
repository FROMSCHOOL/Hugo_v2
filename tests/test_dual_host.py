"""Tests for dual-localhost apps (blank stomach tablet + admin monitor), vision embeddings, and live logs."""

import base64
import logging
import unittest

from fastapi.testclient import TestClient

from hugo.config import HugoSettings
from hugo.identity.vision import extract_face_embedding_from_b64
from hugo.server.app import ConnectionManager, create_admin_app, create_tablet_app
from hugo.server.log_buffer import get_live_log_buffer
from hugo.server.orchestrator import HugoOrchestrator


class TestDualHostAndCentralBrain(unittest.TestCase):
    def test_tablet_routes_include_doctor_search_and_provider_links(self) -> None:
        cfg = HugoSettings(db_path=":memory:", mock_serial=True, tts_backend="mock")
        orchestrator = HugoOrchestrator(cfg)
        app = create_tablet_app(orchestrator, ConnectionManager(), cfg)
        try:
            with TestClient(app) as client:
                root = client.get("/")
                display = client.get("/tablet")
                self.assertEqual(root.status_code, 200)
                self.assertIn("doctor-search-links", root.text)
                self.assertIn("navigator.geolocation", root.text)
                self.assertEqual(display.status_code, 200)
                self.assertIn("search-links-card", display.text)
        finally:
            orchestrator.store.close()

    def test_vision_embedding_extractor(self) -> None:
        self.assertIsNone(extract_face_embedding_from_b64(""))
        fake_bytes = bytes(range(64)) * 2
        b64 = base64.b64encode(fake_bytes).decode("ascii")
        vec = extract_face_embedding_from_b64(b64)
        self.assertIsNotNone(vec)
        assert vec is not None
        self.assertGreater(len(vec), 0)

    def test_live_log_buffer_captures_hugo_logs(self) -> None:
        buf = get_live_log_buffer()
        logging.getLogger("hugo.test_probe").info("dual-host-log-probe")
        msgs = [e["message"] for e in buf.recent(20)]
        self.assertTrue(any("dual-host-log-probe" in m for m in msgs))

    def test_shared_orchestrator_dual_apps(self) -> None:
        cfg = HugoSettings(db_path=":memory:", mock_serial=True, tts_backend="mock")
        tablet_mgr = ConnectionManager()
        admin_mgr = ConnectionManager()
        orch = HugoOrchestrator(
            cfg,
            broadcaster=tablet_mgr.broadcast,
            admin_broadcaster=admin_mgr.broadcast,
        )
        tablet_app = create_tablet_app(orch, tablet_mgr, cfg, manage_lifecycle=True)
        admin_app = create_admin_app(orch, admin_mgr, tablet_mgr, cfg, manage_lifecycle=False)

        with TestClient(tablet_app) as t_client, TestClient(admin_app) as a_client:
            # 1. Tablet root serves blank stomach display
            r_tab = t_client.get("/")
            self.assertEqual(r_tab.status_code, 200)
            self.assertIn("Hugo Stomach Display", r_tab.text)
            self.assertIn("/static/media.js", r_tab.text)
            self.assertIn("doctor-search-links", r_tab.text)
            self.assertIn("navigator.geolocation", r_tab.text)

            display = t_client.get("/tablet")
            self.assertEqual(display.status_code, 200)
            self.assertIn("search-links-card", display.text)

            # 2. Admin root serves Admin Monitor UI + static assets
            r_adm = a_client.get("/")
            self.assertEqual(r_adm.status_code, 200)
            self.assertIn("Hugo Central Brain", r_adm.text)
            self.assertEqual(a_client.get("/admin-static/styles.css").status_code, 200)
            self.assertEqual(a_client.get("/admin-static/app.js").status_code, 200)

            # 3. Admin overview + simulate + interrupt + WS
            with a_client.websocket_connect("/ws/admin") as aws:
                snap_msg = aws.receive_json()
                self.assertEqual(snap_msg["type"], "admin_snapshot")
                self.assertIn("telemetry", snap_msg["data"])
                self.assertIn("logs", snap_msg["data"])

            ov = a_client.get("/api/admin/overview").json()
            self.assertEqual(ov["ui_status"], "IDLE")
            self.assertIn("serial_tx", ov)

            sim = a_client.post("/api/admin/simulate", json={"action": "arm", "value": "WAVE"})
            self.assertEqual(sim.status_code, 200)
            self.assertIn("ARM:WAVE", orch.arduino.sent_commands)

            intr = a_client.post("/api/admin/interrupt")
            self.assertEqual(intr.status_code, 200)


if __name__ == "__main__":
    unittest.main()
