"""Settings for ports, polling intervals, comfort/lollipop triggers, and AI/TTS endpoints."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass(slots=True)
class SpineConfig:
    """Central configuration for the Hugo laptop spine."""

    # Server & Serial Ports
    server_host: str = "0.0.0.0"
    server_port: int = 8000
    serial_port: str = "COM3"
    serial_baud: int = 115200
    mock_serial: bool = True

    # Polling & Sensor Limits
    sensor_tick_seconds: float = 15.0
    proximity_threshold_cm: float = 80.0
    temp_min_c: float = 18.0
    temp_max_c: float = 28.0
    humidity_min_pct: float = 25.0
    humidity_max_pct: float = 70.0
    high_pain_threshold: int = 7

    # Comfort / Lollipop Triggers & Exit Gate
    default_comfort_style: str = "lollipop"
    lollipop_triggers: tuple[str, ...] = (
        "sad", "upset", "stressed", "anxious", "tired", "lonely", "hug", "lollipop", "comfort", "ow",
    )
    exit_phrase: str = "i am satisfied with my care"

    # AI & Voice Endpoints
    hackclub_ai_base_url: str = "https://ai.hackclub.com/proxy/v1"
    hackclub_ai_api_key: str = ""
    hackclub_ai_model: str = "openai/gpt-4o-mini"
    tts_engine: str = "ChatterboxTurboTTS"
    tts_model_path: str = "../models/chatterbox-turbo"
    tts_prompt_audio: str = "../voices/male.wav"

    # SQLite Memory
    db_path: str = "data/hugo_spine.db"
    extra: dict[str, str] = field(default_factory=dict)


def load_spine_config(env_file: str | Path | None = ".env") -> SpineConfig:
    """Load SpineConfig from .env and environment variables."""
    if env_file is not None:
        _load_dotenv(Path(env_file))

    return SpineConfig(
        server_host=os.environ.get("HUGO_HOST", "0.0.0.0"),
        server_port=int(os.environ.get("HUGO_PORT", "8000")),
        serial_port=os.environ.get("HUGO_SERIAL_PORT", "COM3"),
        serial_baud=int(os.environ.get("HUGO_SERIAL_BAUD", "115200")),
        mock_serial=os.environ.get("HUGO_MOCK_SERIAL", "true").lower() in {"1", "true", "yes"},
        sensor_tick_seconds=float(os.environ.get("HUGO_SENSOR_TICK_SECONDS", "15.0")),
        proximity_threshold_cm=float(os.environ.get("HUGO_PROXIMITY_THRESHOLD_CM", "80.0")),
        high_pain_threshold=int(os.environ.get("HUGO_HIGH_PAIN_THRESHOLD", "7")),
        hackclub_ai_base_url=os.environ.get("HACKCLUB_AI_BASE_URL", "https://ai.hackclub.com/proxy/v1").rstrip("/"),
        hackclub_ai_api_key=os.environ.get("HACKCLUB_AI_API_KEY", ""),
        hackclub_ai_model=os.environ.get("HACKCLUB_AI_MODEL", "openai/gpt-4o-mini"),
        tts_model_path=os.environ.get("HUGO_TTS_MODEL_PATH", "../models/chatterbox-turbo"),
        tts_prompt_audio=os.environ.get("HUGO_TTS_PROMPT_AUDIO", "../voices/male.wav"),
        db_path=os.environ.get("HUGO_SPINE_DB_PATH", "data/hugo_spine.db"),
    )
