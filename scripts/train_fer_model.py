"""Train Hugo's PyTorch Facial Expression Recognition (FER) CNN -> models/hugo_fer.pt."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hugo.sensors.rppg_fer import FER_LABELS, _build_fer_cnn

# Map FER2013 7-class indices (0:Angry, 1:Disgust, 2:Fear, 3:Happy, 4:Sad, 5:Surprise, 6:Neutral)
# to Hugo's 6 care classes: ("neutral", "happy", "sad", "angry", "surprised", "pain_distress")
_FER2013_TO_HUGO = {0: 3, 1: 5, 2: 5, 3: 1, 4: 2, 5: 4, 6: 0}


def load_fer2013_csv(csv_path: Path, max_rows: int = 12000) -> tuple[np.ndarray, np.ndarray] | None:
    if not csv_path.exists():
        return None
    xs: list[np.ndarray] = []
    ys: list[int] = []
    with csv_path.open("r", encoding="utf-8", errors="ignore") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader):
            if idx >= max_rows:
                break
            try:
                emo = int(row["emotion"])
                pixels = np.fromstring(row["pixels"], sep=" ", dtype=np.uint8).reshape(48, 48)
                patch = cv2.resize(pixels, (32, 32), interpolation=cv2.INTER_AREA)
                xs.append(patch)
                ys.append(_FER2013_TO_HUGO.get(emo, 0))
            except Exception:
                continue
    if not xs:
        return None
    return np.stack(xs), np.array(ys, dtype=np.int64)


def generate_augmented_expression_dataset(samples_per_class: int = 350) -> tuple[np.ndarray, np.ndarray]:
    """Generate a clean 32x32 facial-geometry training set when external CSV is absent."""
    rng = np.random.default_rng(42)
    xs: list[np.ndarray] = []
    ys: list[int] = []
    for cls_idx, label in enumerate(FER_LABELS):
        for _ in range(samples_per_class):
            img = np.full((32, 32), 145 + rng.integers(-15, 16), dtype=np.uint8)
            cv2.ellipse(img, (16, 16), (11, 13), 0, 0, 360, 175, -1)
            # Eyes
            eye_y = 11 if label != "surprised" else 10
            cv2.circle(img, (11, eye_y), 2, 45, -1)
            cv2.circle(img, (21, eye_y), 2, 45, -1)
            # Eyebrows & mouth geometry per emotion
            if label == "neutral":
                cv2.line(img, (9, 8), (13, 8), 55, 1)
                cv2.line(img, (19, 8), (23, 8), 55, 1)
                cv2.line(img, (12, 22), (20, 22), 55, 1)
            elif label == "happy":
                cv2.line(img, (9, 7), (13, 7), 55, 1)
                cv2.line(img, (19, 7), (23, 7), 55, 1)
                cv2.ellipse(img, (16, 20), (5, 3), 0, 0, 180, 45, 2)
            elif label == "sad":
                cv2.line(img, (9, 9), (13, 8), 55, 1)
                cv2.line(img, (19, 8), (23, 9), 55, 1)
                cv2.ellipse(img, (16, 24), (5, 3), 0, 180, 360, 50, 2)
            elif label == "angry":
                cv2.line(img, (9, 7), (13, 10), 40, 2)
                cv2.line(img, (23, 7), (19, 10), 40, 2)
                cv2.line(img, (12, 23), (20, 23), 40, 2)
            elif label == "surprised":
                cv2.ellipse(img, (11, 7), (2, 1), 0, 180, 360, 55, 1)
                cv2.ellipse(img, (21, 7), (2, 1), 0, 180, 360, 55, 1)
                cv2.circle(img, (16, 23), 3, 40, -1)
            elif label == "pain_distress":
                cv2.line(img, (8, 9), (13, 8), 35, 2)
                cv2.line(img, (24, 9), (19, 8), 35, 2)
                cv2.ellipse(img, (16, 23), (5, 2), 0, 180, 360, 35, 2)

            # Random shift, slight rotation & Gaussian noise
            dx, dy = int(rng.integers(-2, 3)), int(rng.integers(-2, 3))
            mat = np.float32([[1, 0, dx], [0, 1, dy]])
            warped = cv2.warpAffine(img, mat, (32, 32), borderMode=cv2.BORDER_REPLICATE)
            noise = rng.normal(0, 6.0, size=(32, 32))
            noisy = np.clip(warped.astype(np.float32) + noise, 0, 255).astype(np.uint8)
            xs.append(noisy)
            ys.append(cls_idx)
    return np.stack(xs), np.array(ys, dtype=np.int64)


def train(csv_path: Path | None = None, epochs: int = 18) -> Path:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    loaded = load_fer2013_csv(csv_path) if csv_path else None
    if loaded is not None:
        X, y = loaded
        print(f"Loaded {len(X)} samples from {csv_path}")
    else:
        X, y = generate_augmented_expression_dataset(samples_per_class=400)
        print(f"Generated {len(X)} augmented facial-expression samples across {len(FER_LABELS)} classes")

    tensor_x = torch.from_numpy(X.astype(np.float32) / 255.0).unsqueeze(1)
    tensor_y = torch.from_numpy(y)
    ds = TensorDataset(tensor_x, tensor_y)
    loader = DataLoader(ds, batch_size=64, shuffle=True)

    model = _build_fer_cnn().to(device)
    opt = torch.optim.Adam(model.parameters(), lr=1.5e-3)
    loss_fn = nn.CrossEntropyLoss()

    for ep in range(1, epochs + 1):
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
        if ep in (1, epochs):
            print(f"Epoch {ep}/{epochs} acc={correct / max(1, total):.3f} device={device}")

    out_path = ROOT / "models" / "hugo_fer.pt"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), str(out_path))
    print(f"Saved trained FER model to {out_path}")
    return out_path


if __name__ == "__main__":
    candidate = ROOT / "data" / "fer" / "fer2013.csv"
    train(candidate if candidate.exists() else None)
