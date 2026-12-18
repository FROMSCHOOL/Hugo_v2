"""Async USB serial bridge for Arduino Mega 2560 (LEDs, arm/hand servos, and sensors)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Callable

from hugo.events.bus import AsyncEventBus
from hugo.events.models import EventType, normalize_event
from hugo.sensors.scheduler import ScheduledSensorLoop, SensorReading
from hugo.tts.lipsync import LipSyncFrame

logger = logging.getLogger(__name__)

_EYE_TO_STATE = {
    "calm": "IDLE",
    "attentive": "LISTENING",
    "caring": "LOLLIPOP_MODE",
    "happy": "SPEAKING",
    "alert": "ALERT_CHECK",
}

_ARM_GESTURE_ALIASES = {
    "GREET_WAVE": "WAVE",
    "HOME_IDLE": "REST",
}

_PROXIMITY_RE = re.compile(r"^EVT:PROXIMITY:(\d+(?:\.\d+)?)$", re.I)
_SENS_RE = re.compile(
    r"^SENS:(?:DIST:(\d+(?:\.\d+)?),)?TEMP:(-?\d+(?:\.\d+)?),HUM:(\d+(?:\.\d+)?)$", re.I
)
_POSE_RE = re.compile(r"^POSE:([A-Za-z0-9_]+)$", re.I)
_CSV_ECG_RE = re.compile(r"^(\d+),([01]),(-?\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+)$")
_CSV_3_RE = re.compile(r"^(\d+),(-?\d+(?:\.\d+)?),(\d+)$")


def format_state_command(state_or_eye: str) -> str:
    """Format a STATE:<UI_STATE> command for the Arduino Mega."""
    cleaned = state_or_eye.strip()
    mapped = _EYE_TO_STATE.get(cleaned.lower(), cleaned.upper())
    return f"STATE:{mapped}\n"


def format_mouth_command(mouth_amplitude: float) -> str:
    """Format a MOUTH:<0.00-1.00> lip-sync command for the Arduino Mega."""
    clamped = max(0.0, min(1.0, float(mouth_amplitude)))
    return f"MOUTH:{clamped:.2f}\n"


def format_arm_command(gesture: str) -> str:
    """Format an ARM:<GESTURE> pose command (WAVE, OFFER_LOLLIPOP, COMFORT_REACH, POINT_UI, REST)."""
    cleaned = gesture.strip().upper()
    canonical = _ARM_GESTURE_ALIASES.get(cleaned, cleaned)
    return f"ARM:{canonical}\n"


def parse_arduino_line(raw_line: str) -> dict[str, Any] | None:
    """Parse line-based Mega telemetry (EVT:PROXIMITY, SENS:TEMP/HUM, POSE:) or JSON."""
    cleaned = raw_line.strip()
    if not cleaned:
        return None

    if m := _PROXIMITY_RE.match(cleaned):
        return {"event": "PROXIMITY_DETECTED", "distance_cm": float(m.group(1))}

    if m := _SENS_RE.match(cleaned):
        res: dict[str, Any] = {
            "event": "SENSOR_TELEMETRY",
            "temp_c": float(m.group(2)),
            "humidity_pct": float(m.group(3)),
        }
        if m.group(1) is not None:
            res["distance_cm"] = float(m.group(1))
        return res

    if m := _POSE_RE.match(cleaned):
        return {"event": "POSE_STATUS", "pose": m.group(1).upper()}

    if m := _CSV_ECG_RE.match(cleaned):
        return {
            "event": "SENSOR_TELEMETRY",
            "ecg_raw": float(m.group(1)),
            "ecg_leads_off": m.group(2) == "1",
            "temp_c": float(m.group(3)),
            "humidity_pct": float(m.group(4)),
            "mq135_raw": float(m.group(5)),
        }

    if m := _CSV_3_RE.match(cleaned):
        return {
            "event": "SENSOR_TELEMETRY",
            "ecg_raw": float(m.group(1)),
            "temp_c": float(m.group(2)),
            "mq135_raw": float(m.group(3)),
        }

    if cleaned == "EVT:MEGA_READY":
        return {"event": "MEGA_READY"}

    if cleaned.startswith("{"):
        try:
            data = json.loads(cleaned)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            logger.debug("Ignoring malformed JSON serial line: %r", cleaned)
            return None

    return None


class ArduinoSerialBridge:
    """Manages bidirectional line-based communication with the Arduino Mega 2560."""

    def __init__(
        self,
        bus: AsyncEventBus,
        sensor_loop: ScheduledSensorLoop | None = None,
        *,
        port: str = "/dev/ttyUSB0",
        baud: int = 115200,
        mock: bool = False,
        proximity_threshold_cm: float = 80.0,
        on_telemetry_sample: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._bus = bus
        self._sensor_loop = sensor_loop
        self._port = port
        self._baud = baud
        self._mock = mock
        self._proximity_threshold_cm = proximity_threshold_cm
        self._on_telemetry_sample = on_telemetry_sample
        self._serial_conn: Any = None
        self._running = False
        self._read_task: asyncio.Task[None] | None = None
        self._sent_commands: list[str] = []
        self._recent_rx: list[str] = []
        self._latest_pose: str = "REST"
        self._last_telemetry_publish: float = 0.0
        self._last_leads_off: bool | None = None

    @property
    def sent_commands(self) -> list[str]:
        """History of sent serial lines (useful for diagnostics and testing)."""
        return list(self._sent_commands)

    @property
    def recent_rx(self) -> list[str]:
        """History of received serial lines from the Mega."""
        return list(self._recent_rx)

    @property
    def serial_status(self) -> str:
        """Current serial link status: 'mock', 'connected', or 'disconnected'."""
        if self._mock:
            return "mock"
        if self._serial_conn is not None and getattr(self._serial_conn, "is_open", False):
            return "connected"
        return "disconnected"

    @property
    def latest_pose(self) -> str:
        """Most recently confirmed arm pose reported by the Mega."""
        return self._latest_pose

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
            from serial.tools import list_ports  # type: ignore

            port_to_open = self._port
            if port_to_open.lower() == "auto":
                for p in list_ports.comports():
                    desc = (p.description or "").lower()
                    if any(k in desc for k in ("arduino", "ch340", "cp210", "usb serial")):
                        port_to_open = p.device
                        break

            try:
                self._serial_conn = serial.Serial(port_to_open, self._baud, timeout=0.05)
            except Exception:
                fallback_port = None
                for p in list_ports.comports():
                    desc = (p.description or "").lower()
                    if any(k in desc for k in ("arduino", "ch340", "cp210", "usb serial")):
                        fallback_port = p.device
                        break
                if fallback_port and fallback_port != port_to_open:
                    self._serial_conn = serial.Serial(fallback_port, self._baud, timeout=0.05)
                    port_to_open = fallback_port
                else:
                    raise

            self._port = port_to_open
            self._read_task = asyncio.create_task(self._read_loop(), name="arduino-serial-read")
            logger.info("Connected to Arduino on %s @ %d baud", self._port, self._baud)
        except Exception as exc:
            logger.warning(
                "Could not open serial port %s (%s); falling back to mock mode.",
                self._port,
                exc,
            )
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

    async def reconnect(self) -> str:
        """Attempt to reopen the configured serial port and return new status."""
        await self.stop()
        self._mock = False
        await self.start()
        return self.serial_status

    async def _recover_serial_connection(self, cause: Exception) -> None:
        """Drop a failed Windows/USB handle and retry without flooding logs."""
        stale_conn = self._serial_conn
        self._serial_conn = None
        if stale_conn is not None:
            try:
                await asyncio.to_thread(stale_conn.close)
            except Exception:
                pass

        delay = 0.5
        while self._running:
            try:
                await asyncio.sleep(delay)
                if not self._running:
                    return

                import serial  # type: ignore

                self._serial_conn = serial.Serial(self._port, self._baud, timeout=0.05)
                logger.info("Reconnected to Arduino on %s @ %d baud", self._port, self._baud)
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._serial_conn = None
                logger.warning(
                    "Arduino serial reconnect failed on %s (%s; original read error: %s); retrying in %.1fs",
                    self._port,
                    exc,
                    cause,
                    delay,
                )
                delay = min(delay * 2, 10.0)

    async def _write_line(self, line: str) -> None:
        self._sent_commands.append(line.strip())
        if len(self._sent_commands) > 300:
            self._sent_commands.pop(0)

        if self._mock or self._serial_conn is None:
            return

        await asyncio.to_thread(self._serial_conn.write, line.encode("utf-8"))

    async def send_led_state(self, state_or_eye: str, mouth_amplitude: float = 0.0) -> None:
        """Send STATE:<UI_STATE> and MOUTH:<amp> to the Arduino Mega."""
        await self._write_line(format_state_command(state_or_eye))
        await self._write_line(format_mouth_command(mouth_amplitude))

    async def send_arm_gesture(self, gesture: str) -> None:
        """Send ARM:<GESTURE> (WAVE, OFFER_LOLLIPOP, COMFORT_REACH, POINT_UI, REST)."""
        await self._write_line(format_arm_command(gesture))

    async def send_poll_all(self) -> None:
        """Request immediate sensor telemetry from the Arduino Mega."""
        await self._write_line("POLL:ALL\n")

    async def stream_lipsync(
        self,
        state_or_eye: str,
        frames: list[LipSyncFrame],
        *,
        fps: int = 30,
    ) -> None:
        """Stream MOUTH:<amp> frames in real time while Hugo speaks."""
        await self._write_line(format_state_command(state_or_eye))
        if not frames:
            await self._write_line(format_mouth_command(0.0))
            return

        if self._mock:
            for frame in frames:
                await self._write_line(format_mouth_command(frame.amplitude))
            await self._write_line(format_mouth_command(0.0))
            return

        interval = 1.0 / max(1, fps)
        for frame in frames:
            if not self._running:
                break
            await self._write_line(format_mouth_command(frame.amplitude))
            await asyncio.sleep(interval)

        await self._write_line(format_mouth_command(0.0))

    async def handle_incoming_line(self, line: str) -> None:
        """Process one line from the Arduino Mega and emit bus events."""
        self._recent_rx.append(line.strip())
        if len(self._recent_rx) > 200:
            self._recent_rx.pop(0)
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
            prev = self._sensor_loop.latest_reading
            reading = SensorReading(
                distance_cm=data.get("distance_cm", prev.distance_cm),
                temp_c=data.get("temp_c", prev.temp_c),
                humidity_pct=data.get("humidity_pct", prev.humidity_pct),
                heart_rate_bpm=data.get("heart_rate_bpm", prev.heart_rate_bpm),
                ecg_raw=data.get("ecg_raw", prev.ecg_raw),
                ecg_leads_off=data.get("ecg_leads_off", prev.ecg_leads_off),
                emg_raw=data.get("emg_raw", prev.emg_raw),
                mq135_raw=data.get("mq135_raw", prev.mq135_raw),
            )
            self._sensor_loop.update_reading(reading)
            if self._on_telemetry_sample is not None:
                try:
                    self._on_telemetry_sample(data)
                except Exception:
                    pass
            now = time.monotonic()
            leads_off_changed = (
                reading.ecg_leads_off is not None
                and reading.ecg_leads_off != self._last_leads_off
            )
            if leads_off_changed or (now - self._last_telemetry_publish >= 2.0):
                self._last_leads_off = reading.ecg_leads_off
                self._last_telemetry_publish = now
                ev = normalize_event(
                    EventType.SCHEDULED_TICK,
                    source="arduino_serial",
                    payload={"reading": reading.to_dict()},
                )
                await self._bus.publish(ev)
        elif event_name == "POSE_STATUS":
            self._latest_pose = str(data.get("pose", "REST"))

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
            except Exception as exc:
                if not self._running:
                    break
                logger.warning(
                    "Arduino serial read failed on %s; reconnecting: %s",
                    self._port,
                    exc,
                )
                await self._recover_serial_connection(exc)
