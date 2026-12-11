"""Web surfing / live lookup integration via Hack Club AI (ai.hackclub.com)."""

from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

_FILLER_PREFIXES = re.compile(
    r"^(?:hey\s+(?:hugo|hugo)|hugo|hugo|can you|could you|please|look up|search for|google)\s+",
    re.I,
)


def build_search_query(user_utterance: str) -> str:
    """Clean a user utterance into a focused search query."""
    cleaned = user_utterance.strip()
    for _ in range(3):
        updated = _FILLER_PREFIXES.sub("", cleaned).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned or user_utterance.strip()


class WebSurfer:
    """Fetches up-to-date lookup context via Hack Club AI during SURFING state."""

    def __init__(
        self,
        *,
        base_url: str = "https://ai.hackclub.com/proxy/v1",
        api_key: str = "",
        search_model: str = "perplexity/sonar",
        timeout_seconds: float = 25.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._search_model = search_model
        self._timeout = timeout_seconds

    async def surf(self, user_utterance: str) -> str:
        """Query Hack Club AI for live web search results and return a concise summary."""
        import httpx

        query = build_search_query(user_utterance)
        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "model": self._search_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a factual web search assistant. Return a concise, "
                        "accurate summary of current information for the user's query."
                    ),
                },
                {"role": "user", "content": query},
            ],
            "temperature": 0.2,
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                body = resp.json()
            return (
                body.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
        except Exception as exc:
            logger.warning("Web surfing lookup failed for %r: %s", query, exc)
            return ""
