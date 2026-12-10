"""Central orchestrator wiring event bus, state machine, AI, TTS, Arduino, and tablet."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from typing import Any, Awaitable, Callable

from baymax.ai.client import AIResponse, HackClubAIClient, build_context_messages
from baymax.ai.surfing import WebSurfer
from baymax.config import BaymaxSettings
from baymax.db.store import ProfileStore, SessionRecord
from baymax.events.bus import AsyncEventBus
from baymax.events.models import BaymaxEvent
from baymax.identity.recognizer import IdentityService
from baymax.sensors.scheduler import ScheduledSensorLoop, SensorReading
from baymax.serial_bridge.bridge import ArduinoSerialBridge
from baymax.state.machine import CareStateMachine, RoutingDecision, UIState
from baymax.tts.engine import ChatterboxTurboEngine
from baymax.tts.lipsync import extract_lipsync_frames

logger = logging.getLogger(__name__)

TabletBroadcaster = Callable[[dict[str, Any]], Awaitable[None]]


class BaymaxOrchestrator:
    """Coordinates all Baymax subsystems on the laptop server."""

    def __init__(
        self,
        settings: BaymaxSettings | None = None,
        *,
        broadcaster: TabletBroadcaster | None = None,
        ai_client: HackClubAIClient | None = None,
        web_surfer: WebSurfer | None = None,
        tts_engine: ChatterboxTurboEngine | None = None,
        store: ProfileStore | None = None,
    ) -> None:
        self.settings = settings or BaymaxSettings.from_env()
        self.broadcaster = broadcaster

        self.store = store or ProfileStore(self.settings.db_path)
        self.bus = AsyncEventBus()
        self.identity = IdentityService(self.store)
        self.state_machine = CareStateMachine(
            self.identity,
            high_pain_threshold=self.settings.high_pain_threshold,
        )
        self.sensor_loop = ScheduledSensorLoop(
            self.bus,
            self.store,
            interval_seconds=self.settings.sensor_tick_seconds,
        )
        self.arduino = ArduinoSerialBridge(
            self.bus,
            self.sensor_loop,
            port=self.settings.serial_port,
            baud=self.settings.serial_baud,
            mock=self.settings.mock_serial,
            proximity_threshold_cm=self.settings.proximity_threshold_cm,
        )
        self.ai_client = ai_client or HackClubAIClient(
            base_url=self.settings.ai_base_url,
            api_key=self.settings.ai_api_key,
            model=self.settings.ai_model,
            timeout_seconds=self.settings.ai_timeout_seconds,
        )
        self.web_surfer = web_surfer or WebSurfer(
            base_url=self.settings.ai_base_url,
            api_key=self.settings.ai_api_key,
        )
        self.tts = tts_engine or ChatterboxTurboEngine(
            backend=self.settings.tts_backend,
            device=self.settings.tts_device,
            model_id=self.settings.tts_model_id,
        )

        self.bus.subscribe(self.process_event)

    async def start(self) -> None:
        """Start event bus, sensor scheduler, and Arduino serial bridge."""
        self.bus.start()
        self.sensor_loop.start()
        await self.arduino.start()
        await self.arduino.send_led_state(UIState.IDLE.value, 0.0)
        await self.arduino.send_arm_gesture("REST")

    async def stop(self) -> None:
        """Stop all background loops and close SQLite store."""
        await self.sensor_loop.stop()
        await self.arduino.stop()
        await self.bus.stop()
        self.store.close()

    async def _push_tablet(self, payload: dict[str, Any]) -> None:
        if self.broadcaster is not None:
            await self.broadcaster(payload)

    async def process_event(self, event: BaymaxEvent) -> None:
        """Handle a single normalized event from the AsyncEventBus."""
        decision = self.state_machine.handle_event(event)
        ctx = self.state_machine.context

        if decision.action == "none":
            return

        if decision.action == "silent_log":
            readings = event.payload.get("readings", {})
            self.store.log_sensor_reading(
                readings,
                person_id=ctx.active_user.person_id if ctx.active_user else None,
                anomaly=False,
            )
            return

        if decision.action == "onboard_prompt":
            await self.arduino.send_arm_gesture("WAVE")
            await self._push_tablet(
                {
                    "type": "ui_state",
                    "ui_status": UIState.ONBOARDING.value,
                    "eye_expression": decision.eye_expression.value,
                    "active_user": None,
                    "prompt": decision.spoken_override,
                }
            )
            await self._speak_and_sync(
                spoken_text=decision.spoken_override,
                eye_expression=decision.eye_expression.value,
                ui_status=UIState.SPEAKING.value,
                post_ui_status=UIState.ONBOARDING.value,
            )
            return

        if decision.action == "close_session":
            await self._speak_and_sync(
                spoken_text=decision.spoken_override,
                eye_expression=decision.eye_expression.value,
                ui_status=UIState.SPEAKING.value,
                post_ui_status=UIState.IDLE.value,
            )
            if ctx.active_user is not None and ctx.session_id is not None:
                record = SessionRecord(
                    session_id=ctx.session_id,
                    person_id=ctx.active_user.person_id,
                    started_at=ctx.started_at or time.time(),
                    ended_at=time.time(),
                    pain_rating=ctx.pain_rating,
                    satisfaction_rating=ctx.satisfaction_rating,
                    offered_lollipop=ctx.offer_lollipop,
                    satisfaction_confirmed=True,
                    summary="Session completed with user confirmation.",
                    sensor_snapshot=ctx.last_sensor_snapshot,
                )
                self.store.save_session(record)
            ctx.reset()
            await self.arduino.send_led_state(UIState.IDLE.value, 0.0)
            await self.arduino.send_arm_gesture("REST")
            await self._push_tablet(
                {
                    "type": "session_closed",
                    "ui_status": UIState.IDLE.value,
                    "eye_expression": "calm",
                }
            )
            return

        if decision.action == "ai_reason":
            await self._run_ai_pipeline(decision)

    async def _run_ai_pipeline(self, decision: RoutingDecision) -> None:
        ctx = self.state_machine.context
        user = ctx.active_user

        # Update UI to THINKING or SURFING while fetching
        await self.arduino.send_led_state(decision.ui_state.value, 0.0)
        await self._push_tablet(
            {
                "type": "ui_state",
                "ui_status": decision.ui_state.value,
                "eye_expression": decision.eye_expression.value,
                "active_user": user.name if user else None,
            }
        )

        search_context = ""
        if decision.needs_surfing:
            search_context = await self.web_surfer.surf(decision.prompt_text)

        recent_sessions = (
            self.store.get_user_sessions(user.person_id, limit=3)
            if user is not None
            else []
        )
        messages = build_context_messages(
            user_prompt=decision.prompt_text,
            profile=user,
            sensor_readings=ctx.last_sensor_snapshot or self.sensor_loop.latest_reading.to_dict(),
            recent_sessions=recent_sessions,
            history_turns=ctx.history_turns,
            search_context=search_context,
            care_mode=ctx.care_mode.value,
        )

        try:
            ai_resp = await self.ai_client.complete(
                messages,
                default_offer_lollipop=decision.offer_lollipop,
                default_show_rating=decision.show_rating,
            )
        except Exception as exc:
            logger.warning("Hack Club AI call failed (%s); using supportive fallback.", exc)
            ai_resp = AIResponse(
                spoken_text=(
                    f"I am right here with you{', ' + user.name if user else ''}. "
                    "[sigh] Let us take a slow breath together."
                ),
                ui_status=UIState.LOLLIPOP_MODE.value if decision.offer_lollipop else UIState.SPEAKING.value,
                eye_expression="caring",
                offer_lollipop=decision.offer_lollipop,
                show_rating=True,
                results_summary=search_context or decision.anomaly_summary or "Care check-in active.",
                training_or_care_steps=[
                    "Inhale slowly for 4 seconds.",
                    "Exhale gently for 6 seconds.",
                    "Rate your comfort below when ready.",
                ],
            )

        ctx.offer_lollipop = ctx.offer_lollipop or ai_resp.offer_lollipop
        ctx.show_rating = ctx.show_rating or ai_resp.show_rating
        ctx.history_turns.append({"role": "user", "content": decision.prompt_text})
        ctx.history_turns.append({"role": "assistant", "content": ai_resp.spoken_text})

        if ai_resp.offer_lollipop:
            await self.arduino.send_arm_gesture("OFFER_LOLLIPOP")
        elif decision.needs_surfing:
            await self.arduino.send_arm_gesture("POINT_UI")
        elif ctx.care_mode.value in ("TRIAGE_AND_COMFORT", "ALERT_CHECK"):
            await self.arduino.send_arm_gesture("COMFORT_REACH")

        await self._speak_and_sync(
            spoken_text=ai_resp.spoken_text,
            eye_expression=ai_resp.eye_expression,
            ui_status=UIState.SPEAKING.value,
            post_ui_status=(
                UIState.LOLLIPOP_MODE.value if ai_resp.offer_lollipop else UIState.LISTENING.value
            ),
            ai_response=ai_resp,
        )

    async def _speak_and_sync(
        self,
        *,
        spoken_text: str,
        eye_expression: str,
        ui_status: str,
        post_ui_status: str,
        ai_response: AIResponse | None = None,
    ) -> None:
        speech = await asyncio.to_thread(self.tts.synthesize, spoken_text)
        frames = extract_lipsync_frames(
            speech.wav_bytes,
            fps=self.settings.lipsync_fps,
        )
        audio_b64 = base64.b64encode(speech.wav_bytes).decode("ascii")

        payload: dict[str, Any] = {
            "type": "speak",
            "ui_status": ui_status,
            "post_ui_status": post_ui_status,
            "eye_expression": eye_expression,
            "spoken_text": speech.tagged_text,
            "audio_wav_b64": audio_b64,
            "duration_seconds": speech.duration_seconds,
            "lipsync_frames": [
                {"t": f.timestamp_ms, "amp": f.amplitude, "viseme": f.viseme}
                for f in frames
            ],
            "active_user": (
                self.state_machine.context.active_user.name
                if self.state_machine.context.active_user
                else None
            ),
        }
        if ai_response is not None:
            payload.update(
                {
                    "offer_lollipop": ai_response.offer_lollipop,
                    "show_rating": ai_response.show_rating,
                    "results_summary": ai_response.results_summary,
                    "training_or_care_steps": ai_response.training_or_care_steps,
                }
            )

        await self._push_tablet(payload)
        await self.arduino.stream_lipsync(
            ui_status, frames, fps=self.settings.lipsync_fps
        )
        await self.arduino.send_led_state(post_ui_status, 0.0)
        self.state_machine.context.ui_state = UIState(post_ui_status)
