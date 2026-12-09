"""Async USB serial bridge for Arduino LED eyes/mouth sync and sensor telemetry."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from baymax.events.bus import AsyncEventBus
from baymax.events.models import EventType, normalize_event
from baymax.sensors.scheduler import ScheduledSensorLoop, SensorReading
from baymax.tts.lipsync import LipSyncFrame

logger = logging.getLogger(__name__)


def format_led_command(eye_expression: str, mouth_amplitude: float) -> str:
    """Format a compact JSON command line for the Arduino firmware."""
    clamped = round(max(0.0, min(1.0, float(mouth_amplitude))), 3)
    payload = {"eye": eye_expression.strip().lower(), "mouth": clamped}
    return json.dumps(payload, separators=(",", ":")) + "\n"


def parse_arduino_line(raw_line: str) -> dict[str, Any] | None:
    """Parse a JSON line emitted by the Arduino over USB serial."""
    cleaned = raw_line.strip()
    if not cleaned.startswith("{"):
        return None
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        logger.debug("Ignoring malformed serial line: %r", cleaned)
        return None


class ArduinoSerialBridge:
    """Manages bidirectional JSON communication with the Arduino head & sensor node."""

    def __init__(
        self,
        bus: AsyncEventBus,
        sensor_loop: ScheduledSensorLoop | None = None,
        *,
        port: str = "/dev/ttyUSB0",
        baud: int = 115200,
        mock: bool = False,
        proximity_threshold_cm: float = 80.0,
    ) -> None:
        self._bus = bus
        self._sensor_loop = sensor_loop
        self._port = port
        self._baud = baud
        self._mock = mock
        self._proximity_threshold_cm = proximity_threshold_cm
        self._serial_conn: Any = None
        self._running = False
        self._read_task: asyncio.Task[None] | None = None
        self._sent_commands: list[str] = []

    @property
    def sent_commands(self) -> list[str]:
        """History of sent commands (useful for diagnostics and testing)."""
        return list(self._sent_commands)

    async def start(self) -> None:
        """Open the serial port (unless mock=True) and begin reading telemetry."""
        if self._running:
            return
        self._running = True

        if self._mock:
            logger.info("ArduinoSerialBridge running in MOCK mode.")
            return

        try:
            import serial  # type: ignore

            self._serial_conn = serial.Serial(self._port, self._baud, timeout=0.05)
            self._read_task = asyncio.create_task(self._read_loop(), name="arduino-serial-read")
            logger.info("Connected to Arduino on %s @ %d baud", self._port, self._baud)
        except Exception as exc:
            logger.warning("Could not open serial port %s (%s); falling back to mock mode.", self._port, exc)
            self._mock = True

    async def stop(self) -> None:
        """Close the serial port and stop background tasks."""
        self._running = False
        if self._read_task is not None:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
            self._read_task = None

        if self._serial_conn is not None:
            try:
                self._serial_conn.close()
            except Exception:
                pass
            self._serial_conn = None

    async def send_led_state(self, eye_expression: str, mouth_amplitude: float = 0.0) -> None:
        """Send an immediate eye expression and mouth amplitude to the Arduino."""
        cmd = format_led_command(eye_expression, mouth_amplitude)
        self._sent_commands.append(cmd.strip())
        if len(self._sent_commands) > 200:
            self._sent_commands.pop(0)

        if self._mock or self._serial_conn is None:
            return

        await asyncio.to_thread(self._serial_conn.write, cmd.encode("utf-8"))

    async def stream_lipsync(
        self,
        eye_expression: str,
        frames: list[LipSyncFrame],
        *,
        fps: int = 30,
    ) -> None:
        """Stream mouth-open frames in real time while Baymax speaks."""
        if not frames:
            await self.send_led_state(eye_expression, 0.0)
            return

        interval = 1.0 / max(1, fps)
        for frame in frames:
            if not self._running:
                break
            await self.send_led_state(eye_expression, frame.amplitude)
            await asyncio.sleep(interval)

        await self.send_led_state(eye_expression, 0.0)

    async def handle_incoming_line(self, line: str) -> None:
        """Process one JSON line from the Arduino and emit bus events."""
        data = parse_arduino_line(line)
        if not data:
            return

        event_name = str(data.get("event", "")).upper()
        if event_name == "PROXIMITY_DETECTED":
            dist = float(data.get("distance_cm", 0.0))
            if dist <= self._proximity_threshold_cm:
                ev = normalize_event(
                    EventType.PROXIMITY_DETECTED,
                    source="arduino_ultrasonic",
                    payload={"distance_cm": dist},
                )
                await self._bus.publish(ev)
        elif event_name == "SENSOR_TELEMETRY" and self._sensor_loop is not None:
            reading = SensorReading(
                distance_cm=data.get("distance_cm"),
                temp_c=data.get("temp_c"),
                humidity_pct=data.get("humidity_pct"),
                heart_rate_bpm=data.get("heart_rate_bpm"),
            )
            self._sensor_loop.update_reading(reading)

    async def _read_loop(self) -> None:
        while self._running and self._serial_conn is not None:
            try:
                raw: bytes = await asyncio.to_thread(self._serial_conn.readline)
                if raw:
                    line = raw.decode("utf-8", errors="ignore").strip()
                    if line:
                        await self.handle_incoming_line(line)
                else:
                    await asyncio.sleep(0.02)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Error reading from Arduino serial port")
                await asyncio.sleep(0.2)
