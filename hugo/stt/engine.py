"""Offline speech recognition using faster-whisper (local CUDA/CPU, zero cloud calls)."""

from __future__ import annotations

import io
import logging
import os
import threading
import wave
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


class OfflineSTTEngine:
    """Thread-safe lazy loader & transcriber for faster-whisper."""

    def __init__(
        self,
        model_size: str = "tiny.en",
        download_root: str | Path | None = None,
    ) -> None:
        self.model_size = os.getenv("HUGO_STT_MODEL", model_size)
        default_root = Path(r"D:\Default Project\models\faster-whisper")
        self.download_root = Path(download_root) if download_root else default_root
        self._model: Any = None
        self._lock = threading.Lock()
        self.device = "cpu"
        self.compute_type = "int8"

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            # Import torch first so its bundled cuDNN DLLs are loaded before ctranslate2
            try:
                import torch  # noqa: F401
            except Exception:
                pass
            from faster_whisper import WhisperModel

            requested_device = os.getenv("HUGO_STT_DEVICE", "cpu").strip().lower()
            if requested_device == "cuda":
                self.device = "cuda"
                self.compute_type = "float16"
            else:
                self.device = "cpu"
                self.compute_type = "int8"

            self.download_root.mkdir(parents=True, exist_ok=True)
            logger.info(
                "Loading offline faster-whisper (%s) on %s (%s)...",
                self.model_size,
                self.device,
                self.compute_type,
            )
            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
                download_root=str(self.download_root),
            )
            logger.info("Offline faster-whisper (%s) ready.", self.model_size)
            return self._model

    def preload(self) -> None:
        """Eagerly load the local model into memory."""
        self._ensure_model()

    def transcribe_wav(self, wav_bytes: bytes) -> str:
        """Transcribe 16-bit PCM WAV bytes offline and return cleaned text."""
        if not wav_bytes:
            return ""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sr = wf.getframerate()
                n_channels = wf.getnchannels()
                raw = wf.readframes(wf.getnframes())
        except Exception as exc:
            logger.warning("Invalid WAV payload for offline STT: %s", exc)
            return ""

        if not raw:
            return ""

        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if n_channels > 1:
            pcm = pcm.reshape(-1, n_channels).mean(axis=1)

        if sr != 16000 and len(pcm) > 0:
            # Linear resample to 16 kHz for Whisper
            new_len = max(1, int(round(len(pcm) * 16000.0 / sr)))
            pcm = np.interp(
                np.linspace(0, len(pcm) - 1, new_len, dtype=np.float32),
                np.arange(len(pcm), dtype=np.float32),
                pcm,
            ).astype(np.float32)

        if len(pcm) < 1600:  # < 100ms
            return ""

        model = self._ensure_model()
        with self._lock:
            segments, _ = model.transcribe(
                pcm,
                language="en",
                beam_size=1,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300},
                condition_on_previous_text=False,
            )
            text = " ".join(
                seg.text.strip()
                for seg in segments
                if getattr(seg, "no_speech_prob", 0.0) <= 0.6
            ).strip()
        return text
