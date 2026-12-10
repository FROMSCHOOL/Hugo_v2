"""Deterministic Hugo Spine state machine with onboarding, triage, lollipop mode, and exit lock."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from bus.events import SpineEvent, SpineEventType
from config.settings import SpineConfig
from memory.database import CareSessionRow, MemoryStore, UserRow


class SpineState(str, Enum):
    IDLE = "IDLE"
    ONBOARDING = "ONBOARDING"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SURFING = "SURFING"
    SPEAKING = "SPEAKING"
    LOLLIPOP_MODE = "LOLLIPOP_MODE"
    RESULTS_RATING = "RESULTS_RATING"
    EXIT_CONFIRM = "EXIT_CONFIRM"


_NAME_RE = re.compile(
    r"(?:my name is|i am|i'm|it is|it's|its|this is|call me)\s+([A-Za-z][A-Za-z\-']{1,30})",
    re.I,
)
_NON_NAMES = {
    "hi", "hello", "hey", "hugo", "hugo", "help", "ow", "ouch", "yes", "no", "ok", "okay", "bye",
}


def extract_person_name(text: str) -> str | None:
    cleaned = text.strip()
    if not cleaned:
        return None
    if m := _NAME_RE.search(cleaned):
        cand = m.group(1).strip()
        if cand.lower() not in _NON_NAMES:
            return cand.title()
    tokens = re.findall(r"[A-Za-z][A-Za-z\-']+", cleaned)
    if 1 <= len(tokens) <= 2 and all(t.lower() not in _NON_NAMES for t in tokens):
        return " ".join(t.title() for t in tokens)
    return None


@dataclass(slots=True)
class SpineResponse:
    state: SpineState
    spoken_text: str
    active_user: str | None = None
    lollipop_offered: bool = False
    alert_triggered: bool = False
    session_closed: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class HugoSpine:
    """Central brain orchestrating state transitions, SQLite memory, and exit lock."""

    def __init__(self, config: SpineConfig, memory: MemoryStore) -> None:
        self.config = config
        self.memory = memory
        self.state: SpineState = SpineState.IDLE
        self.active_user: UserRow | None = None
        self.active_session: CareSessionRow | None = None
        self.triage_active: bool = False

    def _is_exit_confirmed(self, text: str) -> bool:
        norm = re.sub(r"[^a-z\s]", "", text.lower()).strip()
        norm = re.sub(r"\s+", " ", norm)
        return self.config.exit_phrase in norm or "satisfied with my care" in norm

    def _ensure_session(self, user: UserRow, trigger_type: str) -> None:
        self.active_user = user
        self.memory.touch_last_seen(user.id)
        if self.active_session is None:
            self.active_session = self.memory.start_care_session(user.id, trigger_type)

    def _check_sensor_anomalies(self, metrics: dict[str, float]) -> list[str]:
        anomalies: list[str] = []
        if "temp_c" in metrics:
            t = metrics["temp_c"]
            if t < self.config.temp_min_c or t > self.config.temp_max_c:
                anomalies.append(f"temp_c={t:.1f}C outside {self.config.temp_min_c}-{self.config.temp_max_c}C")
        if "humidity_pct" in metrics:
            h = metrics["humidity_pct"]
            if h < self.config.humidity_min_pct or h > self.config.humidity_max_pct:
                anomalies.append(f"humidity_pct={h:.1f}% outside {self.config.humidity_min_pct}-{self.config.humidity_max_pct}%")
        return anomalies

    def handle_event(self, event: SpineEvent) -> SpineResponse:
        etype = event.event_type
        payload = event.payload

        # 1. Scheduled Sensor Tick: logs quietly, alerts only on limit breach & never interrupts active triage/care
        if etype == SpineEventType.SENSOR_TICK:
            metrics = {k: float(v) for k, v in payload.items() if isinstance(v, (int, float))}
            anomalies = self._check_sensor_anomalies(metrics)
            uid = self.active_user.id if self.active_user else None
            for metric_name, val in metrics.items():
                metric_anom = any(a.startswith(metric_name) for a in anomalies)
                self.memory.log_sensor(
                    user_id=uid,
                    source=event.source,
                    metric_name=metric_name,
                    value=val,
                    is_anomaly=metric_anom,
                )

            if not anomalies:
                return SpineResponse(
                    state=self.state,
                    spoken_text="",
                    active_user=self.active_user.name if self.active_user else None,
                    metadata={"logged_metrics": metrics, "anomaly": False},
                )

            # Only interrupt with alert if in IDLE/LISTENING (do not interrupt active care/triage)
            if self.state in (SpineState.IDLE, SpineState.LISTENING):
                self.state = SpineState.SPEAKING
                return SpineResponse(
                    state=self.state,
                    spoken_text=f"Sensor alert: {', '.join(anomalies)}. Are you feeling comfortable?",
                    active_user=self.active_user.name if self.active_user else None,
                    alert_triggered=True,
                    metadata={"anomalies": anomalies},
                )
            return SpineResponse(
                state=self.state,
                spoken_text="",
                active_user=self.active_user.name if self.active_user else None,
                alert_triggered=True,
                metadata={"anomalies": anomalies, "deferred": True},
            )

        # 2. Exit Lock Gate
        utterance = str(payload.get("text", "")).strip()
        if self.active_session is not None and (
            etype == SpineEventType.SATISFIED_EXIT or self._is_exit_confirmed(utterance)
        ):
            self.state = SpineState.EXIT_CONFIRM
            self.active_session.satisfied_confirmed = True
            self.active_session.ended_at = time.time()
            if not self.active_session.summary:
                self.active_session.summary = "Care session completed and confirmed by user."
            self.memory.save_care_session(self.active_session)
            uname = self.active_user.name if self.active_user else "friend"
            self.active_session = None
            self.active_user = None
            self.triage_active = False
            self.state = SpineState.IDLE
            return SpineResponse(
                state=SpineState.IDLE,
                spoken_text=f"I am glad you are satisfied with my care, {uname}. Standing by.",
                active_user=None,
                session_closed=True,
            )

        # 3. Active ONBOARDING name capture
        if self.state == SpineState.ONBOARDING and etype == SpineEventType.USER_UTTERANCE:
            name = extract_person_name(utterance)
            if name:
                user = self.memory.lookup_user(name=name) or self.memory.create_user(
                    name=name,
                    face_embedding=payload.get("face_embedding"),
                    voice_signature=payload.get("voice_signature"),
                    comfort_style=self.config.default_comfort_style,
                )
                self._ensure_session(user, "ONBOARDING")
                self.state = SpineState.LISTENING
                return SpineResponse(
                    state=self.state,
                    spoken_text=f"Hello, {user.name}. Your profile is saved. How may I help you?",
                    active_user=user.name,
                )
            return SpineResponse(
                state=SpineState.ONBOARDING,
                spoken_text="I did not catch your name. What should I call you?",
            )

        # 4. Highest-Priority Distress ("Ow!") -> immediate triage
        if etype == SpineEventType.DISTRESS_OW or (
            etype == SpineEventType.RATING_SUBMITTED
            and isinstance(payload.get("pain_rating"), (int, float))
            and payload["pain_rating"] >= self.config.high_pain_threshold
        ):
            self.triage_active = True
            if self.active_user is None:
                user = self.memory.lookup_user(
                    user_id=payload.get("user_id"),
                    name=payload.get("name"),
                    face_embedding=payload.get("face_embedding"),
                )
                if user is None:
                    self.state = SpineState.ONBOARDING
                    return SpineResponse(
                        state=SpineState.ONBOARDING,
                        spoken_text="I heard distress. Hello. I am Hugo. Who are you?",
                        metadata={"triage_pending": True},
                    )
                self._ensure_session(user, etype.value)

            if etype == SpineEventType.RATING_SUBMITTED and self.active_session:
                self.active_session.pain_rating = int(payload["pain_rating"])
            self.active_session.lollipop_offered = True
            self.active_session.summary = "Distress triage triggered; lollipop comfort offered."
            self.memory.save_care_session(self.active_session)
            self.state = SpineState.LOLLIPOP_MODE
            return SpineResponse(
                state=SpineState.LOLLIPOP_MODE,
                spoken_text=f"I am right here, {self.active_user.name}. Let us triage your discomfort and take a lollipop.",
                active_user=self.active_user.name,
                lollipop_offered=True,
                metadata={"triage": True},
            )

        # 5. Person Identity Resolution for normal interaction events
        if self.active_user is None:
            inferred_name = payload.get("name") or (extract_person_name(utterance) if utterance else None)
            user = self.memory.lookup_user(
                user_id=payload.get("user_id"),
                name=inferred_name,
                face_embedding=payload.get("face_embedding"),
                voice_signature=payload.get("voice_signature"),
            )
            if user is None:
                self.state = SpineState.ONBOARDING
                return SpineResponse(
                    state=SpineState.ONBOARDING,
                    spoken_text="Hello. I am Hugo. Who are you?",
                )
            self._ensure_session(user, etype.value)
            if etype == SpineEventType.PROXIMITY_SEEN:
                self.state = SpineState.LISTENING
                return SpineResponse(
                    state=SpineState.LISTENING,
                    spoken_text=f"Welcome back, {user.name}. How are you feeling today?",
                    active_user=user.name,
                )

        # 6. Lollipop Comfort Request
        if etype == SpineEventType.LOLLIPOP_REQUEST or (
            utterance and any(k in utterance.lower() for k in self.config.lollipop_triggers)
        ):
            if self.active_session:
                self.active_session.lollipop_offered = True
                self.memory.save_care_session(self.active_session)
            self.state = SpineState.LOLLIPOP_MODE
            return SpineResponse(
                state=SpineState.LOLLIPOP_MODE,
                spoken_text=f"I cannot give a physical hug, {self.active_user.name}, so please take a lollipop for comfort.",
                active_user=self.active_user.name,
                lollipop_offered=True,
            )

        # 7. Rating Submission
        if etype == SpineEventType.RATING_SUBMITTED:
            if self.active_session:
                if "pain_rating" in payload and payload["pain_rating"] is not None:
                    self.active_session.pain_rating = int(payload["pain_rating"])
                if "satisfaction_rating" in payload and payload["satisfaction_rating"] is not None:
                    self.active_session.satisfaction_rating = int(payload["satisfaction_rating"])
                self.memory.save_care_session(self.active_session)
            self.state = SpineState.RESULTS_RATING
            return SpineResponse(
                state=SpineState.RESULTS_RATING,
                spoken_text="Thank you. Your care rating has been saved. Say 'I am satisfied with my care' when you are ready to finish.",
                active_user=self.active_user.name if self.active_user else None,
            )

        # 8. Surfing vs Thinking for general USER_UTTERANCE
        if etype == SpineEventType.USER_UTTERANCE:
            is_surf = any(k in utterance.lower() for k in ("search", "look up", "weather", "news", "what is"))
            self.state = SpineState.SURFING if is_surf else SpineState.THINKING
            return SpineResponse(
                state=self.state,
                spoken_text=f"Looking that up for you, {self.active_user.name}." if is_surf else f"I hear you, {self.active_user.name}. Let me check.",
                active_user=self.active_user.name,
                metadata={"utterance": utterance, "surfing": is_surf},
            )

        self.state = SpineState.LISTENING
        return SpineResponse(
            state=SpineState.LISTENING,
            spoken_text=f"Hello, {self.active_user.name}. I am listening.",
            active_user=self.active_user.name,
        )
