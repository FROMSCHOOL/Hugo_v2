"""Scheduled sensor polling and baseline anomaly comparison for Hugo."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from hugo.db.store import DEFAULT_BASELINE, ProfileStore
from hugo.events.bus import AsyncEventBus
from hugo.events.models import EventType, normalize_event

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SensorReading:
    """Latest telemetry snapshot from Arduino/ESP32 sensors (HC-SR04, DHT, ECG, EMG, MQ-135)."""

    distance_cm: float | None = None
    temp_c: float | None = None
    humidity_pct: float | None = None
    heart_rate_bpm: float | None = None
    ecg_raw: float | None = None
    ecg_leads_off: bool | None = None
    emg_raw: float | None = None
    mq135_raw: float | None = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Serialize non-None readings to a dictionary."""
        data: dict[str, Any] = {"timestamp": self.timestamp}
        if self.distance_cm is not None:
            data["distance_cm"] = self.distance_cm
        if self.temp_c is not None:
            data["temp_c"] = self.temp_c
        if self.humidity_pct is not None:
            data["humidity_pct"] = self.humidity_pct
        if self.heart_rate_bpm is not None:
            data["heart_rate_bpm"] = self.heart_rate_bpm
        if self.ecg_raw is not None:
            data["ecg_raw"] = self.ecg_raw
        if self.ecg_leads_off is not None:
            data["ecg_leads_off"] = self.ecg_leads_off
        if self.emg_raw is not None:
            data["emg_raw"] = self.emg_raw
        if self.mq135_raw is not None:
            data["mq135_raw"] = self.mq135_raw
        return data


@dataclass(slots=True)
class MonitoringSchedule:
    """Per-sensor scheduled monitoring intervals for ECG, EMG, and MQ-135."""

    ecg_enabled: bool = True
    ecg_interval_s: float = 60.0
    emg_enabled: bool = True
    emg_interval_s: float = 90.0
    mq135_enabled: bool = True
    mq135_interval_s: float = 60.0
    last_ecg_ts: float = 0.0
    last_emg_ts: float = 0.0
    last_mq135_ts: float = 0.0

    def due_checks(self, now: float | None = None) -> list[str]:
        t = now if now is not None else time.time()
        due: list[str] = []
        if self.ecg_enabled and (t - self.last_ecg_ts) >= self.ecg_interval_s:
            self.last_ecg_ts = t
            due.append("ECG")
        if self.emg_enabled and (t - self.last_emg_ts) >= self.emg_interval_s:
            self.last_emg_ts = t
            due.append("EMG")
        if self.mq135_enabled and (t - self.last_mq135_ts) >= self.mq135_interval_s:
            self.last_mq135_ts = t
            due.append("MQ135")
        return due

    def to_dict(self) -> dict[str, Any]:
        return {
            "ecg_enabled": self.ecg_enabled,
            "ecg_interval_s": self.ecg_interval_s,
            "emg_enabled": self.emg_enabled,
            "emg_interval_s": self.emg_interval_s,
            "mq135_enabled": self.mq135_enabled,
            "mq135_interval_s": self.mq135_interval_s,
        }


@dataclass(slots=True)
class AnomalyReport:
    """Outcome of comparing a SensorReading against a user's saved baseline."""

    has_anomaly: bool
    anomalies: list[str] = field(default_factory=list)
    summary: str = "All sensor readings are within normal baseline."


def compare_to_baseline(
    reading: SensorReading | dict[str, Any],
    baseline: dict[str, dict[str, float]] | None = None,
) -> AnomalyReport:
    """Compare sensor values against saved min/max baseline thresholds."""
    limits = baseline or DEFAULT_BASELINE
    values = reading.to_dict() if isinstance(reading, SensorReading) else dict(reading)
    anomalies: list[str] = []

    for metric in ("temp_c", "humidity_pct", "heart_rate_bpm", "ecg_raw", "emg_raw", "mq135_raw"):
        val = values.get(metric)
        bounds = limits.get(metric)
        if val is None or bounds is None:
            continue
        low = bounds.get("min")
        high = bounds.get("max")
        if low is not None and val < low:
            anomalies.append(f"{metric} is below baseline ({val:.1f} < {low:.1f})")
        elif high is not None and val > high:
            anomalies.append(f"{metric} is above baseline ({val:.1f} > {high:.1f})")

    if values.get("ecg_leads_off") is True:
        anomalies.append("ECG leads are disconnected (check chest electrodes)")

    if not anomalies:
        return AnomalyReport(has_anomaly=False)

    return AnomalyReport(
        has_anomaly=True,
        anomalies=anomalies,
        summary="; ".join(anomalies),
    )


def assess_safety_status(
    reading: SensorReading | dict[str, Any],
    *,
    ecg_active: bool = False,
) -> dict[str, str]:
    """Classify overall environment and biometric telemetry as SAFE, CAUTION, or HARMFUL."""
    values = reading.to_dict() if isinstance(reading, SensorReading) else dict(reading)
    reasons_harmful: list[str] = []
    reasons_caution: list[str] = []

    mq = values.get("mq135_raw")
    if mq is not None:
        mq_v = float(mq)
        if mq_v >= 650:
            reasons_harmful.append(f"Poor/harmful air quality (MQ-135 {mq_v:.0f})")
        elif mq_v >= 420:
            reasons_caution.append(f"Moderate air quality — ventilate room (MQ-135 {mq_v:.0f})")

    temp = values.get("temp_c")
    if temp is not None:
        t_v = float(temp)
        if t_v > 0.0:
            if t_v >= 38.0 or t_v <= 10.0:
                reasons_harmful.append(f"Unsafe room temperature ({t_v:.1f} °C)")
            elif t_v >= 32.0 or t_v < 18.0:
                reasons_caution.append(f"Uncomfortable room temperature ({t_v:.1f} °C)")

    hum = values.get("humidity_pct")
    if hum is not None:
        h_v = float(hum)
        if h_v > 0.0 and (h_v > 75.0 or h_v < 20.0):
            reasons_caution.append(f"Humidity outside comfort range ({h_v:.0f}%)")

    hr = values.get("heart_rate_bpm")
    if hr is not None:
        hr_v = float(hr)
        if hr_v > 130.0 or hr_v < 45.0:
            reasons_harmful.append(f"Heart rate outside safe zone ({hr_v:.0f} bpm)")
        elif hr_v > 105.0 or hr_v < 52.0:
            reasons_caution.append(f"Heart rate slightly elevated/low ({hr_v:.0f} bpm)")

    if ecg_active and values.get("ecg_leads_off") is True:
        reasons_caution.append("ECG leads disconnected during checkup")

    if reasons_harmful:
        return {
            "level": "HARMFUL",
            "label": "NOT SAFE / HARMFUL",
            "reason": "; ".join(reasons_harmful),
        }
    if reasons_caution:
        return {
            "level": "CAUTION",
            "label": "CAUTION / WATCH",
            "reason": "; ".join(reasons_caution),
        }
    return {
        "level": "SAFE",
        "label": "SAFE / GOOD",
        "reason": "All active readings are within safe, comfortable limits.",
    }


class ScheduledSensorLoop:
    """Async timer loop that periodically polls sensors and publishes SCHEDULED_TICK."""

    def __init__(
        self,
        bus: AsyncEventBus,
        store: ProfileStore,
        *,
        interval_seconds: float = 15.0,
        reading_provider: Callable[[], SensorReading] | None = None,
    ) -> None:
        self._bus = bus
        self._store = store
        self._interval = interval_seconds
        self._provider = reading_provider or (lambda: SensorReading())
        self._latest = SensorReading()
        self._running = False
        self._task: asyncio.Task[None] | None = None

    def update_reading(self, reading: SensorReading) -> None:
        """Update the latest cached sensor reading from the serial bridge."""
        self._latest = reading

    @property
    def latest_reading(self) -> SensorReading:
        return self._latest

    async def tick_once(self) -> None:
        """Collect latest reading, log it, and emit a SCHEDULED_TICK event."""
        reading = self._provider() if self._provider is not None else self._latest
        if reading.temp_c is None and self._latest.temp_c is not None:
            reading = self._latest
        event = normalize_event(
            EventType.SCHEDULED_TICK,
            source="sensor_scheduler",
            payload={"readings": reading.to_dict()},
        )
        await self._bus.publish(event)

    async def _loop(self) -> None:
        while self._running:
            try:
                await asyncio.sleep(self._interval)
                await self.tick_once()
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error during scheduled sensor tick")

    def start(self) -> None:
        """Start the periodic sensor polling task."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="hugo-sensor-scheduler")

    async def stop(self) -> None:
        """Stop the periodic sensor polling task."""
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
