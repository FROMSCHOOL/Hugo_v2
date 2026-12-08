"""Chatterbox-Turbo (350M) TTS engine with paralinguistic tag support."""

from __future__ import annotations

import io
import logging
import math
import re
import struct
import wave
from dataclasses import dataclass

logger = logging.getLogger(__name__)

SUPPORTED_PARALINGUISTIC_TAGS = (
    "[chuckle]",
    "[sigh]",
    "[laugh]",
    "[gasp]",
    "[cough]",
    "[groan]",
)

_TAG_RE = re.compile(r"\[([a-zA-Z_]+)\]")


def sanitize_tagged_script(text: str) -> str:
    """Normalize paralinguistic tags for Chatterbox-Turbo (350M) synthesis."""
    def _replace(match: re.Match[str]) -> str:
        tag = f"[{match.group(1).lower()}]"
        return tag if tag in SUPPORTED_PARALINGUISTIC_TAGS else ""

    cleaned = _TAG_RE.sub(_replace, text)
    return re.sub(r"\s+", " ", cleaned).strip()


@dataclass(slots=True)
class SynthesizedSpeech:
    """Audio payload and metadata produced by the TTS engine."""

    wav_bytes: bytes
    sample_rate: int
    duration_seconds: float
    tagged_text: str


class ChatterboxTurboEngine:
    """Wrapper around ChatterboxTurboTTS (350M) with a deterministic mock fallback."""

    def __init__(
        self,
        *,
        backend: str = "chatterbox_turbo",
        device: str = "cuda",
        model_id: str = "ResembleAI/chatterbox-turbo",
        sample_rate: int = 24000,
    ) -> None:
        self._backend = backend
        self._device = device
        self._model_id = model_id
        self._sample_rate = sample_rate
        self._model = None

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        from chatterbox.tts_turbo import ChatterboxTurboTTS  # type: ignore

        logger.info("Loading Chatterbox-Turbo (350M) on %s...", self._device)
        self._model = ChatterboxTurboTTS.from_pretrained(device=self._device)
        self._sample_rate = getattr(self._model, "sr", self._sample_rate)
        return self._model

    def synthesize(self, text: str) -> SynthesizedSpeech:
        """Synthesize WAV audio from text containing paralinguistic tags."""
        tagged = sanitize_tagged_script(text)
        if not tagged:
            tagged = "I am here with you."

        if self._backend == "mock":
            return self._synthesize_mock(tagged)

        try:
            model = self._ensure_model()
            import torchaudio  # type: ignore

            wav_tensor = model.generate(tagged)
            buf = io.BytesIO()
            torchaudio.save(buf, wav_tensor.cpu(), self._sample_rate, format="wav")
            wav_bytes = buf.getvalue()
            duration = wav_tensor.shape[-1] / float(self._sample_rate)
            return SynthesizedSpeech(
                wav_bytes=wav_bytes,
                sample_rate=self._sample_rate,
                duration_seconds=duration,
                tagged_text=tagged,
            )
        except ImportError:
            logger.warning(
                "chatterbox-tts / torchaudio not installed; using mock WAV synthesis."
            )
            return self._synthesize_mock(tagged)

    def _synthesize_mock(self, tagged: str) -> SynthesizedSpeech:
        """Generate a gentle modulated WAV tone proportional to text length."""
        words = max(1, len(tagged.split()))
        duration = min(8.0, max(0.6, words * 0.28))
        sr = self._sample_rate
        total_samples = int(duration * sr)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)

            frames = bytearray()
            for i in range(total_samples):
                t = i / sr
                # Soft syllable-like amplitude envelope (3.5 Hz)
                env = 0.5 * (1.0 + math.sin(2.0 * math.pi * 3.5 * t - math.pi / 2))
                sample = int(4000 * env * math.sin(2.0 * math.pi * 220.0 * t))
                frames.extend(struct.pack("<h", max(-32767, min(32767, sample))))
            wf.writeframes(bytes(frames))

        return SynthesizedSpeech(
            wav_bytes=buf.getvalue(),
            sample_rate=sr,
            duration_seconds=duration,
            tagged_text=tagged,
        )
