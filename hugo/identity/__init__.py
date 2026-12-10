"""Person recognition and onboarding service for Hugo."""

from hugo.db.store import ProfileStore, UserProfile
from hugo.identity.recognizer import (
    ONBOARDING_PROMPT,
    IdentityMatch,
    IdentityService,
    extract_explicit_name_change,
    extract_name_from_speech,
)

__all__ = [
    "ONBOARDING_PROMPT",
    "IdentityMatch",
    "IdentityService",
    "extract_explicit_name_change",
    "extract_name_from_speech",
]
