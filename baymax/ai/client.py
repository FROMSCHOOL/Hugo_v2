"""Hack Club AI client (https://ai.hackclub.com/proxy/v1) and JSON response parser."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from baymax.db.store import SessionRecord, UserProfile

logger = logging.getLogger(__name__)

BAYMAX_SYSTEM_PROMPT = """You are Baymax, a gentle, calm, attentive personal care companion built around a laptop server, a stomach tablet display/speaker, and Arduino LED eyes and lips.
Your tone is warm, unhurried, supportive, and clear. Never rush the user.
Follow these rules strictly:
1. Always address a recognized user by their saved name and factor in their saved baseline, history, and current sensor readings when relevant.
2. If the user is unknown and onboarding is active, greet them warmly and ask: "Hello. I am Baymax. Who are you?"
3. You do not have physical hug hardware. When a user is upset, stressed, tired, or completing a check-in and comfort would help, kindly offer a lollipop as a friendly comfort/reward gesture.
4. Keep spoken_text concise and natural for voice playback on a tablet speaker. Include Chatterbox-Turbo (350M) paralinguistic tags like [chuckle] or [sigh] sparingly at natural pauses where they fit genuine emotion.
5. Do not end or dismiss the care session on your own. Remind or invite the user to say "I am satisfied with my care" when they feel complete.
6. Return ONLY valid JSON matching this schema:
{
  "spoken_text": "string with optional [chuckle] or [sigh] tags",
  "ui_status": "LISTENING | THINKING | SURFING | SPEAKING | LOLLIPOP_MODE",
  "eye_expression": "calm | attentive | caring | happy | alert",
  "offer_lollipop": true or false,
  "show_rating": true or false,
  "results_summary": "concise findings or surfed answer summary",
  "training_or_care_steps": ["step 1", "step 2"]
}"""

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


@dataclass(slots=True)
class AIResponse:
    """Structured response returned by Hack Club AI for voice and tablet UI."""

    spoken_text: str
    ui_status: str = "SPEAKING"
    eye_expression: str = "caring"
    offer_lollipop: bool = False
    show_rating: bool = False
    results_summary: str = ""
    training_or_care_steps: list[str] = field(default_factory=list)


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

    return AIResponse(
        spoken_text=str(data.get("spoken_text", "")).strip()
        or "I am right here with you.",
        ui_status=str(data.get("ui_status", "SPEAKING")).upper(),
        eye_expression=str(data.get("eye_expression", "caring")).lower(),
        offer_lollipop=bool(data.get("offer_lollipop", default_offer_lollipop)),
        show_rating=bool(data.get("show_rating", default_show_rating)),
        results_summary=str(data.get("results_summary", "")).strip(),
        training_or_care_steps=steps,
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
        {"role": "system", "content": BAYMAX_SYSTEM_PROMPT},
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

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        default_offer_lollipop: bool = False,
        default_show_rating: bool = False,
    ) -> AIResponse:
        """Send chat completion request to https://ai.hackclub.com/proxy/v1."""
        import httpx

        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.6,
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()

        content = (
            body.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        return parse_ai_response(
            content,
            default_offer_lollipop=default_offer_lollipop,
            default_show_rating=default_show_rating,
        )
