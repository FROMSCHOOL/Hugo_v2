"""Train Hugo's cough classifier using freesound_community-cough-46034.mp3 + non-cough negatives."""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import torchaudio
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hugo.sensors.biomarkers import extract_cough_features


def _load_mono_16k(path: Path) -> np.ndarray:
    wav, sr = torchaudio.load(str(path))
    if wav.shape[0] > 1:
        wav = wav.mean(dim=0, keepdim=True)
    if sr != 16000:
        wav = torchaudio.functional.resample(wav, sr, 16000)
    arr = wav.squeeze(0).numpy().astype(np.float32)
    mx = float(np.max(np.abs(arr)))
    if mx > 1.0:
        arr = arr / mx
    return arr


def main() -> None:
    rng = np.random.default_rng(42)
    cough_mp3 = ROOT / "freesound_community-cough-46034.mp3"
    if not cough_mp3.exists():
        raise FileNotFoundError(f"Missing cough training file: {cough_mp3}")

    positives: list[np.ndarray] = []
    negatives: list[np.ndarray] = []

    # 1. Load primary cough audio + optional secondary cough sample
    cough_sources = [cough_mp3]
    extra_cough = ROOT.parent / "out" / "06_cough.wav"
    if extra_cough.exists():
        cough_sources.append(extra_cough)

    for src in cough_sources:
        audio = _load_mono_16k(src)
        win_len = 8000  # 0.5s windows
        hop = 2000      # 0.125s hop
        for start in range(0, max(1, len(audio) - win_len), hop):
            seg = audio[start : start + win_len]
            if float(np.sqrt(np.mean(seg * seg))) >= 0.025:
                positives.append(seg)
        # Also include full/1.0s chunks containing bursts
        for start in range(0, max(1, len(audio) - 16000), 4000):
            seg = audio[start : start + 16000]
            if float(np.sqrt(np.mean(seg * seg))) >= 0.025:
                positives.append(seg)

    # Augment cough windows (gain scaling, mild room noise, time shift)
    aug_pos: list[np.ndarray] = []
    for seg in positives:
        aug_pos.append(seg)
        for gain in (0.45, 0.75, 1.15):
            noisy = np.clip(seg * gain + rng.normal(0.0, 0.008, size=seg.shape).astype(np.float32), -1.0, 1.0)
            aug_pos.append(noisy)
            shifted = np.roll(noisy, int(rng.integers(-1200, 1200)))
            aug_pos.append(shifted)

    # 2. Load real speech / non-cough WAVs if available in ../out or ../voices
    for folder in (ROOT.parent / "out", ROOT.parent / "voices"):
        if not folder.exists():
            continue
        for wav_path in folder.glob("*.wav"):
            if "cough" in wav_path.name.lower():
                continue
            try:
                arr = _load_mono_16k(wav_path)
                for start in range(0, max(1, len(arr) - 12000), 4000):
                    seg = arr[start : start + 12000]
                    if float(np.sqrt(np.mean(seg * seg))) >= 0.015:
                        negatives.append(seg)
            except Exception:
                continue

    # 3. Synthesize diverse speech-like harmonic formants + ambient noise negatives
    t_grid = np.linspace(0, 0.8, 12800, endpoint=False, dtype=np.float32)
    for _ in range(max(120, len(aug_pos))):
        f0 = float(rng.uniform(100.0, 260.0))
        sig = (
            0.45 * np.sin(2 * np.pi * f0 * t_grid)
            + 0.25 * np.sin(2 * np.pi * (2 * f0) * t_grid)
            + 0.15 * np.sin(2 * np.pi * (3 * f0) * t_grid)
            + 0.10 * np.sin(2 * np.pi * rng.uniform(500.0, 1800.0) * t_grid)
        )
        # Smooth syllable amplitude envelope (speech-like, not explosive cough)
        env = 0.5 + 0.5 * np.sin(2 * np.pi * rng.uniform(2.0, 5.0) * t_grid)
        speech_like = (sig * env * float(rng.uniform(0.15, 0.6))).astype(np.float32)
        speech_like += rng.normal(0.0, 0.01, size=speech_like.shape).astype(np.float32)
        negatives.append(speech_like)

        # Steady noise / room hum
        noise = rng.normal(0.0, float(rng.uniform(0.02, 0.12)), size=12800).astype(np.float32)
        negatives.append(noise)

    X = np.vstack(
        [extract_cough_features(s, 16000) for s in aug_pos]
        + [extract_cough_features(s, 16000) for s in negatives]
    )
    y = np.array([1] * len(aug_pos) + [0] * len(negatives), dtype=np.int64)

    X_train, X_val, y_train, y_val = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    clf = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("rf", RandomForestClassifier(n_estimators=140, random_state=42, class_weight="balanced")),
        ]
    )
    clf.fit(X_train, y_train)
    preds = clf.predict(X_val)
    acc = accuracy_score(y_val, preds)
    print(f"Positives: {len(aug_pos)}, Negatives: {len(negatives)}, Val Accuracy: {acc:.4f}")
    print(classification_report(y_val, preds, target_names=["non_cough", "cough"]))

    out_path = ROOT / "models" / "cough_classifier.joblib"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(clf, out_path)
    print(f"Saved trained cough model to: {out_path}")


if __name__ == "__main__":
    main()
