"""Acoustic speaker-voice biometric signature extraction from 16kHz PCM/WAV."""

from __future__ import annotations

import io
import math
import wave

import numpy as np


def extract_voice_signature_from_wav(wav_bytes: bytes) -> list[float] | None:
    """Compute a normalized 24-band log-spectral voice biometric vector from WAV audio."""
    if not wav_bytes or len(wav_bytes) < 64:
        return None
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return None

    if sampwidth != 2 or not raw:
        return None

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_channels > 1:
        samples = samples.reshape(-1, n_channels).mean(axis=1)
    if samples.size < max(256, int(sr * 0.15)):
        return None

    # Pre-emphasis + power spectrum averaged across active voiced frames
    emph = np.append(samples[0], samples[1:] - 0.97 * samples[:-1])
    frame_len = 512
    hop = 256
    window = np.hanning(frame_len).astype(np.float32)
    bands = 24
    acc = np.zeros(bands, dtype=np.float64)
    active_frames = 0

    for start in range(0, len(emph) - frame_len + 1, hop):
        frame = emph[start : start + frame_len]
        rms = float(np.sqrt(np.mean(frame * frame)))
        if rms < 0.012:
            continue
        spec = np.abs(np.fft.rfft(frame * window)) ** 2
        bins = np.array_split(spec[1:], bands)
        band_e = np.array([math.log1p(float(np.mean(b))) if b.size else 0.0 for b in bins], dtype=np.float64)
        acc += band_e
        active_frames += 1

    if active_frames == 0:
        return None

    vec = acc / float(active_frames)
    norm = float(np.linalg.norm(vec))
    if norm <= 0.0:
        return None
    return [round(float(v / norm), 6) for v in vec]
