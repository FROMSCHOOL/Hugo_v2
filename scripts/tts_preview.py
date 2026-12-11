r"""Synthesize one line with the configured Hugo voice and save a WAV preview.

Run from the Hugo_v2 folder:
    ..\.venv-chatterbox\Scripts\python.exe scripts\tts_preview.py
    ..\.venv-chatterbox\Scripts\python.exe scripts\tts_preview.py "Hi, I am Hugo" --out out\hi.wav
"""

from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hugo.config import HugoSettings
from hugo.tts.engine import ChatterboxTurboEngine
from hugo.tts.lipsync import extract_lipsync_frames


def estimate_f0(samples: np.ndarray, sample_rate: int) -> float | None:
    """Rough median F0 from the loudest 0.5 s window (autocorrelation)."""
    window = min(len(samples), int(0.5 * sample_rate))
    if window < int(0.02 * sample_rate):
        return None
    energy = np.convolve(samples ** 2, np.ones(window) / window, mode="valid")
    start = int(np.argmax(energy))
    chunk = samples[start : start + window]
    chunk = chunk - chunk.mean()

    corr = np.correlate(chunk, chunk, mode="full")[len(chunk) - 1 :]
    min_lag = max(1, int(sample_rate / 300))
    max_lag = min(len(corr) - 1, int(sample_rate / 60))
    if max_lag <= min_lag:
        return None
    lag = min_lag + int(np.argmax(corr[min_lag:max_lag]))
    return sample_rate / lag if lag else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "text",
        nargs="?",
        default=(
            "Hello. I am Hugo, your personal healthcare companion. "
            "[chuckle] How are you feeling today?"
        ),
    )
    parser.add_argument("--out", default="out/tts_preview.wav")
    parser.add_argument("--mock", action="store_true", help="Use the tone mock, not the model")
    args = parser.parse_args()

    cfg = HugoSettings.from_env()
    engine = ChatterboxTurboEngine(
        backend="mock" if args.mock else cfg.tts_backend,
        device=cfg.tts_device,
        model_id=cfg.tts_model_id,
        model_path=cfg.tts_model_path or None,
        prompt_audio_path=cfg.tts_prompt_audio or None,
        temperature=cfg.tts_temperature,
        top_p=cfg.tts_top_p,
        repetition_penalty=cfg.tts_repetition_penalty,
    )

    print(f"[i] voice={engine.voice} model={engine._model_path} device={engine._device}")
    speech = engine.synthesize(args.text)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(speech.wav_bytes)

    with wave.open(str(out), "rb") as wf:
        sample_rate = wf.getframerate()
        nframes = wf.getnframes()
        pcm = wf.readframes(nframes)
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    frames = extract_lipsync_frames(speech.wav_bytes, fps=cfg.lipsync_fps)

    print(
        json.dumps(
            {
                "out": str(out),
                "voice": speech.voice,
                "sample_rate": sample_rate,
                "duration_seconds": round(speech.duration_seconds, 2),
                "bytes": len(speech.wav_bytes),
                "approx_f0_hz": round(estimate_f0(samples, sample_rate) or 0.0, 1),
                "lipsync_frames": len(frames),
                "peak_viseme": max((f.viseme for f in frames), default="none"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
