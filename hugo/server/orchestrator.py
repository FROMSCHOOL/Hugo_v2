"""Central orchestrator wiring event bus, state machine, AI, TTS, Arduino, and tablet."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
import time
import uuid
from collections import deque
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

from hugo.ai.client import AIResponse, HackClubAIClient, build_context_messages
from hugo.ai.doctors import find_nearby_providers
from hugo.ai.surfing import WebSurfer
from hugo.companion import (
    CaregiverNotifier,
    ReminderItem,
    ReminderScheduler,
    detect_caregiver_call,
    parse_reminder_request,
)
from hugo.config import HugoSettings
from hugo.db.store import ProfileStore, SessionRecord
from hugo.drive import DriveController, analyze_frame_for_follow_and_obstacle
from hugo.events.bus import AsyncEventBus
from hugo.events.models import HugoEvent, EventType
from hugo.identity.recognizer import IdentityService
from hugo.identity.vision import extract_face_embedding_from_b64
from hugo.sensors.biomarkers import SensorTimeSeriesML, analyze_facial_fever_flush, estimate_stress_biomarkers
from hugo.sensors.rppg_fer import RppgFerAnalyzer
from hugo.sensors.scheduler import MonitoringSchedule, ScheduledSensorLoop, SensorReading, assess_safety_status
from hugo.serial_bridge.bridge import ArduinoSerialBridge
from hugo.server.log_buffer import get_live_log_buffer
from hugo.state.machine import CareStateMachine, EyeExpression, RoutingDecision, UIState
from hugo.stt import OfflineSTTEngine
from hugo.tts.engine import ChatterboxTurboEngine, split_sentences
from hugo.tts.lipsync import LipSyncFrame, extract_lipsync_frames

logger = logging.getLogger(__name__)

TabletBroadcaster = Callable[[dict[str, Any]], Awaitable[None]]


def _infer_injured_region(text: str) -> str:
    t = (text or "").lower()
    side = "l_" if "left" in t else ("r_" if "right" in t else "r_")
    if any(k in t for k in ("head", "migraine", "headache", "temple", "forehead")):
        return "head"
    if "neck" in t or "throat" in t:
        return "neck"
    if "chest" in t or "heart" in t or "rib" in t:
        return "chest"
    if "stomach" in t or "abdomen" in t or "belly" in t:
        return "abdomen"
    if "back" in t or "spine" in t or "lumbar" in t:
        return "back"
    if "shoulder" in t:
        return f"{side}shoulder"
    if "elbow" in t or "arm" in t:
        return f"{side}elbow"
    if "wrist" in t or "hand" in t or "finger" in t:
        return f"{side}wrist"
    if "knee" in t or "leg" in t:
        return f"{side}knee"
    if "ankle" in t or "foot" in t or "toe" in t:
        return f"{side}ankle"
    return "none"


def _doctor_location_hint(text: str) -> str:
    match = re.search(
        r"\b(?:in|near|around)\s+(?!me\b|here\b)([a-z][a-z0-9 ,.'-]{1,50})",
        text,
        re.I,
    )
    if not match:
        return ""
    value = re.split(r"\b(?:please|for me|right now|today)\b", match.group(1), maxsplit=1, flags=re.I)[0]
    value = value.strip(" .,!?-")
    return "" if value.lower() in {"me", "here", "my area", "near me"} else value


def _requested_provider(text: str) -> str:
    match = re.search(
        r"\b(dentist|pediatrician|dermatologist|cardiologist|urgent care|clinic|gp|physician|doctor|"
        r"optometrist|ophthalmologist|orthopedist|orthopedic|neurologist|psychiatrist|psychologist|"
        r"gynecologist|obgyn|urologist|oncologist|surgeon|ent specialist|physical therapist)\b",
        text,
        re.I,
    )
    term = match.group(1).lower() if match else "doctor"
    return "primary care doctor" if term == "gp" else term


def _search_result_links(search_context: str, maps_url: str) -> list[dict[str, str]]:
    links = []
    seen = set()
    for raw_url in re.findall(r"https://[^\s<>()\[\]{}\"']+", search_context):
        url = raw_url.rstrip(".,;:")
        if url not in seen:
            seen.add(url)
            links.append({"title": url.split("/")[2], "url": url})
    links.append({"title": "See all nearby providers on Google Maps", "url": maps_url})
    return links[:8]


class HugoOrchestrator:
    """Coordinates all Hugo subsystems on the laptop server."""

    def __init__(
        self,
        settings: HugoSettings | None = None,
        *,
        broadcaster: TabletBroadcaster | None = None,
        admin_broadcaster: TabletBroadcaster | None = None,
        ai_client: HackClubAIClient | None = None,
        web_surfer: WebSurfer | None = None,
        tts_engine: ChatterboxTurboEngine | None = None,
        store: ProfileStore | None = None,
    ) -> None:
        self.settings = settings or HugoSettings.from_env()
        self.broadcaster = broadcaster
        self.admin_broadcaster = admin_broadcaster
        self.log_buffer = get_live_log_buffer()
        self.traces: deque[dict[str, Any]] = deque(maxlen=100)
        self.tts_ready: bool = self.settings.tts_backend == "mock"
        self._speak_task: asyncio.Task[None] | None = None
        self._tts_task: asyncio.Task[None] | None = None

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
            on_telemetry_sample=self._on_telemetry_sample,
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
            model_path=self.settings.tts_model_path or None,
            prompt_audio_path=self.settings.tts_prompt_audio or None,
            temperature=self.settings.tts_temperature,
            top_p=self.settings.tts_top_p,
            repetition_penalty=self.settings.tts_repetition_penalty,
        )
        self.stt = OfflineSTTEngine()
        self.stt_ready = False
        self.started_at = time.time()
        self._latest_face_embedding: list[float] | None = None
        self._latest_cough_detected: bool = False
        self._latest_fever_flush: tuple[float, bool] = (0.0, False)
        self.drive = DriveController()
        self.monitoring_schedule = MonitoringSchedule()
        self.rppg_fer = RppgFerAnalyzer()
        self.sensor_ml = SensorTimeSeriesML()
        self._ecg_checkup_active: bool = False
        self._ecg_samples: deque[tuple[float, float, bool]] = deque(maxlen=6000)
        self._ecg_started_at: float = 0.0
        self._ecg_last_analysis: dict[str, Any] | None = None
        self._greeted_this_session: bool = False
        self._speech_seq: int = 0
        self.caregiver = CaregiverNotifier(
            webhook_url=self.settings.caregiver_webhook_url,
            caregiver_name=self.settings.caregiver_name,
        )
        self.reminders = ReminderScheduler(on_due=self._on_reminder_due)

        self.bus.subscribe(self.process_event)

    async def start(self) -> None:
        """Start event bus, sensor scheduler, and Arduino serial bridge."""
        try:
            self.log_buffer.bind_loop(asyncio.get_running_loop())
        except RuntimeError:
            pass
        self.bus.start()
        self.sensor_loop.start()
        await self.arduino.start()
        await self.arduino.send_led_state(UIState.IDLE.value, 0.0)
        await self.arduino.send_arm_gesture("REST")
        if self.settings.tts_backend != "mock":
            asyncio.create_task(self._preload_tts_task(), name="tts-preload")
            asyncio.create_task(self._preload_stt_task(), name="stt-preload")

    async def _preload_tts_task(self) -> None:
        ok = await asyncio.to_thread(self.tts.preload)
        if ok:
            # Warm CUDA kernels during startup so the first user turn is fast
            await asyncio.to_thread(self.tts.synthesize, "Ready.")
        self.tts_ready = ok
        await self._push_admin({"type": "admin_event", "event": "TTS_READY", "tts_ready": ok})

    async def _preload_stt_task(self) -> None:
        try:
            await asyncio.to_thread(self.stt.preload)
            self.stt_ready = True
        except Exception as exc:
            logger.warning("Offline STT preload failed: %s", exc)
            self.stt_ready = False
        await self._push_admin({"type": "admin_event", "event": "STT_READY", "stt_ready": self.stt_ready})

    async def stop(self) -> None:
        """Stop all background loops and close SQLite store."""
        await self.interrupt_speech()
        await self.sensor_loop.stop()
        await self.arduino.stop()
        self.reminders.cancel_all()
        await self.bus.stop()
        await self.ai_client.aclose()
        self.store.close()

    async def _on_reminder_due(self, item: ReminderItem) -> None:
        await self._push_admin({"type": "admin_event", "event": "REMINDER_DUE", "payload": {"task": item.task, "user": item.user_name}})
        await self._speak_and_sync(
            spoken_text=f"[chuckle] Friendly reminder, {item.user_name}: it is time to {item.task}.",
            eye_expression="caring",
            ui_status=UIState.SPEAKING.value,
            post_ui_status=UIState.LISTENING.value,
        )

    async def interrupt_speech(self) -> bool:
        """Cancel any active speech/lip-sync task for immediate barge-in."""
        self._speech_seq += 1
        active_tasks = [
            task for task in (self._tts_task, self._speak_task)
            if task is not None and not task.done()
        ]
        if active_tasks:
            for task in active_tasks:
                task.cancel()
            for task in active_tasks:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            self._tts_task = None
            self._speak_task = None
            await self.arduino.send_led_state(UIState.LISTENING.value, 0.0)
            self.state_machine.context.ui_state = UIState.LISTENING
            await self._push_tablet({"type": "stop_speech"})
            await self._push_admin({"type": "admin_event", "event": "SPEECH_INTERRUPTED"})
            return True
        return False

    async def _push_tablet(self, payload: dict[str, Any]) -> None:
        if self.broadcaster is not None:
            await self.broadcaster(payload)
        if self.admin_broadcaster is not None:
            await self.admin_broadcaster(payload)

    async def _push_admin(self, payload: dict[str, Any]) -> None:
        if self.admin_broadcaster is not None:
            await self.admin_broadcaster(payload)

    async def _emit_trace(self, trace: dict[str, Any]) -> None:
        trace.setdefault("id", f"tr_{uuid.uuid4().hex[:8]}")
        trace.setdefault("ts", time.time())
        self.traces.append(trace)
        await self._push_admin({"type": "admin_trace", "trace": trace})

    def _on_telemetry_sample(self, data: dict[str, Any]) -> None:
        if not self._ecg_checkup_active:
            return
        if "ecg_raw" in data:
            self._ecg_samples.append(
                (time.monotonic(), float(data["ecg_raw"]), bool(data.get("ecg_leads_off", False)))
            )

    def _analyze_ecg_recording(self) -> dict[str, Any]:
        samples = list(self._ecg_samples)
        duration_s = max(0.1, round(time.time() - self._ecg_started_at, 1))
        total = len(samples)
        if total == 0:
            return {
                "sample_count": 0,
                "duration_s": duration_s,
                "leads_off_pct": 100.0,
                "estimated_bpm": None,
                "bpm_text": "No ECG signal received",
                "safety": {"level": "CAUTION", "label": "CAUTION / WATCH", "reason": "No ECG samples were received from COM9 during the checkup."},
                "summary": f"ECG Checkup stopped after {duration_s}s: no samples received. Check USB/electrode connection.",
            }

        leads_off_count = sum(1 for _, _, lo in samples if lo)
        leads_off_pct = round((leads_off_count / total) * 100.0, 1)

        # Count rising edges with a 280ms refractory window for pulse estimation
        valid_vals = [(ts, val) for ts, val, lo in samples if not lo]
        peaks = 0
        estimated_bpm: float | None = None
        if len(valid_vals) >= 10:
            max_v = max(v for _, v in valid_vals)
            threshold = 0.5 if max_v <= 1.5 else (max_v * 0.6)
            above = False
            last_peak_ts = -10.0
            for ts, val in valid_vals:
                if val >= threshold and not above and (ts - last_peak_ts) >= 0.28:
                    peaks += 1
                    last_peak_ts = ts
                    above = True
                elif val < threshold:
                    above = False
            active_span = max(1.0, valid_vals[-1][0] - valid_vals[0][0])
            if active_span >= 3.0 and peaks >= 2:
                bpm = (peaks / active_span) * 60.0
                if 35.0 <= bpm <= 200.0:
                    estimated_bpm = round(bpm, 0)

        reading = self.sensor_loop.latest_reading.to_dict()
        if estimated_bpm is not None:
            reading["heart_rate_bpm"] = estimated_bpm
        safety = assess_safety_status(reading, ecg_active=True)

        if leads_off_pct > 60.0:
            safety = {
                "level": "CAUTION",
                "label": "CAUTION / WATCH",
                "reason": f"ECG chest electrodes were disconnected for {leads_off_pct:.0f}% of the checkup.",
            }
            bpm_text = "Leads Off"
            summary = (
                f"ECG Checkup ({duration_s}s, {total} samples): electrodes were disconnected "
                f"({leads_off_pct:.0f}% leads-off). Status: {safety['label']}."
            )
        elif estimated_bpm is not None:
            bpm_text = f"{int(estimated_bpm)} bpm"
            summary = (
                f"ECG Checkup ({duration_s}s, {total} samples): estimated pulse {int(estimated_bpm)} bpm. "
                f"Status: {safety['label']} — {safety['reason']}"
            )
        else:
            bpm_text = f"{total} samples"
            summary = (
                f"ECG Checkup ({duration_s}s, {total} samples): waveform recorded cleanly. "
                f"Status: {safety['label']} — {safety['reason']}"
            )

        return {
            "sample_count": total,
            "duration_s": duration_s,
            "leads_off_pct": leads_off_pct,
            "estimated_bpm": estimated_bpm,
            "bpm_text": bpm_text,
            "safety": safety,
            "summary": summary,
        }

    def get_telemetry_snapshot(self) -> dict[str, Any]:
        """Return latest sensor telemetry merged with hardware connection state."""
        reading = self.sensor_loop.latest_reading.to_dict()
        if not self._ecg_checkup_active:
            reading["ecg_raw"] = None
            reading["ecg_leads_off"] = None
        reading["arduino_mock"] = self.arduino._mock
        reading["serial_status"] = self.arduino.serial_status
        reading["arm_pose"] = self.arduino.latest_pose
        reading["drive"] = self.drive.snapshot()
        reading["monitoring_schedule"] = self.monitoring_schedule.to_dict()
        reading["safety"] = assess_safety_status(reading, ecg_active=self._ecg_checkup_active)
        reading["ecg_checkup"] = {
            "active": self._ecg_checkup_active,
            "sample_count": len(self._ecg_samples),
            "duration_s": round(time.time() - self._ecg_started_at, 1) if self._ecg_checkup_active else 0.0,
            "last_analysis": self._ecg_last_analysis,
        }
        bio = estimate_stress_biomarkers(reading)
        bio.cough_detected = self._latest_cough_detected
        bio.fever_flush_score = self._latest_fever_flush[0]
        bio.fever_screen_flag = self._latest_fever_flush[1]
        bio_dict = bio.to_dict()
        bio_dict.update(
            self.sensor_ml.push_and_predict(
                float(reading.get("ecg_raw") or 1600.0),
                float(reading.get("emg_raw") or 600.0),
                float(reading.get("mq135_raw") or 450.0),
            )
        )
        reading["biomarkers"] = bio_dict
        reading["rppg_fer"] = self.rppg_fer.last_snapshot.to_dict()
        if reading.get("heart_rate_bpm") is None and self.rppg_fer.last_snapshot.rppg_bpm is not None:
            reading["heart_rate_bpm"] = self.rppg_fer.last_snapshot.rppg_bpm
        return reading

    def get_admin_snapshot(self) -> dict[str, Any]:
        """Return full monitoring snapshot for the laptop Admin Panel."""
        ctx = self.state_machine.context
        users = self.store.list_users()
        sessions = self.store.list_recent_sessions(limit=25)
        sensor_logs = self.store.list_recent_sensor_logs(limit=40)
        return {
            "ui_status": ctx.ui_state.value,
            "care_mode": ctx.care_mode.value,
            "eye_expression": ctx.eye_expression.value,
            "session_active": ctx.is_active,
            "session_id": ctx.session_id,
            "active_user": ctx.active_user.name if ctx.active_user else None,
            "active_person_id": ctx.active_user.person_id if ctx.active_user else None,
            "offer_lollipop": ctx.offer_lollipop,
            "pain_rating": ctx.pain_rating,
            "satisfaction_rating": ctx.satisfaction_rating,
            "queue_depth": self.bus.pending_count,
            "telemetry": self.get_telemetry_snapshot(),
            "serial_tx": self.arduino.sent_commands[-40:],
            "serial_rx": self.arduino.recent_rx[-40:],
            "history_turns": list(ctx.history_turns[-20:]),
            "users": [
                {
                    "person_id": u.person_id,
                    "name": u.name,
                    "preferences": u.preferences,
                    "baseline": u.baseline,
                    "has_face": u.face_embedding is not None,
                    "created_at": u.created_at,
                }
                for u in users
            ],
            "sessions": [
                {
                    "session_id": s.session_id,
                    "person_id": s.person_id,
                    "started_at": s.started_at,
                    "ended_at": s.ended_at,
                    "pain_rating": s.pain_rating,
                    "satisfaction_rating": s.satisfaction_rating,
                    "offered_lollipop": s.offered_lollipop,
                    "satisfaction_confirmed": s.satisfaction_confirmed,
                    "summary": s.summary,
                }
                for s in sessions
            ],
            "sensor_logs": sensor_logs,
            "logs": self.log_buffer.recent(120),
            "traces": list(self.traces),
            "tts_ready": self.tts_ready,
            "tts_backend": self.settings.tts_backend,
        }

    async def process_event(self, event: HugoEvent) -> None:
        """Handle a single normalized event from the AsyncEventBus."""
        if event.event_type == EventType.CAMERA_FRAME:
            if self.bus.pending_count > 3:
                return
            frame_b64 = str(event.payload.get("frame_b64", ""))
            track = await asyncio.to_thread(analyze_frame_for_follow_and_obstacle, frame_b64)
            self.drive.update_vision(track)
            self._latest_fever_flush = await asyncio.to_thread(analyze_facial_fever_flush, frame_b64)
            rppg_snap = await asyncio.to_thread(self.rppg_fer.process_frame_b64, frame_b64)
            if rppg_snap.rppg_bpm is not None:
                self.sensor_loop.latest_reading.heart_rate_bpm = rppg_snap.rppg_bpm
            emb = await asyncio.to_thread(extract_face_embedding_from_b64, frame_b64)
            if emb is not None:
                self._latest_face_embedding = emb
            if emb is not None and self.state_machine.context.active_user is None:
                match = self.identity.identify(face_embedding=emb)
                if match.matched and match.profile is not None:
                    self.state_machine.context.start(match.profile)
                    logger.info("Camera recognized user %s (score=%.2f)", match.profile.name, match.confidence)
                    await self._push_admin({
                        "type": "admin_event",
                        "event": "FACE_RECOGNIZED",
                        "user": match.profile.name,
                        "confidence": round(match.confidence, 3),
                    })
            return

        if event.event_type in (EventType.AUDIO_DISTRESS, EventType.USER_SPEECH):
            await self.interrupt_speech()
            if (
                event.event_type == EventType.USER_SPEECH
                and self._latest_face_embedding is not None
                and "face_embedding" not in event.payload
            ):
                event.payload["face_embedding"] = self._latest_face_embedding
            if event.event_type == EventType.USER_SPEECH and "cough_detected" in event.payload:
                self._latest_cough_detected = bool(event.payload["cough_detected"])
            if event.event_type == EventType.USER_SPEECH:
                spoken_lower = str(event.payload.get("text", "")).lower()
                if any(p in spoken_lower for p in ("follow me", "come with me", "stay with me")):
                    self.drive.set_mode("FOLLOW_ME")
                elif any(p in spoken_lower for p in ("stop following", "stop moving", "stay here", "freeze")):
                    self.drive.set_mode("STOPPED")
                elif any(p in spoken_lower for p in ("avoid obstacle", "roam", "patrol")):
                    self.drive.set_mode("OBSTACLE_AVOID")

                if self._ecg_checkup_active and any(
                    p in spoken_lower
                    for p in ("stop", "end checkup", "finish", "done", "analyze", "cancel ecg")
                ):
                    self._ecg_checkup_active = False
                    analysis = self._analyze_ecg_recording()
                    self._ecg_last_analysis = analysis
                    safety = analysis["safety"]
                    await self._speak_and_sync(
                        spoken_text=f"[sigh] {analysis['summary']}",
                        eye_expression="alert" if safety["level"] == "HARMFUL" else "caring",
                        ui_status=UIState.ALERT_CHECK.value if safety["level"] != "SAFE" else UIState.SPEAKING.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return

                if any(
                    p in spoken_lower
                    for p in (
                        "ecg checkup",
                        "checkup of ecg",
                        "start ecg",
                        "record ecg",
                        "take an ecg",
                        "check my ecg",
                        "heart checkup",
                    )
                ):
                    self._ecg_samples.clear()
                    self._ecg_started_at = time.time()
                    self._ecg_checkup_active = True
                    msg_txt = "[clear throat] Starting your ECG checkup now. Stay relaxed while I record and analyze your signal. Say stop whenever you are ready."
                    await self._speak_and_sync(
                        spoken_text=msg_txt,
                        eye_expression="attentive",
                        ui_status=UIState.ALERT_CHECK.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return

                if detect_caregiver_call(spoken_lower):
                    uname = self.state_machine.context.active_user.name if self.state_machine.context.active_user else "User"
                    alert = await self.caregiver.trigger(user_name=uname, reason=spoken_lower, severity="critical")
                    await self._push_admin({
                        "type": "admin_event",
                        "event": "CAREGIVER_ALERT",
                        "payload": {"alert_id": alert.alert_id, "user": uname, "reason": spoken_lower, "webhook_sent": alert.webhook_sent},
                    })
                    await self._speak_and_sync(
                        spoken_text=f"[gasp] I am alerting {self.settings.caregiver_name} right now, {uname}. Stay calm, I am right here.",
                        eye_expression="alert",
                        ui_status=UIState.ALERT_CHECK.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return

                rem = parse_reminder_request(spoken_lower)
                if rem is not None:
                    task_txt, delay_s = rem
                    uname = self.state_machine.context.active_user.name if self.state_machine.context.active_user else "friend"
                    self.reminders.schedule(task=task_txt, delay_seconds=delay_s, user_name=uname)
                    await self._speak_and_sync(
                        spoken_text=f"[chuckle] Got it, {uname}. I will remind you to {task_txt}.",
                        eye_expression="happy",
                        ui_status=UIState.SPEAKING.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return

                if any(p in spoken_lower for p in ("medication check", "my medications", "my allergies", "medical profile")):
                    u = self.state_machine.context.active_user
                    mp = u.medical_profile if u else {}
                    meds = mp.get("medications") or "none recorded"
                    allergies = mp.get("allergies") or "none recorded"
                    conds = mp.get("conditions") or "none recorded"
                    await self._speak_and_sync(
                        spoken_text=f"[clear throat] Your saved medical summary lists medications: {meds}, allergies: {allergies}, and conditions: {conds}.",
                        eye_expression="attentive",
                        ui_status=UIState.SPEAKING.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return

                if any(p in spoken_lower for p in ("scan me", "body scan", "hyperspectral scan", "check my vitals")):
                    latest = self.sensor_loop.latest_reading
                    await self.arduino.send_arm_gesture("POINT_UI")
                    summary = (
                        f"ECG: {latest.ecg_raw if self._ecg_checkup_active and latest.ecg_raw is not None else 'standby'}, "
                        f"EMG: {latest.emg_raw if latest.emg_raw is not None else 'standby'}, "
                        f"Air(MQ135): {latest.mq135_raw if latest.mq135_raw is not None else 'standby'}, "
                        f"Room Temp: {latest.temp_c if latest.temp_c is not None else '--'}°C"
                    )
                    await self._push_tablet({
                        "type": "ui_state",
                        "ui_status": UIState.ALERT_CHECK.value,
                        "eye_expression": "attentive",
                        "prompt": summary,
                    })
                    await self._speak_and_sync(
                        spoken_text="[clear throat] Running full biometric scan now. On a scale of 1 to 10, how would you rate your comfort?",
                        eye_expression="attentive",
                        ui_status=UIState.ALERT_CHECK.value,
                        post_ui_status=UIState.LISTENING.value,
                    )
                    return
        elif event.event_type == EventType.SCHEDULED_TICK:
            readings = event.payload.get("readings", {})
            if isinstance(readings, dict):
                if "left_cm" in readings or "right_cm" in readings:
                    self.drive.update_ultrasonic(readings.get("left_cm"), readings.get("right_cm"))
                latest = self.sensor_loop.latest_reading
                for field_name in ("ecg_raw", "ecg_leads_off", "emg_raw", "mq135_raw", "temp_c", "humidity_pct", "heart_rate_bpm"):
                    if field_name in readings and readings[field_name] is not None:
                        setattr(latest, field_name, readings[field_name])
                due = self.monitoring_schedule.due_checks()
                if due:
                    await self._push_admin({
                        "type": "admin_event",
                        "event": "MONITORING_TICK",
                        "payload": {"due_sensors": due, "readings": latest.to_dict()},
                    })

        await self._push_admin({
            "type": "admin_event",
            "event": event.event_type.value,
            "priority": int(event.priority),
            "source": event.source,
            "payload": {k: v for k, v in event.payload.items() if k != "pcm16_bytes"},
        })

        decision = self.state_machine.handle_event(event)
        ctx = self.state_machine.context

        if decision.action == "none":
            return

        if decision.action == "silent_log":
            readings = event.payload.get("readings", {})
            self.store.log_sensor_reading(
                readings,
                person_id=ctx.active_user.person_id if ctx.active_user else None,
                anomaly=bool(decision.anomaly_summary),
            )
            await self._push_tablet(
                {
                    "type": "telemetry",
                    "telemetry": self.get_telemetry_snapshot(),
                }
            )
            return

        if decision.action == "onboard_prompt":
            if self._greeted_this_session:
                if event.event_type == EventType.PROXIMITY_DETECTED:
                    return
                guest_text = str(event.payload.get("text") or decision.prompt_text or "").strip()
                if guest_text:
                    await self._run_ai_pipeline(
                        RoutingDecision(
                            action="ai_reason",
                            ui_state=UIState.THINKING,
                            eye_expression=EyeExpression.ATTENTIVE,
                            prompt_text=guest_text,
                            needs_surfing=decision.needs_surfing,
                            doctor_search=decision.doctor_search,
                            user_location=decision.user_location,
                        )
                    )
                return
            self._greeted_this_session = True
            ctx = self.state_machine.context
            if not ctx.history_turns:
                ctx.history_turns.append({"role": "assistant", "content": decision.spoken_override})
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
            self._greeted_this_session = False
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

    async def _run_doctor_search(self, decision: RoutingDecision, user: Any) -> None:
        """Return only named provider listings supplied by OSM, never model-invented doctors."""
        location = decision.user_location or {}
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        location_hint = _doctor_location_hint(decision.prompt_text)
        maps_area = (
            f"{latitude},{longitude}"
            if latitude is not None and longitude is not None
            else location_hint
        )
        maps_query = f"{_requested_provider(decision.prompt_text)} near {maps_area}" if maps_area else _requested_provider(decision.prompt_text)
        maps_url = "https://www.google.com/maps/search/?api=1&query=" + quote_plus(maps_query)

        if latitude is None or longitude is None:
            if location_hint:
                spoken = f"I do not have device location for a verified nearby listing. I opened map results for {location_hint}."
                links = [{"title": f"Search {_requested_provider(decision.prompt_text)} near {location_hint} on Google Maps", "url": maps_url}]
                summary = "No provider names are shown because Hugo does not have location-backed listings for this area. Open the map search to see current results."
            else:
                spoken = "To find nearby doctors, open Hugo over HTTPS and allow location access, or tell me a city or postal code."
                links = []
                summary = "Location access is needed for nearby provider listings."
        else:
            providers = await find_nearby_providers(
                float(latitude), float(longitude), request=decision.prompt_text
            )
            links = []
            lines = []
            for provider in providers:
                distance = f"{provider.distance_km:.1f} km away"
                details = ", ".join(part for part in (provider.category, distance, provider.address) if part)
                lines.append(f"{provider.name} — {details}")
                links.append({"title": f"{provider.name} — {details}", "url": provider.website_url or provider.source_url})
            links.append({"title": "See nearby provider results on Google Maps", "url": maps_url})
            if providers:
                spoken = f"I found {len(providers)} named provider listings in OpenStreetMap. Their source pages are on screen; please confirm current details with each provider."
                summary = "Mapped provider listings (OpenStreetMap):\n" + "\n".join(lines) + "\nListings may be incomplete; confirm details before visiting."
            else:
                spoken = "I did not find any named provider listings in the map data for this area. I opened a broader map search for you."
                summary = "No named providers were returned by OpenStreetMap for this area. Use the map search for broader, current results."

        if user is not None:
            spoken = spoken.replace("for you.", f"for you, {user.name}.")
        await self._push_tablet({
            "type": "ui_state", "ui_status": UIState.SPEAKING.value,
            "eye_expression": EyeExpression.ATTENTIVE.value,
            "active_user": user.name if user else None,
            "prompt": spoken, "results_summary": summary,
        })
        await self._speak_and_sync(
            spoken_text=spoken,
            eye_expression=EyeExpression.ATTENTIVE.value,
            ui_status=UIState.SPEAKING.value,
            post_ui_status=UIState.LISTENING.value,
            ai_response=AIResponse(
                spoken_text=spoken,
                ui_status=UIState.SPEAKING.value,
                eye_expression=EyeExpression.ATTENTIVE.value,
                results_summary=summary,
            ),
            search_links=links,
        )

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

        if decision.doctor_search:
            await self._run_doctor_search(decision, user)
            return

        search_context = ""
        search_links: list[dict[str, str]] = []
        if decision.needs_surfing:
            await self._push_admin({
                "type": "admin_pipeline",
                "stage": "surfing",
                "status": "Surfing...",
                "detail": decision.prompt_text,
            })
            t_surf = time.time()
            search_context = await self.web_surfer.surf(decision.prompt_text)
            await self._push_admin({
                "type": "admin_pipeline",
                "stage": "surfing",
                "status": f"Done ({time.time() - t_surf:.2f}s)" if search_context else "Empty",
                "detail": search_context[:220] if search_context else "No results",
            })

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

        await self._push_admin({
            "type": "admin_pipeline",
            "stage": "ai",
            "status": f"Requesting {self.settings.ai_model}…",
            "request": decision.prompt_text,
            "response": "",
        })
        t_ai = time.time()
        try:
            ai_resp = await self.ai_client.complete(
                messages,
                default_offer_lollipop=decision.offer_lollipop,
                default_show_rating=decision.show_rating,
            )
            await self._push_admin({
                "type": "admin_pipeline",
                "stage": "ai",
                "status": f"200 OK ({time.time() - t_ai:.2f}s)",
                "request": decision.prompt_text,
                "response": ai_resp.raw_response or ai_resp.spoken_text,
            })
        except Exception as exc:
            logger.warning("Hack Club AI call failed (%s); using supportive fallback.", exc)
            await self._push_admin({
                "type": "admin_pipeline",
                "stage": "ai",
                "status": f"Fallback ({type(exc).__name__})",
                "request": decision.prompt_text,
                "response": str(exc),
            })
            if decision.doctor_search:
                fallback_spoken = (
                    "I found doctor search pages for you. Please review the provider details on screen."
                    if search_links else
                    "I could not verify nearby doctors. Please share your city or postal code."
                )
            elif search_context:
                fallback_spoken = f"Here is what I found{', ' + user.name if user else ''}. {search_context[:260]}"
            elif decision.anomaly_summary:
                fallback_spoken = (
                    f"{user.name + ', ' if user else ''}I noticed a sensor change: {decision.anomaly_summary}. "
                    "How are you feeling right now?"
                )
            else:
                fallback_spoken = (
                    f"I am right here with you{', ' + user.name if user else ''}. "
                    "[sigh] Let us take a slow breath together."
                )
            ai_resp = AIResponse(
                spoken_text=fallback_spoken,
                ui_status=UIState.LOLLIPOP_MODE.value if decision.offer_lollipop else UIState.SPEAKING.value,
                eye_expression="caring",
                arm_gesture="OFFER_LOLLIPOP" if decision.offer_lollipop else "REST",
                offer_lollipop=decision.offer_lollipop,
                show_rating=decision.show_rating,
                results_summary=search_context or decision.anomaly_summary or "Care check-in active.",
                training_or_care_steps=[
                    "Inhale slowly for 4 seconds.",
                    "Exhale gently for 6 seconds.",
                    "Rate your comfort below when ready.",
                ] if decision.offer_lollipop else [],
            )

        ctx.offer_lollipop = ctx.offer_lollipop or ai_resp.offer_lollipop
        is_user_triage = ctx.care_mode.value in ("TRIAGE_AND_COMFORT", "ALERT_CHECK")
        ai_resp.show_rating = bool(decision.show_rating or (is_user_triage and ai_resp.show_rating))
        ctx.show_rating = ctx.show_rating or ai_resp.show_rating
        ctx.history_turns.append({"role": "user", "content": decision.prompt_text})
        ctx.history_turns.append({"role": "assistant", "content": ai_resp.spoken_text})

        if user is not None and ai_resp.medical_profile_update:
            user.medical_profile = self.store.update_user_medical_profile(
                user.person_id, ai_resp.medical_profile_update
            )
        if not ai_resp.injured_region or ai_resp.injured_region == "none":
            inferred = _infer_injured_region(decision.prompt_text)
            if inferred != "none":
                ai_resp.injured_region = inferred

        if ctx.pain_rating is not None or ai_resp.training_or_care_steps or ai_resp.results_summary:
            self.store.save_care_dataset_entry(
                person_id=user.person_id if user else None,
                user_name=user.name if user else "Unknown",
                pain_rating=ctx.pain_rating,
                problem_text=decision.prompt_text,
                care_response=ai_resp.results_summary or ai_resp.spoken_text,
                remedies=ai_resp.training_or_care_steps,
            )

        if ai_resp.offer_lollipop:
            arm_cmd = "OFFER_LOLLIPOP"
        elif decision.needs_surfing:
            arm_cmd = "POINT_UI"
        elif ctx.care_mode.value in ("TRIAGE_AND_COMFORT", "ALERT_CHECK"):
            arm_cmd = "COMFORT_REACH"
        else:
            arm_cmd = ai_resp.arm_gesture or "REST"
        await self.arduino.send_arm_gesture(arm_cmd)
        # Immediately display text & cards on /tablet while Chatterbox-Turbo synthesizes audio
        await self._push_tablet(
            {
                "type": "ui_state",
                "ui_status": UIState.SPEAKING.value,
                "eye_expression": ai_resp.eye_expression,
                "active_user": user.name if user else None,
                "prompt": ai_resp.spoken_text,
                "offer_lollipop": ai_resp.offer_lollipop,
            }
        )

        await self._emit_trace({
            "kind": "AI_REASONING",
            "user": user.name if user else "Guest",
            "prompt": decision.prompt_text,
            "ui_state": decision.ui_state.value,
            "care_mode": ctx.care_mode.value,
            "needs_surfing": decision.needs_surfing,
            "search_context": search_context,
            "reasoning_text": ai_resp.reasoning_text,
            "raw_response": ai_resp.raw_response,
            "spoken_text": ai_resp.spoken_text,
            "eye_expression": ai_resp.eye_expression,
            "arm_gesture": arm_cmd,
            "offer_lollipop": ai_resp.offer_lollipop,
            "results_summary": ai_resp.results_summary,
            "training_steps": ai_resp.training_or_care_steps,
        })

        await self._speak_and_sync(
            spoken_text=ai_resp.spoken_text,
            eye_expression=ai_resp.eye_expression,
            ui_status=UIState.SPEAKING.value,
            post_ui_status=(
                UIState.LOLLIPOP_MODE.value if ai_resp.offer_lollipop else UIState.LISTENING.value
            ),
            ai_response=ai_resp,
            search_links=search_links,
        )

    async def _speak_and_sync(
        self,
        *,
        spoken_text: str,
        eye_expression: str,
        ui_status: str,
        post_ui_status: str,
        ai_response: AIResponse | None = None,
        search_links: list[dict[str, str]] | None = None,
    ) -> None:
        if any(task is not None and not task.done() for task in (self._tts_task, self._speak_task)):
            await self.interrupt_speech()

        self._tts_task = asyncio.create_task(
            self._synthesize_and_stream(
                spoken_text=spoken_text,
                eye_expression=eye_expression,
                ui_status=ui_status,
                post_ui_status=post_ui_status,
                ai_response=ai_response,
                search_links=search_links,
            ),
            name="hugo-tts-stream",
        )
        self._tts_task.add_done_callback(self._log_tts_task_failure)

    @staticmethod
    def _log_tts_task_failure(task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "TTS stream task failed",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def _synthesize_and_stream(
        self,
        *,
        spoken_text: str,
        eye_expression: str,
        ui_status: str,
        post_ui_status: str,
        ai_response: AIResponse | None = None,
        search_links: list[dict[str, str]] | None = None,
    ) -> None:
        self._speech_seq += 1
        speech_id = self._speech_seq
        chunks = [spoken_text] if len(spoken_text) <= 220 else (split_sentences(spoken_text) or [spoken_text])
        total_chunks = len(chunks)
        t_start = time.time()

        await self._push_tablet({
            "type": "speak_preview",
            "ui_status": ui_status,
            "eye_expression": eye_expression,
            "spoken_text": spoken_text,
            "results_summary": ai_response.results_summary if ai_response else "",
            "training_or_care_steps": ai_response.training_or_care_steps if ai_response else [],
            "offer_lollipop": ai_response.offer_lollipop if ai_response else False,
            "show_rating": ai_response.show_rating if ai_response else False,
        })

        await self._push_admin({
            "type": "admin_pipeline",
            "stage": "tts",
            "status": f"Synthesizing 1/{total_chunks} ({self.settings.tts_backend})…",
            "detail": spoken_text,
        })

        total_dur = 0.0
        last_voice = self.tts.voice
        last_sr = 24000
        total_frames = 0
        lip_frames = []
        lip_offset_ms = 0

        for idx, chunk_text in enumerate(chunks):
            if speech_id != self._speech_seq:
                return
            speech = await asyncio.to_thread(self.tts.synthesize, chunk_text)
            if speech_id != self._speech_seq:
                return
            total_dur += speech.duration_seconds
            last_voice = speech.voice
            last_sr = speech.sample_rate
            frames = extract_lipsync_frames(speech.wav_bytes, fps=self.settings.lipsync_fps)
            lip_frames.extend(
                LipSyncFrame(f.timestamp_ms + lip_offset_ms, f.amplitude, f.viseme)
                for f in frames
            )
            lip_offset_ms += round(len(frames) * 1000 / max(1, self.settings.lipsync_fps))
            total_frames += len(frames)

            payload: dict[str, Any] = {
                "type": "speak" if idx == 0 else "speak_chunk",
                "speech_id": speech_id,
                "ui_status": ui_status,
                "post_ui_status": post_ui_status,
                "eye_expression": eye_expression,
                "spoken_text": spoken_text if idx == 0 else chunk_text,
                "speech_text": chunk_text,
                "audio_wav_b64": base64.b64encode(speech.wav_bytes).decode("ascii"),
                "tts_voice": speech.voice,
                "duration_seconds": speech.duration_seconds,
                "chunk_index": idx,
                "chunk_count": total_chunks,
                "is_final_chunk": idx == total_chunks - 1,
                "lipsync_frames": [
                    {"t": f.timestamp_ms, "amp": f.amplitude, "viseme": f.viseme}
                    for f in frames
                ],
                "active_user": self.state_machine.context.active_user.name
                if self.state_machine.context.active_user else None,
                "session_active": self.state_machine.context.is_active,
                "telemetry": self.get_telemetry_snapshot(),
            }
            if ai_response is not None and idx == 0:
                payload.update({
                    "offer_lollipop": ai_response.offer_lollipop,
                    "show_rating": ai_response.show_rating,
                    "results_summary": ai_response.results_summary,
                    "training_or_care_steps": ai_response.training_or_care_steps,
                    "injured_region": ai_response.injured_region,
                    "injury_severity": ai_response.injury_severity,
                })
            if search_links and idx == 0:
                payload["search_links"] = search_links
            if speech_id != self._speech_seq:
                return
            await self._push_tablet(payload)

        await self._push_admin({
            "type": "admin_pipeline",
            "stage": "tts",
            "status": f"Done ({time.time() - t_start:.2f}s · {last_voice})",
            "detail": f"{total_dur:.2f}s audio · {total_frames} frames @ {self.settings.lipsync_fps}fps",
        })

        async def finish_lipsync() -> None:
            try:
                await self.arduino.stream_lipsync(ui_status, lip_frames, fps=self.settings.lipsync_fps)
                if speech_id == self._speech_seq:
                    await self.arduino.send_led_state(post_ui_status, 0.0)
                    self.state_machine.context.ui_state = UIState(post_ui_status)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Lip-sync playback failed")

        self._speak_task = asyncio.create_task(finish_lipsync(), name="arduino-lipsync")

        await self._emit_trace({
            "kind": "TTS_AND_LIPSYNC",
            "voice": last_voice,
            "sample_rate": last_sr,
            "duration_seconds": round(total_dur, 2),
            "lipsync_frames_count": total_frames,
            "chunks": total_chunks,
            "eye_expression": eye_expression,
            "post_ui_status": post_ui_status,
            "spoken_text": spoken_text,
        })
        # Audio completion is reported by the tablet. Do not block event processing
        # on the much longer hardware lip-sync animation.
