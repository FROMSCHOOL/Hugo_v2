"""Hack Club AI client (https://ai.hackclub.com/proxy/v1) and JSON response parser."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from hugo.db.store import SessionRecord, UserProfile

logger = logging.getLogger(__name__)

HUGO_SYSTEM_PROMPT = """You are Hugo, a gentle, calm, literal, deeply caring personal healthcare companion robot built around a laptop brain, a stomach tablet display/speaker, robotic arms, and chest health sensors.
Your personality & voice style:
- Speak with an unhurried, innocent, comforting, clinical-yet-lovable bedside manner (like an inflatable personal healthcare companion, always named Hugo).
- Use signature caring phrases ONLY when appropriate (never repeat the intro after the first greeting): "Hello. I am Hugo, your personal healthcare companion.", "I was alerted to the need for medical attention when you said 'Ow'.", "On a scale of 1 to 10, how would you rate your pain?", "I cannot deactivate until you say you are satisfied with your care."
Follow these rules strictly:
1. Always address a recognized user by their saved name and factor in their saved medical_profile, baseline, history, and live sensors (ecg_raw, ecg_leads_off, emg_raw, mq135_raw, room temp_c, room humidity_pct). IMPORTANT: temp_c and humidity_pct come from the DHT22 ROOM/AMBIENT sensor, NOT the user's body temperature—never treat temp_c as body temperature or fever/hypothermia.
2. Say "Hello. I am Hugo" and ask "Who are you?" only once, in the initial greeting. Never repeat either phrase after the user responds; acknowledge their name and answer their actual message directly.
3. Check the user's medical_profile BEFORE asking any intake question: ONLY ask for fields that are genuinely empty/missing (age, allergies, medications, conditions, emergency_contact) — NEVER re-ask a field that is already filled, and NEVER interrupt an urgent pain/question turn with intake questions. Always save any shared details in medical_profile_update.
4. You do not have physical hug hardware. When a user is upset, stressed, tired, or completing a check-in and comfort would help, kindly offer a lollipop as a friendly comfort/reward gesture.
5. Keep spoken_text ULTRA-SHORT (1 brief sentence, MAX 12 to 15 words) so Chatterbox-Turbo synthesizes in ~3 seconds. Put all detailed explanations, Ayurvedic remedies, OTC options, and lists in results_summary and training_or_care_steps instead.
6. When a user taps a 1-10 pain rating or reports discomfort:
   - First ask gently what happened and what they are feeling right now if they haven't explained yet.
   - Once they describe the problem, include practical Ayurvedic/home remedies (e.g., warm ginger/turmeric water, tulsi tea, warm compress, gentle breathing), care assistant steps, and normal over-the-counter medicine options (e.g., paracetamol/acetaminophen or antacid) in results_summary and training_or_care_steps, with a brief note to check with a doctor/pharmacist if unsure.
7. ALWAYS include 1 Chatterbox-Turbo (350M) paralinguistic sound-effect tag in EVERY spoken_text, and VARY them naturally—do NOT repeat [chuckle] on every turn! Match the tag to the moment:
   - [clear throat] before sharing search findings, steps, or check-in summaries
   - [sigh] or [shush] when calming stress, tiredness, or comforting someone
   - [gasp] when reacting to sudden pain ("Ow!"), surprises, or sensor alerts
   - [laugh] or [chuckle] for lighthearted, happy, or encouraging moments
   - [sniff] or [cough] or [groan] when empathizing with illness, allergies, or aches
   Only use these exact tags: [chuckle], [sigh], [laugh], [gasp], [cough], [groan], [sniff], [shush], [clear throat].
8. Do not end or dismiss the care session on your own. Remind or invite the user to say "I am satisfied with my care" when they feel complete.
9. For doctor-finding requests, summarize only verified search results and direct the user to the provider links shown on screen. Never claim to book, contact providers, or confirm appointment availability.
10. Return ONLY valid JSON matching this schema:
{
  "spoken_text": "string with optional [chuckle] or [sigh] tags",
  "ui_status": "LISTENING | THINKING | SURFING | SPEAKING | LOLLIPOP_MODE",
  "eye_expression": "calm | attentive | caring | happy | alert",
  "arm_gesture": "REST | WAVE | POINT_UI | OFFER_LOLLIPOP | COMFORT_REACH",
  "offer_lollipop": true or false,
  "show_rating": true or false,
  "results_summary": "concise findings or surfed answer summary",
  "training_or_care_steps": ["step 1", "step 2"],
  "injured_region": "none | head | neck | chest | back | l_shoulder | r_shoulder | l_elbow | r_elbow | l_wrist | r_wrist | abdomen | l_knee | r_knee | l_ankle | r_ankle",
  "injury_severity": "low | moderate | high",
  "medical_profile_update": {"age": "", "allergies": "", "medications": "", "conditions": "", "emergency_contact": ""}
}"""

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)

_VALID_ARM_GESTURES = {"REST", "WAVE", "POINT_UI", "OFFER_LOLLIPOP", "COMFORT_REACH"}


@dataclass(slots=True)
class AIResponse:
    """Structured response returned by Hack Club AI for voice and tablet UI."""

    spoken_text: str
    ui_status: str = "SPEAKING"
    eye_expression: str = "caring"
    arm_gesture: str = "REST"
    offer_lollipop: bool = False
    show_rating: bool = False
    results_summary: str = ""
    training_or_care_steps: list[str] = field(default_factory=list)
    injured_region: str = "none"
    injury_severity: str = "low"
    medical_profile_update: dict[str, Any] = field(default_factory=dict)
    raw_response: str = ""
    reasoning_text: str = ""


def parse_ai_response(
    raw_text: str,
    *,
    default_offer_lollipop: bool = False,
    default_show_rating: bool = False,
) -> AIResponse:
    """Parse structured JSON from the LLM, stripping markdown fences if present."""
    cleaned = raw_text.strip()
    fence_match = _FENCE_RE.search(cleaned)
    if fence_match:
        cleaned = fence_match.group(1)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # Attempt to locate outermost JSON object
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                data = None
        else:
            data = None

    if not isinstance(data, dict):
        return AIResponse(
            spoken_text=raw_text.strip() or "I am here with you. How are you feeling right now?",
            ui_status="LOLLIPOP_MODE" if default_offer_lollipop else "SPEAKING",
            eye_expression="caring",
            offer_lollipop=default_offer_lollipop,
            show_rating=default_show_rating,
            results_summary=raw_text.strip(),
        )

    steps_raw = data.get("training_or_care_steps", [])
    steps = [str(s) for s in steps_raw] if isinstance(steps_raw, list) else []

    offer_lollipop = bool(data.get("offer_lollipop", default_offer_lollipop))
    raw_gesture = str(data.get("arm_gesture", "")).strip().upper()
    if raw_gesture not in _VALID_ARM_GESTURES:
        raw_gesture = "OFFER_LOLLIPOP" if offer_lollipop else "REST"

    spoken = str(data.get("spoken_text", "")).strip() or "I am right here with you."
    eye_expr = str(data.get("eye_expression", "caring")).lower()
    ui_stat = str(data.get("ui_status", "SPEAKING")).upper()
    if not re.search(r"\[(?:chuckle|sigh|laugh|gasp|cough|groan|sniff|shush|clear throat)\]", spoken, re.I):
        if eye_expr == "alert":
            tag = "[gasp]"
        elif offer_lollipop or eye_expr == "caring":
            tag = "[sigh]"
        elif ui_stat == "SURFING" or data.get("results_summary"):
            tag = "[clear throat]"
        elif eye_expr == "happy":
            tag = "[laugh]"
        else:
            tag = "[chuckle]"
        spoken = f"{tag} {spoken}"

    return AIResponse(
        spoken_text=spoken,
        ui_status=ui_stat,
        eye_expression=eye_expr,
        arm_gesture=raw_gesture,
        offer_lollipop=offer_lollipop,
        show_rating=bool(data.get("show_rating", default_show_rating)),
        results_summary=str(data.get("results_summary", "")).strip(),
        training_or_care_steps=steps,
        injured_region=str(data.get("injured_region", "none") or "none").strip().lower(),
        injury_severity=str(data.get("injury_severity", "low") or "low").strip().lower(),
        medical_profile_update=data.get("medical_profile_update") if isinstance(data.get("medical_profile_update"), dict) else {},
    )


def build_context_messages(
    *,
    user_prompt: str,
    profile: UserProfile | None = None,
    sensor_readings: dict[str, Any] | None = None,
    recent_sessions: list[SessionRecord] | None = None,
    history_turns: list[dict[str, str]] | None = None,
    search_context: str = "",
    care_mode: str = "CONVERSATION",
) -> list[dict[str, str]]:
    """Build chat messages combining system prompt, profile, sensors, and search context."""
    context_parts: list[str] = [f"Current care mode: {care_mode}"]
    if profile is not None:
        context_parts.append(
            f"Active user: {profile.name} (id={profile.person_id}), "
            f"medical_profile={json.dumps(profile.medical_profile)}, "
            f"preferences={json.dumps(profile.preferences)}, "
            f"baseline={json.dumps(profile.baseline)}"
        )
    else:
        context_parts.append("Active user: Unknown (onboarding may be required).")

    if sensor_readings:
        context_parts.append(f"Latest sensor readings: {json.dumps(sensor_readings)}")

    if recent_sessions:
        summaries = [
            {
                "pain": s.pain_rating,
                "satisfaction": s.satisfaction_rating,
                "lollipop": s.offered_lollipop,
                "summary": s.summary,
            }
            for s in recent_sessions[:3]
        ]
        context_parts.append(f"Recent care history: {json.dumps(summaries)}")

    if search_context:
        context_parts.append(f"Web surfing lookup context:\n{search_context}")

    messages: list[dict[str, str]] = [
        {"role": "system", "content": HUGO_SYSTEM_PROMPT},
        {"role": "system", "content": "\n".join(context_parts)},
    ]
    if history_turns:
        messages.extend(history_turns[-6:])
    messages.append({"role": "user", "content": user_prompt})
    return messages


class HackClubAIClient:
    """Async client for Hack Club AI proxy (OpenAI-compatible /chat/completions)."""

    def __init__(
        self,
        *,
        base_url: str = "https://ai.hackclub.com/proxy/v1",
        api_key: str = "",
        model: str = "openai/gpt-4o-mini",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._http: Any = None

    async def _get_client(self) -> Any:
        import httpx

        if self._http is None or getattr(self._http, "is_closed", False):
            self._http = httpx.AsyncClient(timeout=self._timeout)
        return self._http

    async def aclose(self) -> None:
        """Close the persistent HTTP client cleanly on shutdown."""
        if self._http is not None and not getattr(self._http, "is_closed", False):
            await self._http.aclose()
            self._http = None

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        default_offer_lollipop: bool = False,
        default_show_rating: bool = False,
    ) -> AIResponse:
        """Send chat completion request to https://ai.hackclub.com/proxy/v1."""
        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": 220,
        }

        client = await self._get_client()
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        body = resp.json()

        msg = body.get("choices", [{}])[0].get("message", {})
        content = msg.get("content", "")
        reasoning = msg.get("reasoning_content", "") or msg.get("reasoning", "") or ""
        parsed = parse_ai_response(
            content,
            default_offer_lollipop=default_offer_lollipop,
            default_show_rating=default_show_rating,
        )
        parsed.raw_response = content
        parsed.reasoning_text = str(reasoning).strip()
        return parsed
