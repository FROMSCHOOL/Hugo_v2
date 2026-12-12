"""Remote Photoplethysmography (rPPG) heart-rate estimator and PyTorch FER emotion classifier."""

from __future__ import annotations

import base64
import logging
import math
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger(__name__)

FER_LABELS = ("neutral", "happy", "sad", "angry", "surprised", "pain_distress")
_FERPLUS_TO_HUGO = ("neutral", "happy", "surprised", "sad", "angry", "pain_distress", "pain_distress", "pain_distress")
_DEFAULT_FER_MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "hugo_fer.pt"
_DEFAULT_FERPLUS_ONNX_PATH = Path(__file__).resolve().parents[2] / "models" / "emotion-ferplus-8.onnx"


def _decode_bgr_frame(frame_b64: str) -> np.ndarray | None:
    if not frame_b64:
        return None
    try:
        raw = frame_b64.split(",", 1)[-1]
        arr = np.frombuffer(base64.b64decode(raw), dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            return None
        return img
    except Exception:
        return None


def _extract_skin_roi_bgr(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (skin_mean_rgb, 32x32_gray_face_patch) using YCrCb skin contour."""
    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(
        ycrcb,
        np.array([0, 133, 77], dtype=np.uint8),
        np.array([255, 173, 127], dtype=np.uint8),
    )
    skin_px = img[mask > 0]
    if skin_px.shape[0] >= 80:
        # BGR -> RGB mean
        mean_rgb = np.array(
            [float(skin_px[:, 2].mean()), float(skin_px[:, 1].mean()), float(skin_px[:, 0].mean())],
            dtype=np.float64,
        )
    else:
        h, w = img.shape[:2]
        center = img[int(h * 0.2) : int(h * 0.7), int(w * 0.25) : int(w * 0.75)]
        mean_rgb = np.array(
            [float(center[:, :, 2].mean()), float(center[:, :, 1].mean()), float(center[:, :, 0].mean())],
            dtype=np.float64,
        )

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) > 200:
            x, y, fw, fh = cv2.boundingRect(largest)
            patch = gray[y : y + fh, x : x + fw]
        else:
            patch = gray
    else:
        patch = gray
    patch_32 = cv2.resize(patch, (32, 32), interpolation=cv2.INTER_AREA)
    return mean_rgb, patch_32


class RemotePPGEstimator:
    """POS (Plane-Orthogonal-to-Skin) rPPG heart-rate estimator from facial video frames."""

    def __init__(self, max_samples: int = 120) -> None:
        self._rgb_buf: deque[tuple[float, np.ndarray]] = deque(maxlen=max_samples)
        self.last_bpm: float | None = None
        self.last_confidence: float = 0.0

    def push_rgb(self, rgb: np.ndarray, timestamp: float | None = None) -> tuple[float | None, float]:
        ts = timestamp if timestamp is not None else time.time()
        self._rgb_buf.append((ts, rgb.astype(np.float64)))
        if len(self._rgb_buf) < 16:
            return self.last_bpm, self.last_confidence

        times = np.array([t for t, _ in self._rgb_buf], dtype=np.float64)
        span = float(times[-1] - times[0])
        if span < 3.0:
            return self.last_bpm, self.last_confidence

        signals = np.stack([v for _, v in self._rgb_buf], axis=0)  # (N, 3) RGB
        n = len(signals)
        fs = (n - 1) / span
        if fs < 2.0:
            return self.last_bpm, self.last_confidence

        # Resample onto uniform time grid
        t_uni = np.linspace(times[0], times[-1], n)
        rgb_uni = np.column_stack([np.interp(t_uni, times, signals[:, c]) for c in range(3)])
        means = np.maximum(1.0, np.mean(rgb_uni, axis=0))
        cn = rgb_uni / means - 1.0

        # POS projection: S1 = G - B, S2 = G + B - 2R
        s1 = cn[:, 1] - cn[:, 2]
        s2 = cn[:, 1] + cn[:, 2] - 2.0 * cn[:, 0]
        std_s2 = float(np.std(s2))
        alpha = float(np.std(s1)) / std_s2 if std_s2 > 1e-8 else 1.0
        pulse = s1 + alpha * s2
        pulse = pulse - np.mean(pulse)

        win = np.hanning(n)
        freqs = np.fft.rfftfreq(n, d=1.0 / fs)
        power = np.abs(np.fft.rfft(pulse * win)) ** 2

        band = (freqs >= 0.75) & (freqs <= 3.0)  # 45..180 BPM
        if not np.any(band):
            return self.last_bpm, self.last_confidence

        band_power = power[band]
        band_freqs = freqs[band]
        peak_idx = int(np.argmax(band_power))
        peak_freq = float(band_freqs[peak_idx])
        total_e = float(np.sum(band_power)) + 1e-9
        conf = float(band_power[peak_idx] / total_e)

        bpm = round(peak_freq * 60.0, 1)
        self.last_bpm = bpm
        self.last_confidence = round(min(1.0, conf * 2.5), 3)
        return self.last_bpm, self.last_confidence


def _build_fer_cnn():
    import torch.nn as nn

    return nn.Sequential(
        nn.Conv2d(1, 16, kernel_size=3, padding=1),
        nn.BatchNorm2d(16),
        nn.ReLU(inplace=True),
        nn.MaxPool2d(2),
        nn.Conv2d(16, 32, kernel_size=3, padding=1),
        nn.BatchNorm2d(32),
        nn.ReLU(inplace=True),
        nn.MaxPool2d(2),
        nn.Conv2d(32, 64, kernel_size=3, padding=1),
        nn.ReLU(inplace=True),
        nn.AdaptiveAvgPool2d((1, 1)),
        nn.Flatten(),
        nn.Linear(64, len(FER_LABELS)),
    )


class FacialExpressionClassifier:
    """Pretrained ONNX FER+ & PyTorch CNN Facial Expression Recognition (FER) classifier."""

    def __init__(self, model_path: Path | None = None) -> None:
        self._model_path = model_path or _DEFAULT_FER_MODEL_PATH
        self._onnx_path = _DEFAULT_FERPLUS_ONNX_PATH
        self._onnx_sess = None
        self._model = None
        self._device = "cpu"
        self._load_attempted = False

    def _ensure_loaded(self) -> bool:
        if self._onnx_sess is not None or self._model is not None:
            return True
        if self._load_attempted:
            return False
        self._load_attempted = True
        if self._onnx_path.exists():
            try:
                import onnxruntime as ort  # type: ignore

                self._onnx_sess = ort.InferenceSession(str(self._onnx_path), providers=["CPUExecutionProvider"])
                logger.info("Loaded pretrained FER+ ONNX model from %s", self._onnx_path)
                return True
            except Exception as exc:
                logger.warning("FER+ ONNX load failed (%s); trying PyTorch CNN.", exc)
        if not self._model_path.exists():
            return False
        try:
            import torch

            self._device = "cuda" if torch.cuda.is_available() else "cpu"
            model = _build_fer_cnn()
            state = torch.load(str(self._model_path), map_location=self._device, weights_only=True)
            model.load_state_dict(state)
            model.to(self._device)
            model.eval()
            self._model = model
            logger.info("Loaded PyTorch FER model from %s on %s", self._model_path, self._device)
            return True
        except Exception as exc:
            logger.warning("Failed to load FER model (%s); using heuristic fallback.", exc)
            return False

    def predict(self, patch_32: np.ndarray) -> tuple[str, float]:
        if self._ensure_loaded():
            if self._onnx_sess is not None:
                patch_64 = cv2.resize(patch_32, (64, 64), interpolation=cv2.INTER_CUBIC).astype(np.float32)
                inp = patch_64[None, None, :, :]
                logits = self._onnx_sess.run(None, {self._onnx_sess.get_inputs()[0].name: inp})[0][0]
                exps = np.exp(logits - np.max(logits))
                probs = exps / np.sum(exps)
                idx = int(np.argmax(probs))
                return _FERPLUS_TO_HUGO[idx], round(float(probs[idx]), 3)
            if self._model is not None:
                import torch

                x = torch.from_numpy(patch_32.astype(np.float32) / 255.0).unsqueeze(0).unsqueeze(0).to(self._device)
                with torch.no_grad():
                    logits = self._model(x)
                    probs = torch.softmax(logits, dim=-1)[0]
                    idx = int(torch.argmax(probs).item())
                    conf = float(probs[idx].item())
                return FER_LABELS[idx], round(conf, 3)

        # Lightweight deterministic fallback when weights aren't trained yet
        upper = float(np.mean(patch_32[:14, :]))
        lower = float(np.mean(patch_32[18:, :]))
        contrast = float(np.std(patch_32))
        if contrast > 55.0 and lower > upper + 6.0:
            return "happy", 0.55
        if contrast > 58.0 and upper > lower + 8.0:
            return "pain_distress", 0.52
        return "neutral", 0.60


@dataclass(slots=True)
class RppgFerSnapshot:
    rppg_bpm: float | None
    rppg_confidence: float
    emotion: str
    emotion_confidence: float
    model_loaded: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "rppg_bpm": self.rppg_bpm,
            "rppg_confidence": self.rppg_confidence,
            "emotion": self.emotion,
            "emotion_confidence": self.emotion_confidence,
            "fer_model_loaded": self.model_loaded,
        }


class RppgFerAnalyzer:
    """Combined rPPG heart-rate and PyTorch FER emotion analyzer for tablet camera frames."""

    def __init__(self, model_path: Path | None = None) -> None:
        self.rppg = RemotePPGEstimator()
        self.fer = FacialExpressionClassifier(model_path=model_path)
        self.last_snapshot = RppgFerSnapshot(None, 0.0, "neutral", 0.0, False)

    def process_frame_b64(self, frame_b64: str, timestamp: float | None = None) -> RppgFerSnapshot:
        img = _decode_bgr_frame(frame_b64)
        if img is None:
            return self.last_snapshot
        mean_rgb, patch_32 = _extract_skin_roi_bgr(img)
        bpm, bpm_conf = self.rppg.push_rgb(mean_rgb, timestamp=timestamp)
        emo, emo_conf = self.fer.predict(patch_32)
        self.last_snapshot = RppgFerSnapshot(
            rppg_bpm=bpm,
            rppg_confidence=bpm_conf,
            emotion=emo,
            emotion_confidence=emo_conf,
            model_loaded=(self.fer._onnx_sess is not None or self.fer._model is not None),
        )
        return self.last_snapshot
