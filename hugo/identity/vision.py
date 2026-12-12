"""Lightweight face / visual embedding extractor for tablet CAMERA_FRAME payloads."""

from __future__ import annotations

import base64
import math
from pathlib import Path

_ULTRAFACE_SESS = None
_MOBILEFACENET_SESS = None


def _get_ultraface_session():
    global _ULTRAFACE_SESS
    if _ULTRAFACE_SESS is not None:
        return _ULTRAFACE_SESS
    model_path = Path(__file__).resolve().parents[2] / "models" / "version-RFB-320.onnx"
    if not model_path.exists():
        return None
    try:
        import onnxruntime as ort  # type: ignore

        _ULTRAFACE_SESS = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        return _ULTRAFACE_SESS
    except Exception:
        return None


def _get_mobilefacenet_session():
    global _MOBILEFACENET_SESS
    if _MOBILEFACENET_SESS is not None:
        return _MOBILEFACENET_SESS
    model_path = Path(__file__).resolve().parents[2] / "models" / "mobilefacenet.onnx"
    if not model_path.exists():
        return None
    try:
        import onnxruntime as ort  # type: ignore

        _MOBILEFACENET_SESS = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        return _MOBILEFACENET_SESS
    except Exception:
        return None


def extract_deep_face_embedding(img_bgr) -> list[float] | None:
    """Compute a normalized 128-dim deep neural face embedding via MobileFaceNet ONNX."""
    sess = _get_mobilefacenet_session()
    if sess is None or img_bgr is None or img_bgr.size == 0:
        return None
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        rgb = cv2.cvtColor(cv2.resize(img_bgr, (112, 112)), cv2.COLOR_BGR2RGB).astype(np.float32)
        rgb = (rgb - 127.5) / 128.0
        inp = np.transpose(rgb, (2, 0, 1))[None, ...]
        in_names = [i.name for i in sess.get_inputs()]
        feed = {name: inp for name in in_names}
        emb = sess.run(None, feed)[0][0].astype(np.float32)
        norm = float(np.linalg.norm(emb))
        if norm > 0.0:
            return (emb / norm).tolist()
    except Exception:
        return None
    return None


def detect_face_bbox_ultraface(img_bgr) -> tuple[int, int, int, int] | None:
    """Detect primary face bounding box (x1, y1, x2, y2) using pretrained UltraFace ONNX."""
    sess = _get_ultraface_session()
    if sess is None or img_bgr is None or img_bgr.size == 0:
        return None
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        h, w = img_bgr.shape[:2]
        rgb = cv2.cvtColor(cv2.resize(img_bgr, (320, 240)), cv2.COLOR_BGR2RGB).astype(np.float32)
        rgb = (rgb - 127.0) / 128.0
        inp = np.transpose(rgb, (2, 0, 1))[None, ...]
        scores, boxes = sess.run(None, {sess.get_inputs()[0].name: inp})
        probs = scores[0, :, 1]
        best_idx = int(np.argmax(probs))
        if float(probs[best_idx]) < 0.60:
            return None
        x1, y1, x2, y2 = boxes[0, best_idx]
        return (
            max(0, int(x1 * w)),
            max(0, int(y1 * h)),
            min(w, int(x2 * w)),
            min(h, int(y2 * h)),
        )
    except Exception:
        return None


def _get_mobilefacenet_session():
    global _MOBILEFACENET_SESS
    if _MOBILEFACENET_SESS is not None:
        return _MOBILEFACENET_SESS
    model_path = Path(__file__).resolve().parents[2] / "models" / "mobilefacenet.onnx"
    if not model_path.exists():
        return None
    try:
        import onnxruntime as ort  # type: ignore

        _MOBILEFACENET_SESS = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        return _MOBILEFACENET_SESS
    except Exception:
        return None


def extract_deep_face_embedding(img_bgr) -> list[float] | None:
    """Compute a normalized 128-dim deep neural face embedding via MobileFaceNet ONNX."""
    sess = _get_mobilefacenet_session()
    if sess is None or img_bgr is None or img_bgr.size == 0:
        return None
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        rgb = cv2.cvtColor(cv2.resize(img_bgr, (112, 112)), cv2.COLOR_BGR2RGB).astype(np.float32)
        rgb = (rgb - 127.5) / 128.0
        inp = np.transpose(rgb, (2, 0, 1))[None, ...]
        in_names = [i.name for i in sess.get_inputs()]
        feed = {name: inp for name in in_names}
        emb = sess.run(None, feed)[0][0].astype(np.float32)
        norm = float(np.linalg.norm(emb))
        if norm > 0.0:
            return (emb / norm).tolist()
    except Exception:
        return None
    return None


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
        img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        img = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr is not None else None
        if img is not None and img.size > 0:
            bbox = detect_face_bbox_ultraface(img_bgr)
            face_bgr = img_bgr[bbox[1] : bbox[3], bbox[0] : bbox[2]] if (bbox is not None and bbox[2] > bbox[0] + 12 and bbox[3] > bbox[1] + 12) else img_bgr
            deep_emb = extract_deep_face_embedding(face_bgr)
            if deep_emb is not None:
                return deep_emb

            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            eq = clahe.apply(img)
            patch = eq
            if bbox is not None and bbox[2] > bbox[0] + 12 and bbox[3] > bbox[1] + 12:
                patch = eq[bbox[1] : bbox[3], bbox[0] : bbox[2]]
            else:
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
