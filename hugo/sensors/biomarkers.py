"""Software stress/autonomic biomarker estimates, audio cough detection, and camera flush screening."""

from __future__ import annotations

import base64
import io
import wave
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(slots=True)
class SoftwareBiomarkerReport:
    """Non-medical software-estimated wellness indices."""

    stress_index: float
    dopamine_est: float
    epinephrine_est: float
    serotonin_est: float
    cough_detected: bool = False
    fever_flush_score: float = 0.0
    fever_screen_flag: bool = False
    disclaimer: str = "Software-estimated wellness indicators only; not clinical lab measurements."

    def to_dict(self) -> dict[str, Any]:
        return {
            "stress_index": round(self.stress_index, 1),
            "dopamine_est": round(self.dopamine_est, 1),
            "epinephrine_est": round(self.epinephrine_est, 1),
            "serotonin_est": round(self.serotonin_est, 1),
            "cough_detected": self.cough_detected,
            "fever_flush_score": round(self.fever_flush_score, 3),
            "fever_screen_flag": self.fever_screen_flag,
            "disclaimer": self.disclaimer,
        }


def estimate_stress_biomarkers(readings: dict[str, Any]) -> SoftwareBiomarkerReport:
    """Estimate stress/autonomic balance from ECG, EMG muscle tension, HR, and MQ-135."""
    emg = float(readings.get("emg_raw") or 600.0)
    hr = float(readings.get("heart_rate_bpm") or 74.0)
    mq = float(readings.get("mq135_raw") or 400.0)

    emg_norm = max(0.0, min(1.0, (emg - 400.0) / 2200.0))
    hr_norm = max(0.0, min(1.0, (hr - 60.0) / 60.0))
    mq_norm = max(0.0, min(1.0, (mq - 350.0) / 1850.0))

    stress = max(5.0, min(98.0, (0.45 * emg_norm + 0.40 * hr_norm + 0.15 * mq_norm) * 100.0))
    epinephrine = 20.0 + stress * 0.75
    serotonin = max(15.0, 88.0 - stress * 0.55)
    dopamine = max(20.0, 82.0 - stress * 0.40)

    return SoftwareBiomarkerReport(
        stress_index=stress,
        dopamine_est=dopamine,
        epinephrine_est=epinephrine,
        serotonin_est=serotonin,
    )


def detect_cough_from_wav(wav_bytes: bytes) -> bool:
    """Detect sharp percussive cough-like acoustic bursts (high crest factor + short high-energy burst)."""
    if not wav_bytes or len(wav_bytes) < 64:
        return False
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sampwidth = wf.getsampwidth()
    except Exception:
        return False
    if sampwidth != 2 or not raw:
        return False

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if samples.size < 1600:
        return False
    rms = float(np.sqrt(np.mean(samples * samples)))
    peak = float(np.max(np.abs(samples)))
    if rms < 0.02:
        return False
    crest = peak / max(1e-5, rms)
    # Coughs produce sharp impulse spikes (high crest factor) compared to steady speech
    return crest >= 6.8 and peak >= 0.35


def analyze_facial_fever_flush(frame_b64: str) -> tuple[float, bool]:
    """Estimate skin-region redness/flush ratio from camera frame as a non-contact fever screen."""
    if not frame_b64:
        return 0.0, False
    try:
        raw = frame_b64.split(",", 1)[-1]
        arr = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return 0.0, False
    except Exception:
        return 0.0, False

    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycrcb, np.array([0, 133, 77], dtype=np.uint8), np.array([255, 173, 127], dtype=np.uint8))
    skin_pixels = img[mask > 0]
    if skin_pixels.shape[0] < 120:
        return 0.0, False

    b = skin_pixels[:, 0].astype(np.float32)
    g = skin_pixels[:, 1].astype(np.float32)
    r = skin_pixels[:, 2].astype(np.float32)
    # Redness dominance ratio over green/blue
    flush = float(np.mean((r - 0.5 * (g + b)) / np.maximum(1.0, r + g + b)))
    return round(flush, 4), flush > 0.19
