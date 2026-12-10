"""Face/voice identity matching and unknown-user onboarding for Hugo."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from hugo.db.store import ProfileStore, UserProfile

ONBOARDING_PROMPT = "Hello. I am Hugo. Who are you?"

_NAME_PATTERNS = [
    re.compile(r"(?:change my name to|my name is|actually i am|actually i'm|i am|i'm|it is|it's|its|this is|call me)\s+([A-Za-z][A-Za-z\-']{1,30})", re.I),
]

_NON_NAME_WORDS = {
    "hi", "hello", "hey", "hugo", "hugo", "help", "ow", "ouch", "yes", "no",
    "ok", "okay", "thanks", "thank", "please", "good", "bad", "fine",
    "hurt", "hurts", "pain", "sick", "tired", "sad", "happy", "stressed",
    "satisfied", "here", "sorry", "feeling", "ready", "better",
}


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def extract_explicit_name_change(text: str) -> str | None:
    """Parse an explicit mid-conversation name switch/change phrase."""
    cleaned = text.strip()
    if not cleaned:
        return None
    for pattern in _NAME_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            candidate = match.group(1).strip()
            if candidate.lower() not in _NON_NAME_WORDS:
                return candidate.title()
    return None


def extract_name_from_speech(text: str) -> str | None:
    """Parse a user's name from an onboarding utterance."""
    cleaned = text.strip()
    if not cleaned:
        return None

    for pattern in _NAME_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            candidate = match.group(1).strip()
            if candidate.lower() not in _NON_NAME_WORDS:
                return candidate.title()

    # Fallback: single or two-word reply like "Hiro" or "Hiro Hamada"
    tokens = re.findall(r"[A-Za-z][A-Za-z\-']+", cleaned)
    if 1 <= len(tokens) <= 2 and all(t.lower() not in _NON_NAME_WORDS for t in tokens):
        return " ".join(tok.title() for tok in tokens)
    return None


@dataclass(slots=True)
class IdentityMatch:
    """Result of attempting to recognize the person interacting with Hugo."""

    matched: bool
    profile: UserProfile | None = None
    confidence: float = 0.0
    method: str = "none"


class IdentityService:
    """Matches incoming face/voice/name cues against the SQLite profile store."""

    def __init__(
        self,
        store: ProfileStore,
        *,
        face_threshold: float = 0.85,
        voice_threshold: float = 0.85,
    ) -> None:
        self._store = store
        self._face_threshold = face_threshold
        self._voice_threshold = voice_threshold

    def identify(
        self,
        *,
        person_id: str | None = None,
        spoken_name: str | None = None,
        face_embedding: list[float] | None = None,
        voice_signature: list[float] | None = None,
    ) -> IdentityMatch:
        """Resolve an incoming person against stored profiles."""
        if person_id:
            profile = self._store.get_user(person_id)
            if profile:
                return IdentityMatch(True, profile, 1.0, "person_id")

        if spoken_name:
            profile = self._store.get_user_by_name(spoken_name)
            if profile:
                return IdentityMatch(True, profile, 0.95, "name")

        users = self._store.list_users()

        if face_embedding is not None:
            best_profile: UserProfile | None = None
            best_score = 0.0
            for user in users:
                if user.face_embedding is None:
                    continue
                score = _cosine_similarity(face_embedding, user.face_embedding)
                if score > best_score:
                    best_score = score
                    best_profile = user
            if best_profile is not None and best_score >= self._face_threshold:
                return IdentityMatch(True, best_profile, best_score, "face")

        if voice_signature is not None:
            best_profile = None
            best_score = 0.0
            for user in users:
                if user.voice_signature is None:
                    continue
                score = _cosine_similarity(voice_signature, user.voice_signature)
                if score > best_score:
                    best_score = score
                    best_profile = user
            if best_profile is not None and best_score >= self._voice_threshold:
                return IdentityMatch(True, best_profile, best_score, "voice")

        return IdentityMatch(matched=False)

    def complete_onboarding(
        self,
        utterance_or_name: str,
        *,
        face_embedding: list[float] | None = None,
        voice_signature: list[float] | None = None,
    ) -> UserProfile | None:
        """Parse a name from onboarding input and save or load the user profile."""
        parsed_name = extract_name_from_speech(utterance_or_name)
        if not parsed_name:
            return None

        existing = self._store.get_user_by_name(parsed_name)
        if existing is not None:
            return existing

        return self._store.create_user(
            name=parsed_name,
            face_embedding=face_embedding,
            voice_signature=voice_signature,
        )
