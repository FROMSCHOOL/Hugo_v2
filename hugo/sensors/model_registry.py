"""Model registry and downloader for Hugo's online pretrained ONNX/PyTorch ML & DL models."""

from __future__ import annotations

import logging
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"

KNOWN_MODELS: dict[str, dict[str, str]] = {
    "ferplus": {
        "filename": "emotion-ferplus-8.onnx",
        "url": "https://github.com/onnx/models/raw/refs/heads/main/validated/vision/body_analysis/emotion_ferplus/model/emotion-ferplus-8.onnx",
    },
    "physnet_rppg": {
        "filename": "UBFC-rPPG_PhysNet_DiffNormalized.pth",
        "url": "https://raw.githubusercontent.com/ubicomplab/rPPG-Toolbox/refs/heads/main/final_model_release/UBFC-rPPG_PhysNet_DiffNormalized.pth",
    },
    "ultraface": {
        "filename": "version-RFB-320.onnx",
        "url": "https://github.com/onnx/models/raw/refs/heads/main/validated/vision/body_analysis/ultraface/models/version-RFB-320.onnx",
    },
    "arcface": {
        "filename": "arcfaceresnet100-8.onnx",
        "url": "https://github.com/onnx/models/raw/refs/heads/main/validated/vision/body_analysis/arcface/model/arcfaceresnet100-8.onnx",
    },
    "mobilefacenet": {
        "filename": "mobilefacenet.onnx",
        "url": "https://huggingface.co/sangwan001/findly-mobilefacenet/resolve/main/mobilefacenet.onnx",
    },
    "mobilenet_ssd": {
        "filename": "ssd_mobilenet_v1_12.onnx",
        "url": "https://github.com/onnx/models/raw/refs/heads/main/validated/vision/object_detection_segmentation/ssd-mobilenetv1/model/ssd_mobilenet_v1_12.onnx",
    },
}


def get_model_path(key: str, *, download: bool = False) -> Path | None:
    """Return local path to a registered model, optionally downloading if absent."""
    spec = KNOWN_MODELS.get(key)
    if not spec:
        return None
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    path = MODELS_DIR / spec["filename"]
    if path.exists() and path.stat().st_size > 1024:
        return path
    if not download:
        return None
    try:
        logger.info("Downloading model %s from %s...", key, spec["url"])
        urllib.request.urlretrieve(spec["url"], path)
        if path.exists() and path.stat().st_size > 1024:
            return path
    except Exception as exc:
        logger.warning("Model download failed for %s: %s", key, exc)
        if path.exists() and path.stat().st_size <= 1024:
            path.unlink(missing_ok=True)
    return None
