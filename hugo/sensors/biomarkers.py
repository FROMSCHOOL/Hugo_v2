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
import joblib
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


_COUGH_MODEL_PATH = _MODELS_DIR / "cough_classifier.joblib"
_COUGH_MODEL: Any = None
_COUGH_MODEL_CHECKED = False


def _get_cough_model() -> Any:
    global _COUGH_MODEL, _COUGH_MODEL_CHECKED
    if _COUGH_MODEL_CHECKED:
        return _COUGH_MODEL
    _COUGH_MODEL_CHECKED = True
    if _COUGH_MODEL_PATH.exists():
        try:
            _COUGH_MODEL = joblib.load(_COUGH_MODEL_PATH)
        except Exception:
            _COUGH_MODEL = None
    return _COUGH_MODEL


def extract_cough_features(samples: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
    """Extract 24-dim time/spectral acoustic features for cough vs speech/noise classification."""
    if samples.size == 0:
        return np.zeros(24, dtype=np.float32)
    x = samples.astype(np.float32)
    if sample_rate != 16000 and x.size > 16:
        new_len = max(16, int(round(x.size * (16000.0 / float(sample_rate)))))
        x = np.interp(
            np.linspace(0.0, 1.0, new_len, endpoint=False),
            np.linspace(0.0, 1.0, x.size, endpoint=False),
            x,
        ).astype(np.float32)

    rms = float(np.sqrt(np.mean(x * x)))
    peak = float(np.max(np.abs(x)))
    crest = peak / max(1e-5, rms)
    zcr = float(np.mean(np.abs(np.diff(np.signbit(x))))) if x.size > 1 else 0.0

    # 25ms frame energy envelope
    hop = 400
    n_frames = max(1, x.size // hop)
    frames = x[: n_frames * hop].reshape(n_frames, hop)
    frame_rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-10)
    med_rms = float(np.median(frame_rms))
    attack_ratio = float(np.max(frame_rms)) / max(1e-5, med_rms)
    burst_fraction = float(np.mean(frame_rms > (2.5 * max(1e-4, med_rms))))

    # Spectral features via FFT
    win = np.hanning(x.size).astype(np.float32)
    mag = np.abs(np.fft.rfft(x * win)) + 1e-8
    freqs = np.fft.rfftfreq(x.size, d=1.0 / 16000.0)
    mag_sum = float(np.sum(mag))
    centroid = float(np.sum(freqs * mag) / max(1e-8, mag_sum)) / 8000.0
    geo_mean = float(np.exp(np.mean(np.log(mag))))
    flatness = geo_mean / max(1e-8, float(np.mean(mag)))

    # 16 equal-width spectral band log-energies (0 - 8000 Hz)
    bins = np.array_split(mag, 16)
    band_energies = np.array([float(np.log1p(np.mean(b * b))) for b in bins], dtype=np.float32)
    band_norm = band_energies / max(1e-5, float(np.linalg.norm(band_energies)))

    scalars = np.array(
        [rms, peak, crest / 15.0, zcr, min(attack_ratio / 10.0, 2.0), burst_fraction, centroid, flatness],
        dtype=np.float32,
    )
    return np.concatenate([scalars, band_norm])


def detect_cough_from_wav(wav_bytes: bytes) -> bool:
    """Detect cough from WAV audio using trained ML classifier + acoustic burst guard."""
    if not wav_bytes or len(wav_bytes) < 64:
        return False
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
    except Exception:
        return False
    if sampwidth != 2 or not raw:
        return False

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_ch > 1:
        samples = samples.reshape(-1, n_ch).mean(axis=1)
    if samples.size < 1600:
        return False
    rms = float(np.sqrt(np.mean(samples * samples)))
    peak = float(np.max(np.abs(samples)))
    if rms < 0.015 or peak < 0.12:
        return False

    crest = peak / max(1e-5, rms)
    model = _get_cough_model()
    if model is not None:
        try:
            feat = extract_cough_features(samples, sr).reshape(1, -1)
            prob = float(model.predict_proba(feat)[0][1])
            if prob >= 0.60:
                return True
        except Exception:
            pass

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
