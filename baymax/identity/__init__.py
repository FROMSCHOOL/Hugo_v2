"""Person recognition and onboarding service for Baymax."""

from baymax.db.store import ProfileStore, UserProfile
from baymax.identity.recognizer import (
    ONBOARDING_PROMPT,
    IdentityMatch,
    IdentityService,
    extract_name_from_speech,
)

__all__ = [
    "ONBOARDING_PROMPT",
    "IdentityMatch",
    "IdentityService",
    "extract_name_from_speech",
]
