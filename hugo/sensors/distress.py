"""Audio distress ("Ow!") and high-pain threshold detector."""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass

_DISTRESS_PATTERNS = [
    re.compile(r"\bow+\b", re.I),
    re.compile(r"\bouch+\b", re.I),
    re.compile(r"\b(it hurts|that hurts|i'm hurt|i am hurt)\b", re.I),
    re.compile(r"\b(severe pain|sharp pain|help me)\b", re.I),
    re.compile(r"\b(i(?:'m| am) not okay|i do not feel okay|i don't feel okay|not feeling okay|i feel unwell|i need medical help)\b", re.I),
]


@dataclass(slots=True)
class DistressResult:
    """Result of evaluating speech/audio/rating for acute distress."""

    is_distress: bool
    trigger: str = ""
    confidence: float = 0.0


def detect_text_distress(transcript: str) -> DistressResult:
    """Detect verbal pain or distress cues such as 'Ow!' in speech transcripts."""
    cleaned = transcript.strip()
    if not cleaned:
        return DistressResult(is_distress=False)

    for pattern in _DISTRESS_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            return DistressResult(
                is_distress=True,
                trigger=match.group(0),
                confidence=0.95,
            )
    return DistressResult(is_distress=False)


def detect_acoustic_spike(
    pcm16_bytes: bytes,
    *,
    rms_threshold: float = 0.45,
    peak_threshold: float = 0.88,
) -> DistressResult:
    """Detect sudden sharp vocal distress spikes in 16-bit signed PCM audio."""
    sample_count = len(pcm16_bytes) // 2
    if sample_count == 0:
        return DistressResult(is_distress=False)

    samples = struct.unpack(f"<{sample_count}h", pcm16_bytes[: sample_count * 2])
    peak = max(abs(s) for s in samples) / 32768.0
    rms = math.sqrt(sum((s / 32768.0) ** 2 for s in samples) / sample_count)

    if peak >= peak_threshold and rms >= rms_threshold:
        return DistressResult(
            is_distress=True,
            trigger="acoustic_spike",
            confidence=min(1.0, (peak + rms) / 2.0),
        )
    return DistressResult(is_distress=False)


class DistressDetector:
    """Unified distress evaluator across speech transcripts, audio spikes, and pain ratings."""

    def __init__(self, high_pain_threshold: int = 7) -> None:
        self._high_pain_threshold = high_pain_threshold

    def evaluate(
        self,
        *,
        transcript: str | None = None,
        pcm16_bytes: bytes | None = None,
        pain_rating: int | None = None,
    ) -> DistressResult:
        """Return DistressResult if any modality signals acute distress."""
        if pain_rating is not None and pain_rating >= self._high_pain_threshold:
            return DistressResult(
                is_distress=True,
                trigger=f"pain_rating:{pain_rating}",
                confidence=1.0,
            )

        if transcript:
            text_res = detect_text_distress(transcript)
            if text_res.is_distress:
                return text_res

        if pcm16_bytes:
            audio_res = detect_acoustic_spike(pcm16_bytes)
            if audio_res.is_distress:
                return audio_res

        return DistressResult(is_distress=False)
