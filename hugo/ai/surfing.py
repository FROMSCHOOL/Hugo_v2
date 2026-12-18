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

    async def surf(self, user_utterance: str, *, doctor_search: bool = False) -> str:
        """Query Hack Club AI for live web search results and return a concise summary."""
        import httpx

        query = build_search_query(user_utterance)
        url = f"{self._base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        system_prompt = (
            "You are a factual web search assistant. Return a concise, accurate summary of current information."
        )
        if doctor_search:
            system_prompt = (
                "Find current doctors, clinics, and primary-care providers for the requested area. "
                "Return up to five real provider names, addresses, specialties, and official provider "
                "or appointment pages when verified. Never invent listings, URLs, hours, or availability. "
                "State clearly when details could not be verified. Do not book, call, message, or submit forms."
            )

        payload = {
            "model": self._search_model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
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
            text = (
                body.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
                .strip()
            )
            citations = body.get("citations", [])
            if isinstance(citations, list):
                sources = [str(url).strip() for url in citations if str(url).strip().startswith("https://")]
                if sources:
                    text = f"{text}\n\nSources:\n" + "\n".join(dict.fromkeys(sources))
            if text:
                return text
        except Exception as exc:
            logger.warning("Web surfing lookup failed for %r: %s", query, exc)

        if doctor_search:
            return ""

        # Fallback: live Google News RSS headlines so "today's news" always works
        try:
            import urllib.parse
            import xml.etree.ElementTree as ET

            rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.get(rss_url)
                if r.status_code == 200:
                    root = ET.fromstring(r.text)
                    titles = [
                        item.findtext("title", "").strip()
                        for item in root.findall(".//item")[:4]
                        if item.findtext("title")
                    ]
                    if titles:
                        return "Latest headlines: " + " | ".join(titles)
        except Exception as exc:
            logger.warning("RSS fallback failed for %r: %s", query, exc)
        return ""
