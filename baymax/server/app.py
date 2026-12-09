"""FastAPI and WebSocket server connecting the stomach tablet to the Baymax orchestrator."""

from __future__ import annotations

import base64
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from baymax.config import BaymaxSettings
from baymax.events.models import EventType, normalize_event
from baymax.server.orchestrator import BaymaxOrchestrator

logger = logging.getLogger(__name__)

TABLET_DIR = Path(__file__).resolve().parents[2] / "tablet"


class ConnectionManager:
    """Tracks active WebSocket connections from stomach tablet clients."""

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
    """HTTP payload for injecting or testing a Baymax event."""

    event_type: str
    source: str = "http_api"
    payload: dict[str, Any] = {}


def create_app(settings: BaymaxSettings | None = None) -> FastAPI:
    """Create and configure the Baymax FastAPI application."""
    cfg = settings or BaymaxSettings.from_env()
    manager = ConnectionManager()
    orchestrator = BaymaxOrchestrator(cfg, broadcaster=manager.broadcast)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await orchestrator.start()
        try:
            yield
        finally:
            await orchestrator.stop()

    application = FastAPI(
        title="Baymax Companion Server",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.orchestrator = orchestrator
    application.state.ws_manager = manager

    if TABLET_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(TABLET_DIR)), name="tablet-static")

    @application.get("/")
    async def serve_tablet():
        index_file = TABLET_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return JSONResponse({"status": "Baymax server running", "tablet_ui": "not found"})

    @application.get("/health")
    async def health():
        ctx = orchestrator.state_machine.context
        return {
            "status": "ok",
            "ui_state": ctx.ui_state.value,
            "care_mode": ctx.care_mode.value,
            "active_user": ctx.active_user.name if ctx.active_user else None,
            "tablet_clients": manager.count,
        }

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

    @application.post("/api/event")
    async def post_event(body: EventIn):
        ev = normalize_event(
            body.event_type,
            source=body.source,
            payload=body.payload,
            high_pain_threshold=cfg.high_pain_threshold,
        )
        await orchestrator.bus.publish(ev)
        return {"queued": True, "event_id": ev.event_id, "event_type": ev.event_type.value}

    @application.websocket("/ws/tablet")
    async def tablet_websocket(ws: WebSocket):
        await manager.connect(ws)
        ctx = orchestrator.state_machine.context
        await ws.send_text(
            json.dumps(
                {
                    "type": "ui_state",
                    "ui_status": ctx.ui_state.value,
                    "eye_expression": ctx.eye_expression.value,
                    "active_user": ctx.active_user.name if ctx.active_user else None,
                }
            )
        )
        try:
            while True:
                raw_msg = await ws.receive_text()
                data = json.loads(raw_msg)
                msg_type = str(data.get("type", "")).lower()

                if msg_type == "camera_frame":
                    ev = normalize_event(
                        EventType.CAMERA_FRAME,
                        source="tablet_camera",
                        payload={"frame_b64": data.get("frame_b64", "")},
                    )
                    await orchestrator.bus.publish(ev)

                elif msg_type == "audio_chunk":
                    pcm_b64 = data.get("pcm16_b64", "")
                    pcm_bytes = base64.b64decode(pcm_b64) if pcm_b64 else b""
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

                elif msg_type == "user_speech":
                    ev = normalize_event(
                        EventType.USER_SPEECH,
                        source="tablet_mic",
                        payload={
                            "text": data.get("text", ""),
                            "person_id": data.get("person_id"),
                            "name": data.get("name"),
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

    return application


app = create_app()
