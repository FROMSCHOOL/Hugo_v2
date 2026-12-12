"""Unit tests for speaker-voice biometrics, 2D indoor SLAM, stress biomarkers, cough & fever screen."""

import base64
import io
import math
import struct
import unittest
import wave

import cv2
import numpy as np

from hugo.drive.slam import OccupancyGridSLAM
from hugo.identity.voice import extract_voice_signature_from_wav
from hugo.sensors.biomarkers import (
    SensorTimeSeriesML,
    analyze_facial_fever_flush,
    detect_cough_from_wav,
    estimate_stress_biomarkers,
)
from hugo.sensors.rppg_fer import FER_LABELS, RppgFerAnalyzer


def _make_wav(samples: np.ndarray, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        pcm = np.clip(samples * 32767.0, -32767, 32767).astype(np.int16)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class TestAdvancedSoftwareFeatures(unittest.TestCase):
    def test_voice_biometric_signature_extraction(self) -> None:
        t = np.linspace(0, 0.5, 8000, endpoint=False)
        sig = 0.25 * np.sin(2 * math.pi * 220 * t) + 0.1 * np.sin(2 * math.pi * 440 * t)
        vec = extract_voice_signature_from_wav(_make_wav(sig))
        self.assertIsNotNone(vec)
        self.assertEqual(len(vec), 24)
        self.assertAlmostEqual(sum(x * x for x in vec), 1.0, places=3)

    def test_occupancy_grid_slam_updates_pose_and_cells(self) -> None:
        slam = OccupancyGridSLAM(size=31, resolution_m=0.15)
        slam.step(cmd="FORWARD", speed=200, left_cm=40.0, right_cm=120.0, now=slam.last_step_ts + 0.5)
        snap = slam.snapshot()
        self.assertGreater(snap["x_m"], 0.0)
        self.assertGreater(snap["occupied_cells"], 0)
        self.assertGreater(snap["free_cells"], 0)

    def test_stress_biomarkers_cough_and_fever_flush(self) -> None:
        bio = estimate_stress_biomarkers({"emg_raw": 2400, "heart_rate_bpm": 105, "mq135_raw": 1800})
        self.assertGreater(bio.stress_index, 60.0)
        self.assertGreater(bio.epinephrine_est, 60.0)

        # Sharp percussive cough spike inside quiet audio
        cough_wave = np.zeros(8000, dtype=np.float32)
        cough_wave[2000:2150] = 0.85
        self.assertTrue(detect_cough_from_wav(_make_wav(cough_wave)))

        # Reddish flushed skin patch in BGR
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        img[20:80, 20:80] = (70, 90, 220)  # High R in BGR -> flushed
        _, jpg = cv2.imencode(".jpg", img)
        score, flag = analyze_facial_fever_flush(base64.b64encode(jpg.tobytes()).decode("ascii"))
        self.assertGreater(score, 0.19)
        self.assertTrue(flag)

    def test_rppg_pulse_bpm_and_pytorch_fer_inference(self) -> None:
        analyzer = RppgFerAnalyzer()
        # Simulate 30 frames @ 10 FPS (3.0s) with a 1.2 Hz (72 BPM) subtle green-channel pulse
        t0 = 1000.0
        for i in range(32):
            ts = t0 + i * 0.1
            pulse = 4.0 * math.sin(2.0 * math.pi * 1.2 * (i * 0.1))
            img = np.zeros((80, 80, 3), dtype=np.uint8)
            g_val = int(max(0, min(255, 140 + pulse)))
            img[15:65, 15:65] = (110, g_val, 195)  # BGR warm skin with green pulse
            _, jpg = cv2.imencode(".jpg", img)
            snap = analyzer.process_frame_b64(base64.b64encode(jpg.tobytes()).decode("ascii"), timestamp=ts)
        self.assertIsNotNone(snap.rppg_bpm)
        self.assertGreaterEqual(snap.rppg_bpm, 55.0)
        self.assertLessEqual(snap.rppg_bpm, 90.0)
        self.assertIn(snap.emotion, FER_LABELS)
        self.assertTrue(snap.model_loaded)

    def test_sensor_1d_cnn_and_iforest_models(self) -> None:
        ml = SensorTimeSeriesML()
        rng = np.random.default_rng(7)
        for i in range(32):
            ecg = 1600.0 + 350.0 * math.sin(2.0 * math.pi * 1.2 * (i / 31.0)) + float(rng.normal(0, 35))
            emg = 600.0 + float(rng.normal(0, 90))
            mq = 450.0 + float(rng.normal(0, 40))
            out = ml.push_and_predict(ecg, emg, mq)
        self.assertTrue(out["models_loaded"])
        self.assertEqual(out["sensor_ml_class"], "normal")
        self.assertFalse(out["sensor_iforest_anomaly"])

        for _ in range(32):
            voc = ml.push_and_predict(1750.0, 800.0, 2600.0)
        self.assertEqual(voc["sensor_ml_class"], "air_voc_alert")
        self.assertTrue(voc["sensor_iforest_anomaly"])


if __name__ == "__main__":
    unittest.main()
