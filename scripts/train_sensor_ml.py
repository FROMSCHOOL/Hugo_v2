"""Train PyTorch 1D-CNN + IsolationForest on chest sensor time-series (ECG, EMG, MQ-135)."""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import torch
import torch.nn as nn
from sklearn.ensemble import IsolationForest
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SENSOR_CLASSES = ("normal", "elevated_stress", "air_voc_alert")


def build_sensor_1d_cnn() -> nn.Module:
    return nn.Sequential(
        nn.Conv1d(3, 16, kernel_size=3, padding=1),
        nn.ReLU(inplace=True),
        nn.Conv1d(16, 32, kernel_size=3, padding=1),
        nn.ReLU(inplace=True),
        nn.AdaptiveAvgPool1d(1),
        nn.Flatten(),
        nn.Linear(32, len(SENSOR_CLASSES)),
    )


def generate_sensor_windows(n_per_class: int = 300, seq_len: int = 32) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(7)
    t = np.linspace(0, 1, seq_len, dtype=np.float32)
    xs: list[np.ndarray] = []
    ys: list[int] = []

    for cls_idx, label in enumerate(SENSOR_CLASSES):
        for _ in range(n_per_class):
            if label == "normal":
                ecg = 1600 + 350 * np.sin(2 * np.pi * 1.2 * t) + rng.normal(0, 35, seq_len)
                emg = 600 + rng.normal(0, 90, seq_len)
                mq = 450 + rng.normal(0, 40, seq_len)
            elif label == "elevated_stress":
                ecg = 2100 + 650 * np.sin(2 * np.pi * 2.1 * t) + rng.normal(0, 70, seq_len)
                emg = 2400 + rng.normal(0, 260, seq_len)
                mq = 650 + rng.normal(0, 60, seq_len)
            else:  # air_voc_alert
                ecg = 1750 + 380 * np.sin(2 * np.pi * 1.4 * t) + rng.normal(0, 45, seq_len)
                emg = 800 + rng.normal(0, 120, seq_len)
                mq = 2450 + rng.normal(0, 180, seq_len)

            # Normalize into ~[0, 1] across 12-bit ADC range (0..4095)
            win = np.stack([ecg, emg, mq], axis=0).astype(np.float32) / 4095.0
            xs.append(np.clip(win, 0.0, 1.0))
            ys.append(cls_idx)

    return np.stack(xs), np.array(ys, dtype=np.int64)


def train_sensor_models() -> tuple[Path, Path]:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    X, y = generate_sensor_windows()

    # 1. PyTorch 1D-CNN classifier
    ds = TensorDataset(torch.from_numpy(X), torch.from_numpy(y))
    loader = DataLoader(ds, batch_size=64, shuffle=True)
    model = build_sensor_1d_cnn().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=2e-3)
    loss_fn = nn.CrossEntropyLoss()

    for ep in range(1, 21):
        model.train()
        correct = 0
        total = 0
        for bx, by in loader:
            bx, by = bx.to(device), by.to(device)
            opt.zero_grad()
            out = model(bx)
            loss = loss_fn(out, by)
            loss.backward()
            opt.step()
            correct += int((out.argmax(dim=-1) == by).sum().item())
            total += by.size(0)
        if ep in (1, 20):
            print(f"Sensor 1D-CNN Epoch {ep}/20 acc={correct / max(1, total):.3f} device={device}")

    models_dir = ROOT / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    cnn_path = models_dir / "hugo_sensor_cnn.pt"
    torch.save(model.state_dict(), str(cnn_path))

    # 2. scikit-learn IsolationForest on normal ECG/EMG/MQ-135 feature vectors
    normal_X = X[y == 0]
    feats = np.concatenate([normal_X.mean(axis=2), normal_X.std(axis=2)], axis=1)
    iforest = IsolationForest(contamination=0.05, random_state=42)
    iforest.fit(feats)
    iforest_path = models_dir / "hugo_sensor_iforest.joblib"
    joblib.dump(iforest, str(iforest_path))

    print(f"Saved {cnn_path} and {iforest_path}")
    return cnn_path, iforest_path


if __name__ == "__main__":
    train_sensor_models()
