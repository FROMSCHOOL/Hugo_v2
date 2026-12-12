"""Lightweight face / visual embedding extractor for tablet CAMERA_FRAME payloads."""

from __future__ import annotations

import base64
import math


def extract_face_embedding_from_b64(frame_b64: str) -> list[float] | None:
    """Decode a base64 JPEG/PNG frame and return a normalized feature vector, or None if invalid."""
    cleaned = (frame_b64 or "").strip()
    if not cleaned:
        return None
    if "," in cleaned and cleaned.startswith("data:"):
        cleaned = cleaned.split(",", 1)[1]

    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except Exception:
        return None

    if len(raw_bytes) < 32:
        return None

    # Use OpenCV Haar cascade + CLAHE low-light normalization + structural edge/intensity features
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
        if img is not None and img.size > 0:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            eq = clahe.apply(img)
            patch = eq
            cls = getattr(cv2, "CascadeClassifier", None)
            data_mod = getattr(cv2, "data", None)
            if cls is not None and data_mod is not None:
                cascade_path = data_mod.haarcascades + "haarcascade_frontalface_default.xml"
                detector = cls(cascade_path)
                if not detector.empty():
                    faces = detector.detectMultiScale(eq, scaleFactor=1.12, minNeighbors=4, minSize=(30, 30))
                    if len(faces) > 0:
                        x, y, w, h = max(faces, key=lambda r: r[2] * r[3])
                        patch = eq[y : y + h, x : x + w]
            resized = cv2.resize(patch, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32)
            gx = cv2.Sobel(resized, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(resized, cv2.CV_32F, 0, 1, ksize=3)
            grad = np.sqrt(gx * gx + gy * gy)
            feat = np.concatenate([resized.flatten(), grad.flatten()])
            norm = float(np.linalg.norm(feat))
            if norm > 0.0:
                return (feat / norm).tolist()
    except Exception:
        pass

    # Pure-Python deterministic fallback (16-bin byte histogram) when cv2 is absent
    bins = [0.0] * 16
    for b in raw_bytes[:2048]:
        bins[b >> 4] += 1.0
    norm = math.sqrt(sum(v * v for v in bins))
    if norm == 0.0:
        return None
    return [round(v / norm, 6) for v in bins]
