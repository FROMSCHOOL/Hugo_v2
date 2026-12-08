"""Mouth-open amplitude and viseme frame extractor for Arduino & tablet lip-sync."""

from __future__ import annotations

import io
import math
import struct
import wave
from dataclasses import dataclass


@dataclass(slots=True)
class LipSyncFrame:
    """Single lip-sync frame at a given offset."""

    timestamp_ms: int
    amplitude: float  # 0.0 to 1.0
    viseme: str       # "closed" | "small" | "medium" | "wide"


def _amplitude_to_viseme(amp: float) -> str:
    if amp < 0.12:
        return "closed"
    if amp < 0.35:
        return "small"
    if amp < 0.68:
        return "medium"
    return "wide"


def extract_lipsync_frames(
    wav_bytes: bytes,
    *,
    fps: int = 30,
    noise_floor: float = 0.02,
) -> list[LipSyncFrame]:
    """Compute normalized mouth-open amplitudes (0.0-1.0) from WAV bytes."""
    if not wav_bytes or fps <= 0:
        return []

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()
        raw_pcm = wf.readframes(nframes)

    if sampwidth != 2 or nframes == 0 or framerate <= 0:
        return []

    total_samples = len(raw_pcm) // 2
    samples = struct.unpack(f"<{total_samples}h", raw_pcm[: total_samples * 2])

    # Downmix to mono if stereo
    if channels > 1:
        mono = [
            sum(samples[i : i + channels]) / (channels * 32768.0)
            for i in range(0, len(samples), channels)
        ]
    else:
        mono = [s / 32768.0 for s in samples]

    samples_per_frame = max(1, int(framerate / fps))
    raw_rms: list[float] = []
    for start in range(0, len(mono), samples_per_frame):
        chunk = mono[start : start + samples_per_frame]
        if not chunk:
            continue
        rms = math.sqrt(sum(x * x for x in chunk) / len(chunk))
        raw_rms.append(rms)

    if not raw_rms:
        return []

    peak_rms = max(raw_rms)
    scale = peak_rms if peak_rms > noise_floor else 1.0

    frames: list[LipSyncFrame] = []
    frame_duration_ms = int(round(1000.0 / fps))
    for idx, rms in enumerate(raw_rms):
        norm = max(0.0, (rms - noise_floor) / max(1e-6, scale - noise_floor))
        clamped = round(min(1.0, norm), 3)
        frames.append(
            LipSyncFrame(
                timestamp_ms=idx * frame_duration_ms,
                amplitude=clamped,
                viseme=_amplitude_to_viseme(clamped),
            )
        )

    # Ensure mouth closes cleanly at the end of speech
    if frames and frames[-1].amplitude > 0.0:
        frames.append(
            LipSyncFrame(
                timestamp_ms=len(frames) * frame_duration_ms,
                amplitude=0.0,
                viseme="closed",
            )
        )
    return frames
