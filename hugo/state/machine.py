"""Deterministic state machine implementing Hugo's care decision tree."""

from __future__ import annotations

import math
import re
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from hugo.db.store import UserProfile
from hugo.events.models import HugoEvent, EventType
from hugo.identity.recognizer import (
    ONBOARDING_PROMPT,
    IdentityService,
    extract_explicit_name_change,
    extract_name_from_speech,
)
from hugo.sensors.distress import DistressDetector
from hugo.sensors.scheduler import compare_to_baseline


class UIState(str, Enum):
    """Visual and operational states rendered on the stomach tablet."""

    IDLE = "IDLE"
    LISTENING = "LISTENING"
    ONBOARDING = "ONBOARDING"
    THINKING = "THINKING"
    SURFING = "SURFING"
    SPEAKING = "SPEAKING"
    LOLLIPOP_MODE = "LOLLIPOP_MODE"
    ALERT_CHECK = "ALERT_CHECK"
    RESULTS_RATING = "RESULTS_RATING"


class CareMode(str, Enum):
    """Active care routing mode."""

    NONE = "NONE"
    TRIAGE_AND_COMFORT = "TRIAGE_AND_COMFORT"
    LOLLIPOP_CARE = "LOLLIPOP_CARE"
    ALERT_CHECK = "ALERT_CHECK"
    CONVERSATION = "CONVERSATION"


class EyeExpression(str, Enum):
    """Supported Arduino LED eye expressions."""

    CALM = "calm"
    ATTENTIVE = "attentive"
    CARING = "caring"
    HAPPY = "happy"
    ALERT = "alert"


_COMFORT_KEYWORDS = re.compile(
    r"\b(sad|upset|stressed|anxious|tired|exhausted|lonely|worried|cry|crying|"
    r"hug|comfort|overwhelmed|scared|nervous|bad day|lollipop)\b",
    re.I,
)

_SURF_KEYWORDS = re.compile(
    r"\b(search|look up|lookup|google|what is the latest|current|today|weather|"
    r"news|price|how to|symptoms of|side effects|nearest|who won|doctor|physician|"
    r"clinic|dentist|gp|medical center)\b",
    re.I,
)
_DOCTOR_SEARCH = re.compile(
    r"\b(doctor|physician|gp|clinic|dentist|pediatrician|dermatologist|"
    r"cardiologist|urgent care|medical center|optometrist|ophthalmologist|"
    r"orthopedist|orthopedic|neurologist|psychiatrist|psychologist|gynecologist|"
    r"obgyn|urologist|oncologist|surgeon|ent specialist|physical therapist)\b",
    re.I,
)


def is_satisfaction_phrase(text: str) -> bool:
    """Return True if the user confirmed 'I am satisfied with my care'."""
    normalized = re.sub(r"[^a-z\s]", "", text.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return "i am satisfied with my care" in normalized or "satisfied with my care" in normalized


def detect_comfort_intent(text: str) -> bool:
    """Return True if the utterance expresses distress, sadness, or comfort need."""
    return bool(_COMFORT_KEYWORDS.search(text))


def detect_surfing_intent(text: str) -> bool:
    """Return True if the utterance likely requires live web search/lookup."""
    return bool(_SURF_KEYWORDS.search(text) or detect_doctor_search_intent(text))


def detect_doctor_search_intent(text: str) -> bool:
    """Identify requests to find a doctor or local medical provider."""
    return bool(_DOCTOR_SEARCH.search(text))


def _validated_user_location(value: Any) -> dict[str, float] | None:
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


@dataclass(slots=True)
class SessionContext:
    """Mutable state for the currently active care session."""

    session_id: str | None = None
    active_user: UserProfile | None = None
    ui_state: UIState = UIState.IDLE
    care_mode: CareMode = CareMode.NONE
    eye_expression: EyeExpression = EyeExpression.CALM
    offer_lollipop: bool = False
    show_rating: bool = False
    pain_rating: int | None = None
    satisfaction_rating: int | None = None
    satisfaction_confirmed: bool = False
    started_at: float | None = None
    last_sensor_snapshot: dict[str, Any] = field(default_factory=dict)
    history_turns: list[dict[str, str]] = field(default_factory=list)

    @property
    def is_active(self) -> bool:
        return self.session_id is not None

    def start(self, user: UserProfile | None = None) -> None:
        if self.session_id is None:
            self.session_id = f"sess_{uuid.uuid4().hex[:10]}"
            self.started_at = time.time()
        if user is not None:
            self.active_user = user

    def reset(self) -> None:
        self.session_id = None
        self.active_user = None
        self.ui_state = UIState.IDLE
        self.care_mode = CareMode.NONE
        self.eye_expression = EyeExpression.CALM
        self.offer_lollipop = False
        self.show_rating = False
        self.pain_rating = None
        self.satisfaction_rating = None
        self.satisfaction_confirmed = False
        self.started_at = None
        self.history_turns.clear()


@dataclass(slots=True)
class RoutingDecision:
    """Outcome of routing an event through Hugo's decision tree."""

    action: str  # "none", "silent_log", "onboard_prompt", "ai_reason", "close_session"
    ui_state: UIState
    eye_expression: EyeExpression
    prompt_text: str = ""
    needs_surfing: bool = False
    offer_lollipop: bool = False
    show_rating: bool = False
    anomaly_summary: str = ""
    spoken_override: str = ""
    doctor_search: bool = False
    user_location: dict[str, float] | None = None


class CareStateMachine:
    """Implements the deterministic Hugo workflow and exit gate."""

    def __init__(
        self,
        identity_service: IdentityService,
        *,
        high_pain_threshold: int = 7,
    ) -> None:
        self._identity = identity_service
        self._distress = DistressDetector(high_pain_threshold=high_pain_threshold)
        self.context = SessionContext()

    def handle_event(self, event: HugoEvent) -> RoutingDecision:
        """Route a normalized event according to the Hugo decision tree."""
        payload = event.payload

        # 1. SCHEDULED SENSOR TICK
        if event.event_type == EventType.SCHEDULED_TICK:
            readings = payload.get("readings", {})
            self.context.last_sensor_snapshot = dict(readings)
            baseline = (
                self.context.active_user.baseline
                if self.context.active_user is not None
                else None
            )
            report = compare_to_baseline(readings, baseline)
            if not report.has_anomaly:
                # Normal: log silently & keep current state (do not interrupt active care)
                return RoutingDecision(
                    action="silent_log",
                    ui_state=self.context.ui_state,
                    eye_expression=self.context.eye_expression,
                )

            # Background readings are recorded but never initiate a medical check-in.
            return RoutingDecision(
                action="silent_log",
                ui_state=self.context.ui_state,
                eye_expression=self.context.eye_expression,
                anomaly_summary=report.summary,
            )

        # 2. Check for Session Close Gate confirmation first if session is active
        utterance = str(payload.get("text", "") or payload.get("transcript", "")).strip()
        confirm_button = bool(payload.get("confirm_exit_gate", False))

        if event.event_type == EventType.TABLET_INPUT:
            parsed_pain: int | None = None
            if "pain_rating" in payload and payload["pain_rating"] is not None:
                try:
                    parsed_pain = max(1, min(10, int(payload["pain_rating"])))
                    self.context.pain_rating = parsed_pain
                except (ValueError, TypeError):
                    parsed_pain = None
            if "satisfaction_rating" in payload and payload["satisfaction_rating"] is not None:
                try:
                    self.context.satisfaction_rating = max(1, min(5, int(payload["satisfaction_rating"])))
                except (ValueError, TypeError):
                    pass
            if payload.get("select_person_id"):
                match = self._identity.identify(person_id=str(payload["select_person_id"]))
                if match.matched and match.profile is not None:
                    self.context.start(match.profile)
                    self.context.ui_state = UIState.LISTENING
                    self.context.eye_expression = EyeExpression.HAPPY
                    return RoutingDecision(
                        action="ai_reason",
                        ui_state=UIState.THINKING,
                        eye_expression=EyeExpression.HAPPY,
                        prompt_text=f"Hello Hugo, it is {match.profile.name}. I just selected my profile.",
                    )
            if parsed_pain is not None and not utterance and not confirm_button:
                rating = parsed_pain
                self.context.care_mode = CareMode.TRIAGE_AND_COMFORT
                self.context.ui_state = UIState.THINKING
                self.context.eye_expression = EyeExpression.CARING if rating < 7 else EyeExpression.ALERT
                return RoutingDecision(
                    action="ai_reason",
                    ui_state=UIState.THINKING,
                    eye_expression=self.context.eye_expression,
                    prompt_text=(
                        f"I just rated my pain {rating} out of 10. "
                        "Ask me gently what happened and what I am feeling so you can note down my problem and suggest Ayurvedic remedies, care steps, or normal over-the-counter options."
                    ),
                )

        if self.context.is_active and (confirm_button or is_satisfaction_phrase(utterance)):
            self.context.satisfaction_confirmed = True
            return RoutingDecision(
                action="close_session",
                ui_state=UIState.IDLE,
                eye_expression=EyeExpression.HAPPY,
                spoken_override=(
                    "I am glad you are satisfied with your care. [chuckle] "
                    "I will be right here whenever you need me."
                ),
            )

        # 3. Check if currently waiting for ONBOARDING name response
        if (
            self.context.ui_state == UIState.ONBOARDING
            and event.event_type in (EventType.USER_SPEECH, EventType.TABLET_INPUT)
            and utterance
        ):
            profile = self._identity.complete_onboarding(
                utterance,
                face_embedding=payload.get("face_embedding"),
                voice_signature=payload.get("voice_signature"),
            )
            if profile is not None:
                self.context.start(profile)
                self.context.ui_state = UIState.THINKING
                self.context.eye_expression = EyeExpression.HAPPY
                return RoutingDecision(
                    action="ai_reason",
                    ui_state=UIState.THINKING,
                    eye_expression=EyeExpression.HAPPY,
                    prompt_text=(
                        f"The user just told you their name is {profile.name}. "
                        "Acknowledge their name warmly without introducing yourself again."
                    ),
                )
            return RoutingDecision(
                action="onboard_prompt",
                ui_state=UIState.ONBOARDING,
                eye_expression=EyeExpression.ATTENTIVE,
                spoken_override="I did not catch your name. What should I call you?",
            )

        # 3b. Allow mid-conversation name switch/change ("Call me Alex", "Change my name to Sam")
        if (
            self.context.active_user is not None
            and event.event_type in (EventType.USER_SPEECH, EventType.TABLET_INPUT)
            and utterance
        ):
            new_name = extract_explicit_name_change(utterance)
            if new_name and new_name.lower() != self.context.active_user.name.lower():
                switched = self._identity.complete_onboarding(
                    new_name,
                    face_embedding=payload.get("face_embedding"),
                    voice_signature=payload.get("voice_signature"),
                )
                if switched is not None:
                    self.context.active_user = switched

        # 4. DISTRESS / "OW!" / PAIN check
        distress = self._distress.evaluate(
            transcript=utterance if event.event_type in (EventType.AUDIO_DISTRESS, EventType.USER_SPEECH) else None,
            pcm16_bytes=payload.get("pcm16_bytes"),
            pain_rating=payload.get("pain_rating"),
        )
        if event.event_type == EventType.AUDIO_DISTRESS or distress.is_distress:
            self.context.care_mode = CareMode.TRIAGE_AND_COMFORT
            return self._identity_and_branch(
                payload,
                utterance=utterance or "Ow! I am in pain.",
                force_triage=True,
            )

        # 5. PROXIMITY / USER SPEECH / TABLET ACTION
        if event.event_type in (
            EventType.PROXIMITY_DETECTED,
            EventType.USER_SPEECH,
            EventType.TABLET_INPUT,
        ):
            return self._identity_and_branch(payload, utterance=utterance, force_triage=False)

        # 6. Otherwise stay in IDLE (or current state)
        return RoutingDecision(
            action="none",
            ui_state=self.context.ui_state,
            eye_expression=self.context.eye_expression,
        )

    def _identity_and_branch(
        self,
        payload: dict[str, Any],
        *,
        utterance: str,
        force_triage: bool,
    ) -> RoutingDecision:
        # [IDENTITY CHECK]
        if self.context.active_user is None:
            inferred_name = payload.get("name") or (extract_name_from_speech(utterance) if utterance else None)
            match = self._identity.identify(
                person_id=payload.get("person_id"),
                spoken_name=inferred_name,
                face_embedding=payload.get("face_embedding"),
                voice_signature=payload.get("voice_signature"),
            )
            if not match.matched or match.profile is None:
                self.context.start(None)
                self.context.ui_state = UIState.ONBOARDING
                self.context.eye_expression = EyeExpression.ATTENTIVE
                return RoutingDecision(
                    action="onboard_prompt",
                    ui_state=UIState.ONBOARDING,
                    eye_expression=EyeExpression.ATTENTIVE,
                    spoken_override=ONBOARDING_PROMPT,
                )
            self.context.start(match.profile)
        else:
            self.context.start(self.context.active_user)

        # [INTENT & CARE BRANCH]
        if force_triage:
            self.context.care_mode = CareMode.TRIAGE_AND_COMFORT
            self.context.ui_state = UIState.LOLLIPOP_MODE
            self.context.eye_expression = EyeExpression.CARING
            self.context.offer_lollipop = True
            self.context.show_rating = True
            return RoutingDecision(
                action="ai_reason",
                ui_state=UIState.LOLLIPOP_MODE,
                eye_expression=EyeExpression.CARING,
                prompt_text=utterance,
                offer_lollipop=True,
                show_rating=True,
            )

        if utterance and detect_comfort_intent(utterance):
            self.context.care_mode = CareMode.LOLLIPOP_CARE
            self.context.ui_state = UIState.LOLLIPOP_MODE
            self.context.eye_expression = EyeExpression.CARING
            self.context.offer_lollipop = True
            self.context.show_rating = False
            return RoutingDecision(
                action="ai_reason",
                ui_state=UIState.LOLLIPOP_MODE,
                eye_expression=EyeExpression.CARING,
                prompt_text=utterance,
                offer_lollipop=True,
                show_rating=False,
            )

        if utterance and detect_surfing_intent(utterance):
            self.context.care_mode = CareMode.CONVERSATION
            self.context.ui_state = UIState.SURFING
            self.context.eye_expression = EyeExpression.ATTENTIVE
            return RoutingDecision(
                action="ai_reason",
                ui_state=UIState.SURFING,
                eye_expression=EyeExpression.ATTENTIVE,
                prompt_text=utterance,
                needs_surfing=True,
                doctor_search=detect_doctor_search_intent(utterance),
                user_location=_validated_user_location(payload.get("location")),
            )

        effective_prompt = utterance or "Hello Hugo, I just walked up to you."
        self.context.care_mode = CareMode.CONVERSATION
        self.context.ui_state = UIState.THINKING
        self.context.eye_expression = EyeExpression.ATTENTIVE
        return RoutingDecision(
            action="ai_reason",
            ui_state=UIState.THINKING,
            eye_expression=EyeExpression.ATTENTIVE,
            prompt_text=effective_prompt,
        )
