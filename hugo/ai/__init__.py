"""Hack Club AI client and web surfing lookup helpers."""

from hugo.ai.client import (
    HUGO_SYSTEM_PROMPT,
    AIResponse,
    HackClubAIClient,
    build_context_messages,
    parse_ai_response,
)
from hugo.ai.surfing import WebSurfer, build_search_query

__all__ = [
    "HUGO_SYSTEM_PROMPT",
    "AIResponse",
    "HackClubAIClient",
    "WebSurfer",
    "build_context_messages",
    "build_search_query",
    "parse_ai_response",
]
