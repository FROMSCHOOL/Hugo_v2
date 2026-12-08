"""Chatterbox-Turbo (350M) TTS engine and lip-sync envelope generator."""

from baymax.tts.engine import (
    SUPPORTED_PARALINGUISTIC_TAGS,
    ChatterboxTurboEngine,
    SynthesizedSpeech,
    sanitize_tagged_script,
)
from baymax.tts.lipsync import LipSyncFrame, extract_lipsync_frames

__all__ = [
    "SUPPORTED_PARALINGUISTIC_TAGS",
    "ChatterboxTurboEngine",
    "LipSyncFrame",
    "SynthesizedSpeech",
    "extract_lipsync_frames",
    "sanitize_tagged_script",
]
