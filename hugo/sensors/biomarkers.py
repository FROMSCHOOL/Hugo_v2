"""Software stress/autonomic biomarker estimates, audio cough detection, and camera flush screening."""

from __future__ import annotations

import base64
import io
import wave
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

_SENSOR_CLASSES = ("normal", "elevated_stress", "air_voc_alert")
_MODELS_DIR = Path(__file__).resolve().parents[2] / "models"


class SensorTimeSeriesML:
    """Sliding-window PyTorch 1D-CNN + IsolationForest analyzer for ECG, EMG, and MQ-135."""

    def __init__(self, seq_len: int = 32) -> None:
        self._buf: deque[tuple[float, float, float]] = deque(maxlen=seq_len)
        self._seq_len = seq_len
        self._cnn = None
        self._iforest = None
        self._loaded = False

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        cnn_path = _MODELS_DIR / "hugo_sensor_cnn.pt"
        iforest_path = _MODELS_DIR / "hugo_sensor_iforest.joblib"
        if cnn_path.exists():
            try:
                import torch
                import torch.nn as nn

                cnn = nn.Sequential(
                    nn.Conv1d(3, 16, kernel_size=3, padding=1),
                    nn.ReLU(inplace=True),
                    nn.Conv1d(16, 32, kernel_size=3, padding=1),
                    nn.ReLU(inplace=True),
                    nn.AdaptiveAvgPool1d(1),
                    nn.Flatten(),
                    nn.Linear(32, len(_SENSOR_CLASSES)),
                )
                cnn.load_state_dict(torch.load(str(cnn_path), map_location="cpu", weights_only=True))
                cnn.eval()
                self._cnn = cnn
            except Exception:
                self._cnn = None
        if iforest_path.exists():
            try:
                import joblib

                self._iforest = joblib.load(str(iforest_path))
            except Exception:
                self._iforest = None

    def push_and_predict(self, ecg_raw: float, emg_raw: float, mq135_raw: float) -> dict[str, Any]:
        self._buf.append((float(ecg_raw), float(emg_raw), float(mq135_raw)))
        self._ensure_loaded()
        arr = np.array(list(self._buf), dtype=np.float32) / 4095.0  # (T, 3)
        if arr.shape[0] < self._seq_len:
            pad = np.repeat(arr[:1], self._seq_len - arr.shape[0], axis=0)
            arr = np.concatenate([pad, arr], axis=0)
        win = np.clip(arr.T, 0.0, 1.0)  # (3, 32)

        ml_class = "normal"
        ml_conf = 0.0
        iforest_anomaly = False
        if self._cnn is not None:
            import torch

            with torch.no_grad():
                logits = self._cnn(torch.from_numpy(win).unsqueeze(0))
                probs = torch.softmax(logits, dim=-1)[0]
                idx = int(torch.argmax(probs).item())
                ml_class = _SENSOR_CLASSES[idx]
                ml_conf = round(float(probs[idx].item()), 3)
        if self._iforest is not None:
            feat = np.concatenate([win.mean(axis=1), win.std(axis=1)])[None, :]
            iforest_anomaly = int(self._iforest.predict(feat)[0]) == -1

        return {
            "sensor_ml_class": ml_class,
            "sensor_ml_confidence": ml_conf,
            "sensor_iforest_anomaly": iforest_anomaly,
            "models_loaded": self._cnn is not None and self._iforest is not None,
        }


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


def predict_respiratory_and_cough_risk(
    readings: dict[str, Any],
    *,
    cough_detected: bool = False,
    fever_screen_flag: bool = False,
) -> dict[str, Any]:
    """Predict cough/respiratory irritation risk from room temp, humidity, MQ-135, mic cough, and camera flush."""
    temp = readings.get("temp_c")
    hum = readings.get("humidity_pct")
    mq = readings.get("mq135_raw")

    score = 10.0
    triggers: list[str] = []

    if temp is not None and float(temp) > 0.0:
        t_v = float(temp)
        if t_v < 16.0:
            score += 28.0
            triggers.append(f"Cold room air ({t_v:.1f}°C) can trigger airway/cough irritation")
        elif t_v < 20.0:
            score += 14.0
            triggers.append(f"Cool room air ({t_v:.1f}°C)")
        elif t_v > 33.0:
            score += 12.0
            triggers.append(f"Warm room air ({t_v:.1f}°C)")

    if hum is not None and float(hum) > 0.0:
        h_v = float(hum)
        if h_v < 30.0:
            score += 22.0
            triggers.append(f"Dry room air ({h_v:.0f}% humidity) dries throat/airways")
        elif h_v > 75.0:
            score += 16.0
            triggers.append(f"High humidity ({h_v:.0f}%) may aggravate congestion/allergens")

    if mq is not None:
        mq_v = float(mq)
        if mq_v >= 650.0:
            score += 35.0
            triggers.append(f"Poor air quality / irritants (MQ-135 {mq_v:.0f})")
        elif mq_v >= 420.0:
            score += 18.0
            triggers.append(f"Moderate air irritants (MQ-135 {mq_v:.0f})")

    if cough_detected:
        score += 30.0
        triggers.append("Acoustic cough sound detected on microphone")
    if fever_screen_flag:
        score += 15.0
        triggers.append("Facial flush indicator detected on camera")

    score = round(min(100.0, score), 1)
    if score >= 60.0:
        level = "HIGH"
    elif score >= 35.0:
        level = "MODERATE"
    else:
        level = "LOW"

    if triggers:
        summary = f"{level} cough/respiratory risk ({int(score)}%): " + "; ".join(triggers)
    else:
        summary = f"{level} cough/respiratory risk ({int(score)}%): room climate and air quality are comfortable for breathing."

    return {
        "cough_risk_score": score,
        "cough_risk_level": level,
        "predicted_triggers": triggers,
        "cough_prediction_summary": summary,
    }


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
