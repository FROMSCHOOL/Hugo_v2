"""Normalized event schema and priority definitions for Baymax."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any


class EventType(str, Enum):
    """All supported incoming event types on the laptop event bus."""

    PROXIMITY_DETECTED = "PROXIMITY_DETECTED"
    SCHEDULED_TICK = "SCHEDULED_TICK"
    AUDIO_DISTRESS = "AUDIO_DISTRESS"
    USER_SPEECH = "USER_SPEECH"
    TABLET_INPUT = "TABLET_INPUT"
    CAMERA_FRAME = "CAMERA_FRAME"


class EventPriority(IntEnum):
    """Priority ordering (lower integer = higher urgency)."""

    CRITICAL = 0  # AUDIO_DISTRESS ("Ow!"), high pain rating
    HIGH = 1      # USER_SPEECH, interactive TABLET_INPUT
    NORMAL = 2    # PROXIMITY_DETECTED, SCHEDULED_TICK
    LOW = 3       # CAMERA_FRAME, background telemetry


_DEFAULT_PRIORITY_MAP: dict[EventType, EventPriority] = {
    EventType.AUDIO_DISTRESS: EventPriority.CRITICAL,
    EventType.USER_SPEECH: EventPriority.HIGH,
    EventType.TABLET_INPUT: EventPriority.HIGH,
    EventType.PROXIMITY_DETECTED: EventPriority.NORMAL,
    EventType.SCHEDULED_TICK: EventPriority.NORMAL,
    EventType.CAMERA_FRAME: EventPriority.LOW,
}


@dataclass(slots=True)
class BaymaxEvent:
    """Normalized event structure flowing through the central event bus."""

    event_type: EventType
    source: str
    payload: dict[str, Any] = field(default_factory=dict)
    priority: EventPriority = EventPriority.NORMAL
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        """Serialize event to a JSON-compatible dictionary."""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "source": self.source,
            "event_type": self.event_type.value,
            "priority": int(self.priority),
            "payload": self.payload,
        }


def normalize_event(
    raw_type: str | EventType,
    source: str,
    payload: dict[str, Any] | None = None,
    *,
    priority_override: EventPriority | None = None,
    timestamp: float | None = None,
    high_pain_threshold: int = 7,
) -> BaymaxEvent:
    """Normalize a raw incoming signal into a structured BaymaxEvent."""
    event_type = raw_type if isinstance(raw_type, EventType) else EventType(str(raw_type).upper())
    data = dict(payload) if payload else {}
    priority = priority_override or _DEFAULT_PRIORITY_MAP[event_type]

    # Promote high pain ratings from tablet input to CRITICAL
    if event_type == EventType.TABLET_INPUT:
        pain_rating = data.get("pain_rating")
        if isinstance(pain_rating, (int, float)) and pain_rating >= high_pain_threshold:
            priority = EventPriority.CRITICAL

    return BaymaxEvent(
        event_type=event_type,
        source=source,
        payload=data,
        priority=priority,
        timestamp=timestamp if timestamp is not None else time.time(),
    )
