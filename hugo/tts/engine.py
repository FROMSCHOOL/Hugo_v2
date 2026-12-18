"""Chatterbox-Turbo (350M) TTS engine with paralinguistic tag support.

This machine already has the Chatterbox-Turbo weights (``models/chatterbox-turbo``)
and a male reference clip (``voices/male.wav``) from the standalone TTS project.
When present, the engine loads the local weights and uses the male clip as the
speaker prompt so Hugo speaks with the male voice instead of the built-in one.
"""

from __future__ import annotations

import io
import logging
import math
import re
import struct
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
# Look in the repo itself first, then the project folder that contains it.
_SEARCH_ROOTS = (_REPO_ROOT, _REPO_ROOT.parent)


def _load_hugo_dsp():
    """Load hugo_dsp.py from the parent workspace if present."""
    import sys

    parent = str(_REPO_ROOT.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    try:
        import hugo_dsp  # type: ignore

        return hugo_dsp
    except ImportError:
        return None

_LOCAL_MODEL_RELATIVE = (Path("models") / "chatterbox-turbo", Path("..") / "models" / "chatterbox-turbo")
_MALE_VOICE_RELATIVE = (Path("voices") / "male.wav", Path("..") / "voices" / "male.wav")

SUPPORTED_PARALINGUISTIC_TAGS = (
    "[chuckle]",
    "[sigh]",
    "[laugh]",
    "[gasp]",
    "[cough]",
    "[groan]",
    "[sniff]",
    "[shush]",
    "[clear throat]",
)

_TAG_RE = re.compile(r"\[([a-zA-Z_ ]+)\]")


def _resolve_path(value: str | Path | None, candidates: tuple[Path, ...]) -> Path | None:
    """Resolve an explicit path (relative to the repo roots) or first existing candidate."""
    requested: Path | None = None
    if value:
        path = Path(value).expanduser()
        if path.is_absolute():
            if path.exists():
                return path
            requested = path
        else:
            for root in _SEARCH_ROOTS:
                resolved = (root / path).resolve()
                if resolved.exists():
                    return resolved
            requested = (_REPO_ROOT / path).resolve()

    for relative in candidates:
        for root in _SEARCH_ROOTS:
            resolved = (root / relative).resolve()
            if resolved.exists():
                return resolved
    return requested


def default_model_path() -> Path | None:
    """Locate the locally downloaded Chatterbox-Turbo weights, if present."""
    return _resolve_path(None, _LOCAL_MODEL_RELATIVE)


def default_prompt_audio() -> Path | None:
    """Locate the bundled male reference clip, if present."""
    return _resolve_path(None, _MALE_VOICE_RELATIVE)


def sanitize_tagged_script(text: str) -> str:
    """Normalize paralinguistic tags for Chatterbox-Turbo (350M) synthesis."""
    def _replace(match: re.Match[str]) -> str:
        tag = f"[{match.group(1).lower()}]"
        if tag not in SUPPORTED_PARALINGUISTIC_TAGS:
            return ""
        # Give [sigh] breathing room before and after so Chatterbox-Turbo paces it slowly
        if tag == "[sigh]":
            return "... [sigh] ... , "
        return tag

    cleaned = _TAG_RE.sub(_replace, text)
    return re.sub(r"\s+", " ", cleaned).strip()


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    """Split text into speakable sentence chunks for low-latency streaming TTS."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    raw_parts = [p.strip() for p in _SENTENCE_SPLIT_RE.split(cleaned) if p.strip()]
    if len(raw_parts) <= 1:
        return raw_parts

    merged: list[str] = []
    for part in raw_parts:
        # Merge very short fragments (or standalone tags) with the previous/next chunk
        if merged and (len(part) < 18 or len(merged[-1]) < 18):
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    return merged


@dataclass(slots=True)
class SynthesizedSpeech:
    """Audio payload and metadata produced by the TTS engine."""

    wav_bytes: bytes
    sample_rate: int
    duration_seconds: float
    tagged_text: str
    voice: str = "built-in"


class ChatterboxTurboEngine:
    """Wrapper around ChatterboxTurboTTS (350M) with a deterministic mock fallback."""

    def __init__(
        self,
        *,
        backend: str = "chatterbox_turbo",
        device: str = "cuda",
        model_id: str = "ResembleAI/chatterbox-turbo",
        model_path: str | Path | None = None,
        prompt_audio_path: str | Path | None = None,
        sample_rate: int = 24000,
        temperature: float = 0.8,
        top_p: float = 0.95,
        repetition_penalty: float = 1.2,
    ) -> None:
        self._backend = backend
        self._device = device
        self._model_id = model_id
        self._sample_rate = sample_rate
        self._temperature = temperature
        self._top_p = top_p
        self._repetition_penalty = repetition_penalty
        self._model = None
        self._model_lock = threading.Lock()

        self._model_path = _resolve_path(model_path, _LOCAL_MODEL_RELATIVE)
        if prompt_audio_path and str(prompt_audio_path).strip().lower() not in {"default", "built-in", "builtin", "female", "none"}:
            self._prompt_audio = _resolve_path(prompt_audio_path, _MALE_VOICE_RELATIVE)
        else:
            self._prompt_audio = None
        if self._prompt_audio is not None:
            logger.info("TTS reference voice: %s", self._prompt_audio)
        else:
            logger.info("Using Chatterbox-Turbo built-in default female voice.")

    @property
    def voice(self) -> str:
        """Human-readable name of the active reference voice."""
        if self._prompt_audio is None:
            return "built-in"
        return self._prompt_audio.stem

    def _ensure_model(self):
        with self._model_lock:
            if self._model is not None:
                return self._model
            from chatterbox.tts_turbo import ChatterboxTurboTTS  # type: ignore

            device = self._device
            try:
                import torch  # type: ignore

                if device == "cuda" and not torch.cuda.is_available():
                    logger.warning("CUDA not available; loading TTS on CPU.")
                    device = "cpu"
            except ImportError:
                pass

            has_local_weights = (
                self._model_path is not None
                and Path(self._model_path).is_dir()
                and any(Path(self._model_path).iterdir())
            )
            if has_local_weights:
                logger.info("Loading local Chatterbox-Turbo weights from %s on %s...", self._model_path, device)
                self._model = ChatterboxTurboTTS.from_local(str(self._model_path), device=device)
            else:
                logger.info("Loading Chatterbox-Turbo (350M) via %s on %s...", self._model_id, device)
                self._model = ChatterboxTurboTTS.from_pretrained(self._model_id, device=device)

            self._device = device
            self._sample_rate = int(getattr(self._model, "sr", self._sample_rate))
            return self._model

    def preload(self) -> bool:
        """Eagerly load Chatterbox-Turbo weights into memory (no-op in mock mode)."""
        if self._backend == "mock":
            return False
        try:
            self._ensure_model()
            return True
        except Exception:
            logger.exception("Failed to preload Chatterbox-Turbo model")
            return False

    def synthesize(self, text: str) -> SynthesizedSpeech:
        """Synthesize WAV audio from text containing paralinguistic tags."""
        tagged = sanitize_tagged_script(text)
        if not tagged:
            tagged = "I am here with you."

        if self._backend == "mock":
            return self._synthesize_mock(tagged)

        try:
            model = self._ensure_model()
            import soundfile as sf  # type: ignore

            kwargs: dict[str, Any] = {
                "temperature": self._temperature,
                "top_p": self._top_p,
                "repetition_penalty": self._repetition_penalty,
            }
            if self._prompt_audio is not None:
                kwargs["audio_prompt_path"] = str(self._prompt_audio)

            wav_tensor = model.generate(tagged, **kwargs)
            audio = wav_tensor.squeeze(0).detach().cpu().float().numpy()

            # PCM16 so the lip-sync analyzer (16-bit WAV parser) and browsers read it.
            buf = io.BytesIO()
            sf.write(buf, audio, int(self._sample_rate), format="WAV", subtype="PCM_16")
            wav_bytes = buf.getvalue()
            duration = len(audio) / float(self._sample_rate)
            return SynthesizedSpeech(
                wav_bytes=wav_bytes,
                sample_rate=self._sample_rate,
                duration_seconds=duration,
                tagged_text=tagged,
                voice=self.voice,
            )
        except ImportError:
            logger.warning(
                "chatterbox-tts / soundfile not installed; using mock WAV synthesis."
            )
            return self._synthesize_mock(tagged)
        except Exception:
            logger.exception("TTS synthesis failed; falling back to mock WAV.")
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
            voice="mock",
        )
