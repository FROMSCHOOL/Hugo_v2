"""Async priority event bus for the Baymax laptop server."""

from __future__ import annotations

import asyncio
import itertools
import logging
from collections import defaultdict
from typing import Awaitable, Callable

from baymax.events.models import BaymaxEvent, EventType

logger = logging.getLogger(__name__)

EventHandler = Callable[[BaymaxEvent], Awaitable[None]]


class AsyncEventBus:
    """Priority-ordered async event bus supporting typed and wildcard subscribers."""

    def __init__(self, maxsize: int = 0) -> None:
        self._queue: asyncio.PriorityQueue[tuple[int, int, BaymaxEvent]] = (
            asyncio.PriorityQueue(maxsize=maxsize)
        )
        self._seq = itertools.count()
        self._subscribers: dict[EventType | None, list[EventHandler]] = defaultdict(list)
        self._running = False
        self._worker_task: asyncio.Task[None] | None = None

    def subscribe(
        self, handler: EventHandler, event_type: EventType | None = None
    ) -> None:
        """Register an async handler for a specific EventType or all events (None)."""
        self._subscribers[event_type].append(handler)

    def unsubscribe(
        self, handler: EventHandler, event_type: EventType | None = None
    ) -> None:
        """Remove a previously registered handler."""
        handlers = self._subscribers.get(event_type, [])
        if handler in handlers:
            handlers.remove(handler)

    async def publish(self, event: BaymaxEvent) -> None:
        """Enqueue an event according to its priority and arrival order."""
        await self._queue.put((int(event.priority), next(self._seq), event))

    def publish_nowait(self, event: BaymaxEvent) -> None:
        """Non-blocking publish for synchronous callbacks."""
        self._queue.put_nowait((int(event.priority), next(self._seq), event))

    async def dispatch_once(self) -> BaymaxEvent:
        """Pop the highest-priority event and invoke all matching subscribers."""
        _, _, event = await self._queue.get()
        try:
            handlers = list(self._subscribers.get(event.event_type, []))
            handlers.extend(self._subscribers.get(None, []))
            for handler in handlers:
                try:
                    await handler(event)
                except Exception:
                    logger.exception(
                        "Unhandled error in event handler %s for %s",
                        getattr(handler, "__name__", repr(handler)),
                        event.event_type.value,
                    )
        finally:
            self._queue.task_done()
        return event

    async def _run_loop(self) -> None:
        while self._running:
            try:
                await self.dispatch_once()
            except asyncio.CancelledError:
                break

    def start(self) -> None:
        """Start the background dispatch loop."""
        if self._running:
            return
        self._running = True
        self._worker_task = asyncio.create_task(self._run_loop(), name="baymax-event-bus")

    async def stop(self) -> None:
        """Stop the background dispatch loop gracefully."""
        self._running = False
        if self._worker_task is not None:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

    @property
    def pending_count(self) -> int:
        """Number of events currently waiting in the queue."""
        return self._queue.qsize()
