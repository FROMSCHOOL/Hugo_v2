"""FastAPI apps for the Stomach Tablet (port 8000) and Laptop Admin Panel (port 8001)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from hugo.config import HugoSettings
from hugo.events.models import EventType, normalize_event
from hugo.identity.voice import extract_voice_signature_from_wav
from hugo.sensors.biomarkers import detect_cough_from_wav
from hugo.server.orchestrator import HugoOrchestrator
from hugo.stt import OfflineSTTEngine

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parents[2]
TABLET_DIR = ROOT_DIR / "tablet"
TABLET_BLANK_DIR = ROOT_DIR / "tablet_blank"
ADMIN_DIR = ROOT_DIR / "admin"


class ConnectionManager:
    """Tracks active WebSocket connections."""

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.append(ws)

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self._connections:
            self._connections.remove(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        raw = json.dumps(message)
        for ws in list(self._connections):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    @property
    def count(self) -> int:
        return len(self._connections)


class EventIn(BaseModel):
    """HTTP payload for injecting or testing a Hugo event."""

    event_type: str
    source: str = "http_api"
    payload: dict[str, Any] = {}


class SimulateIn(BaseModel):
    """Admin simulator command payload."""

    action: str
    value: Any = None


def _parse_ws_json(raw_msg: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw_msg)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _safe_b64decode(val: Any) -> bytes:
    if not isinstance(val, str) or not val:
        return b""
    try:
        return base64.b64decode(val, validate=True)
    except Exception:
        return b""


def _validated_location(value: Any) -> dict[str, float] | None:
    if not isinstance(value, dict):
        return None
    try:
        latitude = float(value.get("latitude"))
        longitude = float(value.get("longitude"))
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(latitude) and math.isfinite(longitude)):
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return {"latitude": latitude, "longitude": longitude}


def _register_tablet_ws(
    application: FastAPI,
    orchestrator: HugoOrchestrator,
    manager: ConnectionManager,
    cfg: HugoSettings,
) -> None:
    @application.websocket("/ws/tablet")
    async def tablet_websocket(ws: WebSocket):
        stt_engine: OfflineSTTEngine = orchestrator.stt
        await manager.connect(ws)
        ctx = orchestrator.state_machine.context
        users = orchestrator.store.list_users()
        await ws.send_text(
            json.dumps(
                {
                    "type": "ui_state",
                    "ui_status": ctx.ui_state.value,
                    "eye_expression": ctx.eye_expression.value,
                    "active_user": ctx.active_user.name if ctx.active_user else None,
                    "session_active": ctx.is_active,
                    "offer_lollipop": ctx.offer_lollipop,
                    "show_rating": ctx.show_rating,
                    "telemetry": orchestrator.get_telemetry_snapshot(),
                    "users": [{"person_id": u.person_id, "name": u.name} for u in users],
                }
            )
        )
        try:
            while True:
                raw_msg = await ws.receive_text()
                data = _parse_ws_json(raw_msg)
                if data is None:
                    continue
                msg_type = str(data.get("type", "")).lower()

                if msg_type in ("interrupt", "barge_in"):
                    await orchestrator.interrupt_speech()

                elif msg_type == "camera_frame":
                    if orchestrator.bus.pending_count > 3:
                        continue
                    ev = normalize_event(
                        EventType.CAMERA_FRAME,
                        source="tablet_camera",
                        payload={"frame_b64": data.get("frame_b64", "")},
                    )
                    await orchestrator.bus.publish(ev)

                elif msg_type == "audio_chunk":
                    pcm_bytes = _safe_b64decode(data.get("pcm16_b64", ""))
                    if not pcm_bytes and not data.get("transcript"):
                        continue
                    ev = normalize_event(
                        EventType.AUDIO_DISTRESS if data.get("distress_hint") else EventType.USER_SPEECH,
                        source="tablet_mic",
                        payload={
                            "pcm16_bytes": pcm_bytes,
                            "transcript": data.get("transcript", ""),
                            "person_id": data.get("person_id"),
                        },
                    )
                    await orchestrator.bus.publish(ev)

                elif msg_type == "user_audio":
                    wav_bytes = _safe_b64decode(data.get("audio_wav_b64", ""))
                    if not wav_bytes:
                        continue
                    voice_sig = await asyncio.to_thread(extract_voice_signature_from_wav, wav_bytes)
                    cough_hit = await asyncio.to_thread(detect_cough_from_wav, wav_bytes)
                    transcript = await asyncio.to_thread(stt_engine.transcribe_wav, wav_bytes)
                    await ws.send_text(json.dumps({"type": "stt_transcript", "text": transcript, "cough_detected": cough_hit}))
                    if transcript:
                        ev = normalize_event(
                            EventType.USER_SPEECH,
                            source="tablet_mic_offline",
                            payload={
                                "text": transcript,
                                "person_id": data.get("person_id"),
                                "name": data.get("name"),
                                "voice_signature": voice_sig,
                                "cough_detected": cough_hit,
                            },
                        )
                        await orchestrator.bus.publish(ev)

                elif msg_type == "user_speech":
                    ev = normalize_event(
                        EventType.USER_SPEECH,
                        source="tablet_mic",
                        payload={
                            "text": data.get("text", ""),
                            "person_id": data.get("person_id"),
                            "name": data.get("name"),
                            "location": _validated_location(data.get("location")),
                        },
                    )
                    await orchestrator.bus.publish(ev)

                elif msg_type == "tablet_input":
                    ev = normalize_event(
                        EventType.TABLET_INPUT,
                        source="tablet_ui",
                        payload=data.get("payload", {}),
                        high_pain_threshold=cfg.high_pain_threshold,
                    )
                    await orchestrator.bus.publish(ev)

        except WebSocketDisconnect:
            manager.disconnect(ws)
        except Exception:
            logger.exception("Tablet WebSocket error")
            manager.disconnect(ws)


def _register_core_apis(
    application: FastAPI,
    orchestrator: HugoOrchestrator,
    tablet_manager: ConnectionManager,
    cfg: HugoSettings,
) -> None:
    @application.get("/health")
    async def health():
        ctx = orchestrator.state_machine.context
        return {
            "status": "ok",
            "ui_state": ctx.ui_state.value,
            "care_mode": ctx.care_mode.value,
            "active_user": ctx.active_user.name if ctx.active_user else None,
            "tablet_clients": tablet_manager.count,
        }

    @application.get("/favicon.ico", include_in_schema=False)
    async def core_favicon():
        return Response(status_code=204)

    @application.get("/api/users")
    async def list_users():
        users = orchestrator.store.list_users()
        return {
            "users": [
                {
                    "person_id": u.person_id,
                    "name": u.name,
                    "preferences": u.preferences,
                    "baseline": u.baseline,
                }
                for u in users
            ]
        }

    @application.get("/api/status")
    async def full_status():
        ctx = orchestrator.state_machine.context
        users = orchestrator.store.list_users()
        return {
            "ui_status": ctx.ui_state.value,
            "care_mode": ctx.care_mode.value,
            "eye_expression": ctx.eye_expression.value,
            "session_active": ctx.is_active,
            "active_user": ctx.active_user.name if ctx.active_user else None,
            "active_person_id": ctx.active_user.person_id if ctx.active_user else None,
            "offer_lollipop": ctx.offer_lollipop,
            "show_rating": ctx.show_rating,
            "telemetry": orchestrator.get_telemetry_snapshot(),
            "users": [{"person_id": u.person_id, "name": u.name} for u in users],
        }

    @application.get("/api/care-dataset")
    async def list_care_dataset(limit: int = 50):
        return {"entries": orchestrator.store.list_care_dataset(limit=max(1, min(200, limit)))}

    @application.post("/api/caregiver/alert")
    async def trigger_caregiver_alert(body: dict[str, Any] | None = None):
        b = body or {}
        ctx = orchestrator.state_machine.context
        alert = await orchestrator.caregiver.trigger(
            user_name=str(b.get("user_name") or (ctx.active_user.name if ctx.active_user else "User")),
            reason=str(b.get("reason") or "Manual caregiver alert"),
            severity=str(b.get("severity") or "high"),
        )
        await orchestrator._push_admin({
            "type": "admin_event",
            "event": "CAREGIVER_ALERT",
            "payload": {"alert_id": alert.alert_id, "user": alert.user_name, "reason": alert.reason, "webhook_sent": alert.webhook_sent},
        })
        return {"ok": True, "alert_id": alert.alert_id, "webhook_sent": alert.webhook_sent}

    @application.get("/api/reminders")
    async def list_reminders():
        return {
            "reminders": [
                {"id": r.reminder_id, "task": r.task, "user": r.user_name, "due_at": r.due_at, "fired": r.fired}
                for r in orchestrator.reminders.items
            ]
        }

    @application.get("/api/monitoring/schedule")
    async def get_monitoring_schedule():
        return {
            "schedule": orchestrator.monitoring_schedule.to_dict(),
            "latest_reading": orchestrator.sensor_loop.latest_reading.to_dict(),
        }

    @application.post("/api/monitoring/schedule")
    async def update_monitoring_schedule(body: dict[str, Any]):
        ms = orchestrator.monitoring_schedule
        try:
            for key in ("ecg_enabled", "emg_enabled", "mq135_enabled"):
                if key in body:
                    setattr(ms, key, bool(body[key]))
            for key in ("ecg_interval_s", "emg_interval_s", "mq135_interval_s"):
                if key in body:
                    val = float(body[key])
                    if not math.isfinite(val):
                        raise ValueError(f"{key} must be a finite number")
                    setattr(ms, key, max(5.0, val))
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True, "schedule": ms.to_dict()}

    @application.get("/api/metrics")
    async def api_metrics():
        ctx = orchestrator.state_machine.context
        return {
            "status": "ok",
            "uptime_seconds": round(time.time() - orchestrator.started_at, 1),
            "ui_state": ctx.ui_state.value,
            "queue_depth": orchestrator.bus.pending_count,
            "tts_ready": orchestrator.tts_ready,
            "stt_ready": orchestrator.stt_ready,
            "serial_status": orchestrator.arduino.serial_status,
            "drive": orchestrator.drive.snapshot(),
            "tablet_clients": tablet_manager.count,
        }

    @application.get("/api/drive/slam")
    async def api_drive_slam():
        return {"slam": orchestrator.drive.slam.snapshot(), "grid": orchestrator.drive.slam.grid}

    @application.get("/api/biomarkers")
    async def api_biomarkers():
        return orchestrator.get_telemetry_snapshot().get("biomarkers", {})

    @application.get("/api/rppg-fer")
    async def api_rppg_fer():
        return orchestrator.rppg_fer.last_snapshot.to_dict()

    @application.post("/api/event")
    async def post_event(body: EventIn):
        try:
            ev = normalize_event(
                body.event_type,
                source=body.source,
                payload=body.payload,
                high_pain_threshold=cfg.high_pain_threshold,
            )
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await orchestrator.bus.publish(ev)
        return {"queued": True, "event_id": ev.event_id, "event_type": ev.event_type.value}


def create_tablet_app(
    orchestrator: HugoOrchestrator,
    tablet_manager: ConnectionManager,
    cfg: HugoSettings,
    *,
    manage_lifecycle: bool = False,
) -> FastAPI:
    """Create the Stomach Tablet FastAPI app (blank display + media/WS node on port 8000)."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if manage_lifecycle:
            await orchestrator.start()
        try:
            yield
        finally:
            if manage_lifecycle:
                await orchestrator.stop()

    app = FastAPI(title="Hugo Stomach Tablet", version="0.2.0", lifespan=lifespan)
    app.state.orchestrator = orchestrator
    app.state.ws_manager = tablet_manager

    if TABLET_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(TABLET_DIR)), name="tablet-static")

    @app.get("/")
    async def serve_blank_tablet():
        blank_file = TABLET_BLANK_DIR / "index.html"
        if blank_file.exists():
            return FileResponse(str(blank_file))
        return JSONResponse({"status": "Hugo tablet blank node"})

    @app.get("/tablet")
    async def serve_tablet_display():
        index_file = TABLET_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"status": "Hugo tablet UI not found"}, status_code=404)

    _register_core_apis(app, orchestrator, tablet_manager, cfg)
    _register_tablet_ws(app, orchestrator, tablet_manager, cfg)
    return app


def _register_admin_routes(
    app: FastAPI,
    orchestrator: HugoOrchestrator,
    admin_manager: ConnectionManager,
    tablet_manager: ConnectionManager,
    cfg: HugoSettings,
) -> None:
    """Register Admin Dashboard, simulation APIs, and /ws/admin WebSocket."""

    def _require_admin_auth(request: Request) -> None:
        if not cfg.admin_token:
            return
        tok = request.headers.get("X-Admin-Token") or request.query_params.get("token") or ""
        if not secrets.compare_digest(tok, cfg.admin_token):
            raise HTTPException(status_code=401, detail="Invalid or missing admin token")

    @app.get("/favicon.ico", include_in_schema=False)
    async def admin_favicon():
        return Response(status_code=204)

    @app.get("/api/admin/overview", dependencies=[Depends(_require_admin_auth)])
    async def admin_overview():
        snap = orchestrator.get_admin_snapshot()
        snap["tablet_clients"] = tablet_manager.count
        snap["admin_clients"] = admin_manager.count
        return snap

    @app.post("/api/admin/interrupt", dependencies=[Depends(_require_admin_auth)])
    async def admin_interrupt():
        interrupted = await orchestrator.interrupt_speech()
        return {"interrupted": interrupted}

    @app.post("/api/admin/reset-session", dependencies=[Depends(_require_admin_auth)])
    async def admin_reset_session():
        await orchestrator.interrupt_speech()
        orchestrator.state_machine.context.reset()
        await orchestrator.arduino.send_led_state("IDLE", 0.0)
        await orchestrator.arduino.send_arm_gesture("REST")
        await orchestrator._push_tablet({"type": "session_closed", "ui_status": "IDLE", "eye_expression": "calm"})
        return {"reset": True}

    @app.post("/api/admin/serial/reconnect", dependencies=[Depends(_require_admin_auth)])
    async def admin_serial_reconnect():
        status = await orchestrator.arduino.reconnect()
        return {"serial_status": status}

    @app.post("/api/admin/drive", dependencies=[Depends(_require_admin_auth)])
    async def admin_drive(body: dict[str, Any]):
        mode = body.get("mode")
        cmd = body.get("cmd")
        try:
            speed = int(body.get("speed", 160))
            if mode:
                orchestrator.drive.set_mode(str(mode))
            if cmd:
                orchestrator.drive.set_manual(str(cmd), speed=speed)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        snap = orchestrator.drive.snapshot()
        await orchestrator._push_admin({"type": "drive_state", "drive": snap})
        return {"ok": True, "drive": snap}

    @app.post("/api/admin/simulate", dependencies=[Depends(_require_admin_auth)])
    async def admin_simulate(body: SimulateIn):
        act = body.action.lower().strip()
        try:
            if act == "proximity":
                dist = float(body.value if body.value is not None else 55.0)
                if not math.isfinite(dist):
                    raise ValueError("distance_cm must be finite")
                ev = normalize_event(EventType.PROXIMITY_DETECTED, source="admin_sim", payload={"distance_cm": dist})
                await orchestrator.bus.publish(ev)
            elif act == "distress":
                ev = normalize_event(EventType.AUDIO_DISTRESS, source="admin_sim", payload={"transcript": str(body.value or "Ow!")})
                await orchestrator.bus.publish(ev)
            elif act == "sensor_tick":
                readings = body.value if isinstance(body.value, dict) else {"temp_c": 24.0, "humidity_pct": 52.0}
                ev = normalize_event(EventType.SCHEDULED_TICK, source="admin_sim", payload={"readings": readings})
                await orchestrator.bus.publish(ev)
            elif act == "arm":
                await orchestrator.arduino.send_arm_gesture(str(body.value or "REST"))
            elif act == "eye":
                await orchestrator.arduino.send_led_state(str(body.value or "IDLE"), 0.0)
            elif act == "user_text":
                ev = normalize_event(EventType.USER_SPEECH, source="admin_console", payload={"text": str(body.value or "")})
                await orchestrator.bus.publish(ev)
            elif act == "exit_confirm":
                ev = normalize_event(EventType.TABLET_INPUT, source="admin_console", payload={"confirm_exit_gate": True, "text": "I am satisfied with my care"})
                await orchestrator.bus.publish(ev)
            else:
                raise ValueError(f"Unknown simulate action: {act}")
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True, "action": act}

    @app.websocket("/ws/admin")
    async def admin_websocket(ws: WebSocket):
        if cfg.admin_token:
            tok = ws.headers.get("x-admin-token") or ws.query_params.get("token") or ""
            if not secrets.compare_digest(tok, cfg.admin_token):
                await ws.close(code=4401)
                return
        await admin_manager.connect(ws)
        snap = orchestrator.get_admin_snapshot()
        snap["tablet_clients"] = tablet_manager.count
        snap["admin_clients"] = admin_manager.count
        await ws.send_text(json.dumps({"type": "admin_snapshot", "data": snap}))
        try:
            while True:
                raw_msg = await ws.receive_text()
                data = _parse_ws_json(raw_msg)
                if data is None:
                    continue
                msg_type = str(data.get("type", "")).lower()
                if msg_type == "user_speech":
                    ev = normalize_event(
                        EventType.USER_SPEECH,
                        source="admin_console",
                        payload={"text": data.get("text", "")},
                    )
                    await orchestrator.bus.publish(ev)
                elif msg_type == "interrupt":
                    await orchestrator.interrupt_speech()
                elif msg_type == "tablet_input":
                    ev = normalize_event(
                        EventType.TABLET_INPUT,
                        source="admin_console",
                        payload=data.get("payload", {}),
                        high_pain_threshold=cfg.high_pain_threshold,
                    )
                    await orchestrator.bus.publish(ev)
        except WebSocketDisconnect:
            admin_manager.disconnect(ws)
        except Exception:
            logger.exception("Admin WebSocket error")
            admin_manager.disconnect(ws)


def create_admin_app(
    orchestrator: HugoOrchestrator,
    admin_manager: ConnectionManager,
    tablet_manager: ConnectionManager,
    cfg: HugoSettings,
    *,
    manage_lifecycle: bool = False,
) -> FastAPI:
    """Create the Laptop Admin & Robot Monitoring FastAPI app (port 8001)."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        orchestrator.log_buffer.add_listener(admin_manager.broadcast)
        if manage_lifecycle:
            await orchestrator.start()
        try:
            yield
        finally:
            orchestrator.log_buffer.remove_listener(admin_manager.broadcast)
            if manage_lifecycle:
                await orchestrator.stop()

    app = FastAPI(title="Hugo Laptop Admin Monitor", version="0.2.0", lifespan=lifespan)
    app.state.orchestrator = orchestrator
    app.state.admin_manager = admin_manager

    if ADMIN_DIR.exists():
        app.mount("/admin-static", StaticFiles(directory=str(ADMIN_DIR)), name="admin-static")
    if TABLET_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(TABLET_DIR)), name="tablet-static")

    @app.get("/")
    async def serve_admin():
        index_file = ADMIN_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"status": "Hugo Admin Panel running"})

    _register_admin_routes(app, orchestrator, admin_manager, tablet_manager, cfg)
    _register_core_apis(app, orchestrator, tablet_manager, cfg)
    return app


def create_app(settings: HugoSettings | None = None) -> FastAPI:
    """Main Laptop Central Brain FastAPI app: / = Vercel Admin Dashboard, /tablet = Stomach Tablet UI."""
    cfg = settings or HugoSettings.from_env()
    manager = ConnectionManager()
    admin_manager = ConnectionManager()
    orchestrator = HugoOrchestrator(
        cfg,
        broadcaster=manager.broadcast,
        admin_broadcaster=admin_manager.broadcast,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        orchestrator.log_buffer.add_listener(admin_manager.broadcast)
        await orchestrator.start()
        try:
            yield
        finally:
            orchestrator.log_buffer.remove_listener(admin_manager.broadcast)
            await orchestrator.stop()

    application = FastAPI(
        title="Hugo Central Brain & Admin Control Plane",
        version="0.3.0",
        lifespan=lifespan,
    )
    application.state.orchestrator = orchestrator
    application.state.ws_manager = manager
    application.state.admin_manager = admin_manager

    if ADMIN_DIR.exists():
        application.mount("/admin-static", StaticFiles(directory=str(ADMIN_DIR)), name="admin-static")
    if TABLET_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(TABLET_DIR)), name="tablet-static")

    @application.get("/")
    @application.get("/admin")
    async def serve_admin_root():
        index_file = ADMIN_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"status": "Hugo Admin Panel running"})

    @application.get("/tablet")
    async def serve_tablet_ui():
        index_file = TABLET_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"status": "Hugo tablet UI not found"})

    _register_admin_routes(application, orchestrator, admin_manager, manager, cfg)
    _register_core_apis(application, orchestrator, manager, cfg)
    _register_tablet_ws(application, orchestrator, manager, cfg)
    return application
