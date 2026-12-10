"""Priority event bus and event definitions for Hugo's central brain spine."""

from __future__ import annotations

import asyncio
import itertools
import time
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any


class SpineEventType(str, Enum):
    DISTRESS_OW = "DISTRESS_OW"
    PROXIMITY_SEEN = "PROXIMITY_SEEN"
    USER_UTTERANCE = "USER_UTTERANCE"
    LOLLIPOP_REQUEST = "LOLLIPOP_REQUEST"
    RATING_SUBMITTED = "RATING_SUBMITTED"
    SATISFIED_EXIT = "SATISFIED_EXIT"
    SENSOR_TICK = "SENSOR_TICK"


class SpinePriority(IntEnum):
    HIGHEST = 0     # DISTRESS_OW or urgent pain/comfort triggers
    INTERACTION = 1 # PROXIMITY_SEEN, USER_UTTERANCE, LOLLIPOP_REQUEST, RATING_SUBMITTED, SATISFIED_EXIT
    SCHEDULED = 2   # SENSOR_TICK background polling


_DEFAULT_PRIORITIES: dict[SpineEventType, SpinePriority] = {
    SpineEventType.DISTRESS_OW: SpinePriority.HIGHEST,
    SpineEventType.PROXIMITY_SEEN: SpinePriority.INTERACTION,
    SpineEventType.USER_UTTERANCE: SpinePriority.INTERACTION,
    SpineEventType.LOLLIPOP_REQUEST: SpinePriority.INTERACTION,
    SpineEventType.RATING_SUBMITTED: SpinePriority.INTERACTION,
    SpineEventType.SATISFIED_EXIT: SpinePriority.INTERACTION,
    SpineEventType.SENSOR_TICK: SpinePriority.SCHEDULED,
}


@dataclass(slots=True)
class SpineEvent:
    event_type: SpineEventType
    payload: dict[str, Any] = field(default_factory=dict)
    source: str = "system"
    priority: SpinePriority = SpinePriority.INTERACTION
    timestamp: float = field(default_factory=time.time)

    @classmethod
    def create(
        cls,
        event_type: SpineEventType | str,
        payload: dict[str, Any] | None = None,
        *,
        source: str = "system",
        high_pain_threshold: int = 7,
    ) -> SpineEvent:
        etype = event_type if isinstance(event_type, SpineEventType) else SpineEventType(str(event_type).upper())
        data = dict(payload) if payload else {}
        prio = _DEFAULT_PRIORITIES[etype]

        if etype == SpineEventType.RATING_SUBMITTED:
            pain = data.get("pain_rating")
            if isinstance(pain, (int, float)) and pain >= high_pain_threshold:
                prio = SpinePriority.HIGHEST
        elif etype == SpineEventType.USER_UTTERANCE:
            text = str(data.get("text", "")).lower()
            if any(k in text for k in ("ow!", "ouch", "it hurts", "that hurts")):
                prio = SpinePriority.HIGHEST

        return cls(event_type=etype, payload=data, source=source, priority=prio)


class PriorityBus:
    """Async priority queue ensuring urgent events preempt background ticks."""

    def __init__(self) -> None:
        self._queue: asyncio.PriorityQueue[tuple[int, int, SpineEvent]] = asyncio.PriorityQueue()
        self._seq = itertools.count()

    async def publish(self, event: SpineEvent) -> None:
        await self._queue.put((int(event.priority), next(self._seq), event))

    async def get_next(self) -> SpineEvent:
        _, _, event = await self._queue.get()
        return event

    def task_done(self) -> None:
        self._queue.task_done()

    @property
    def qsize(self) -> int:
        return self._queue.qsize()
