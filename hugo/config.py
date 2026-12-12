"""Typed configuration and environment loader for the Hugo Companion System."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(dotenv_path: Path) -> None:
    """Populate os.environ from a .env file without overriding existing vars."""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _get_bool(name: str, default: bool) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _get_float(name: str, default: float) -> float:
    val = os.environ.get(name)
    return float(val) if val is not None else default


def _get_int(name: str, default: int) -> int:
    val = os.environ.get(name)
    return int(val) if val is not None else default


@dataclass(slots=True)
class HugoSettings:
    """Runtime settings for the Hugo laptop server and hardware bridges."""

    # Hack Club AI API
    ai_base_url: str = "https://ai.hackclub.com/proxy/v1"
    ai_api_key: str = ""
    ai_model: str = "openai/gpt-4o-mini"
    ai_timeout_seconds: float = 30.0

    # Server & Database
    host: str = "0.0.0.0"
    port: int = 8000
    db_path: str = "data/hugo.db"

    # Serial / Arduino
    serial_port: str = "/dev/ttyUSB0"
    serial_baud: int = 115200
    mock_serial: bool = False

    # Sensor & Proximity Thresholds
    proximity_threshold_cm: float = 80.0
    sensor_tick_seconds: float = 15.0
    high_pain_threshold: int = 7

    # Default sensor baselines
    default_temp_min_c: float = 18.0
    default_temp_max_c: float = 28.0
    default_humidity_min_pct: float = 25.0
    default_humidity_max_pct: float = 70.0
    default_hr_min_bpm: float = 50.0
    default_hr_max_bpm: float = 110.0

    # Voice & TTS (Chatterbox-Turbo 350M)
    tts_backend: str = "chatterbox_turbo"
    tts_device: str = "cuda"
    tts_model_id: str = "ResembleAI/chatterbox-turbo"
    tts_model_path: str = ""       # local weights dir; auto-detected if empty
    tts_prompt_audio: str = ""     # reference clip (male voice); auto-detected if empty
    tts_temperature: float = 0.8
    tts_top_p: float = 0.95
    tts_repetition_penalty: float = 1.2
    lipsync_fps: int = 30

    # Session Gate & Security
    satisfaction_phrase: str = "i am satisfied with my care"
    admin_token: str = ""
    caregiver_webhook_url: str = ""
    caregiver_name: str = "Primary Caregiver"

    extra: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls, env_file: str | Path | None = ".env") -> HugoSettings:
        """Load settings from environment variables and an optional .env file."""
        if env_file is not None:
            _load_dotenv(Path(env_file))

        return cls(
            ai_base_url=os.environ.get(
                "HACKCLUB_AI_BASE_URL", "https://ai.hackclub.com/proxy/v1"
            ).rstrip("/"),
            ai_api_key=os.environ.get("HACKCLUB_AI_API_KEY", ""),
            ai_model=os.environ.get("HACKCLUB_AI_MODEL", "openai/gpt-4o-mini"),
            ai_timeout_seconds=_get_float("HACKCLUB_AI_TIMEOUT_SECONDS", 30.0),
            host=os.environ.get("HUGO_HOST", "0.0.0.0"),
            port=_get_int("HUGO_PORT", 8000),
            db_path=os.environ.get("HUGO_DB_PATH", "data/hugo.db"),
            serial_port=os.environ.get("HUGO_SERIAL_PORT", "/dev/ttyUSB0"),
            serial_baud=_get_int("HUGO_SERIAL_BAUD", 115200),
            mock_serial=_get_bool("HUGO_MOCK_SERIAL", False),
            proximity_threshold_cm=_get_float("HUGO_PROXIMITY_THRESHOLD_CM", 80.0),
            sensor_tick_seconds=_get_float("HUGO_SENSOR_TICK_SECONDS", 15.0),
            high_pain_threshold=_get_int("HUGO_HIGH_PAIN_THRESHOLD", 7),
            tts_backend=os.environ.get("HUGO_TTS_BACKEND", "chatterbox_turbo"),
            tts_device=os.environ.get("HUGO_TTS_DEVICE", "cuda"),
            tts_model_id=os.environ.get(
                "HUGO_TTS_MODEL_ID", "ResembleAI/chatterbox-turbo"
            ),
            tts_model_path=os.environ.get("HUGO_TTS_MODEL_PATH", ""),
            tts_prompt_audio=os.environ.get("HUGO_TTS_PROMPT_AUDIO", ""),
            tts_temperature=_get_float("HUGO_TTS_TEMPERATURE", 0.8),
            tts_top_p=_get_float("HUGO_TTS_TOP_P", 0.95),
            tts_repetition_penalty=_get_float("HUGO_TTS_REPETITION_PENALTY", 1.2),
            lipsync_fps=_get_int("HUGO_LIPSYNC_FPS", 30),
            admin_token=os.environ.get("HUGO_ADMIN_TOKEN", ""),
            caregiver_webhook_url=os.environ.get("HUGO_CAREGIVER_WEBHOOK_URL", ""),
            caregiver_name=os.environ.get("HUGO_CAREGIVER_NAME", "Primary Caregiver"),
        )
