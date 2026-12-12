"""Caregiver call/escalation alerts (webhook + admin) and voice-scheduled reminders."""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

_CAREGIVER_CALL_RE = re.compile(
    r"\b(call\s+(?:my\s+)?(?:caregiver|mom|dad|mother|father|family|doctor|nurse|help|emergency)|"
    r"notify\s+(?:my\s+)?caregiver|get\s+help\s+now)\b",
    re.I,
)

_REMINDER_RE = re.compile(
    r"\bremind\s+me\s+(?:to\s+)?(?P<task>.+?)\s+in\s+(?P<num>\d+)\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
    re.I,
)


def detect_caregiver_call(text: str) -> bool:
    """Return True if the user is asking Hugo to call or alert a caregiver."""
    return bool(_CAREGIVER_CALL_RE.search(text or ""))


def parse_reminder_request(text: str) -> tuple[str, int] | None:
    """Parse 'remind me to <task> in <N> <unit>' into (task, delay_seconds)."""
    m = _REMINDER_RE.search(text or "")
    if not m:
        return None
    task = m.group("task").strip(" .?!")
    num = max(1, int(m.group("num")))
    unit = m.group("unit").lower()
    if unit.startswith("sec"):
        delay = num
    elif unit.startswith("min"):
        delay = num * 60
    else:
        delay = num * 3600
    return (task, min(delay, 24 * 3600))


@dataclass(slots=True)
class CaregiverAlert:
    alert_id: str
    user_name: str
    reason: str
    severity: str
    webhook_sent: bool
    created_at: float


class CaregiverNotifier:
    """Dispatches caregiver escalation alerts to Admin Dashboard and optional webhook (ntfy/Discord/Twilio)."""

    def __init__(self, *, webhook_url: str = "", caregiver_name: str = "Primary Caregiver") -> None:
        self.webhook_url = webhook_url.strip()
        self.caregiver_name = caregiver_name
        self.alerts: list[CaregiverAlert] = []

    async def trigger(
        self,
        *,
        user_name: str,
        reason: str,
        severity: str = "high",
    ) -> CaregiverAlert:
        sent = False
        if self.webhook_url:
            try:
                import httpx

                payload = {
                    "title": f"Hugo Caregiver Alert ({severity.upper()})",
                    "caregiver": self.caregiver_name,
                    "user": user_name,
                    "reason": reason,
                    "timestamp": time.time(),
                }
                async with httpx.AsyncClient(timeout=6.0) as client:
                    resp = await client.post(self.webhook_url, json=payload)
                    sent = 200 <= resp.status_code < 300
            except Exception as exc:
                logger.warning("Caregiver webhook failed: %s", exc)

        alert = CaregiverAlert(
            alert_id=f"alt_{uuid.uuid4().hex[:8]}",
            user_name=user_name,
            reason=reason,
            severity=severity,
            webhook_sent=sent,
            created_at=time.time(),
        )
        self.alerts.append(alert)
        if len(self.alerts) > 50:
            self.alerts = self.alerts[-50:]
        return alert


@dataclass(slots=True)
class ReminderItem:
    reminder_id: str
    task: str
    user_name: str
    due_at: float
    fired: bool = False


class ReminderScheduler:
    """Lightweight async reminder scheduler for medicine, hydration, and check-ins."""

    def __init__(self, on_due: Callable[[ReminderItem], Awaitable[None]]) -> None:
        self._on_due = on_due
        self.items: list[ReminderItem] = []
        self._tasks: list[asyncio.Task[None]] = []

    def schedule(self, *, task: str, delay_seconds: int, user_name: str = "friend") -> ReminderItem:
        item = ReminderItem(
            reminder_id=f"rem_{uuid.uuid4().hex[:8]}",
            task=task,
            user_name=user_name,
            due_at=time.time() + max(1, delay_seconds),
        )
        self.items.append(item)
        if len(self.items) > 50:
            self.items = self.items[-50:]

        async def _wait_and_fire() -> None:
            try:
                await asyncio.sleep(max(1, delay_seconds))
                item.fired = True
                await self._on_due(item)
            except asyncio.CancelledError:
                pass

        self._tasks.append(asyncio.create_task(_wait_and_fire(), name=f"reminder-{item.reminder_id}"))
        return item

    def cancel_all(self) -> None:
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
