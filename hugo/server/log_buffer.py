"""In-memory ring-buffer log handler with live async subscriber notifications."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Awaitable, Callable


@dataclass(slots=True)
class LogEntry:
    timestamp: float
    level: str
    logger: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "level": self.level,
            "logger": self.logger,
            "message": self.message,
        }


class LiveLogBuffer(logging.Handler):
    """Captures Python logs into a ring buffer and notifies async admin subscribers."""

    def __init__(self, maxlen: int = 400) -> None:
        super().__init__()
        self._entries: deque[LogEntry] = deque(maxlen=maxlen)
        self._listeners: list[Callable[[dict[str, Any]], Awaitable[None]]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def add_listener(self, fn: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        if fn not in self._listeners:
            self._listeners.append(fn)

    def remove_listener(self, fn: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
        except Exception:
            msg = record.getMessage()
        entry = LogEntry(
            timestamp=time.time(),
            level=record.levelname,
            logger=record.name,
            message=msg,
        )
        self._entries.append(entry)
        if self._loop is not None and self._listeners and not self._loop.is_closed():
            payload = {"type": "terminal_log", "entry": entry.to_dict()}
            for fn in list(self._listeners):
                try:
                    self._loop.call_soon_threadsafe(asyncio.create_task, fn(payload))
                except RuntimeError:
                    pass

    def recent(self, limit: int = 120) -> list[dict[str, Any]]:
        items = list(self._entries)[-limit:]
        return [e.to_dict() for e in items]


_GLOBAL_LOG_BUFFER: LiveLogBuffer | None = None


def get_live_log_buffer() -> LiveLogBuffer:
    """Return the singleton LiveLogBuffer attached to the root hugo logger."""
    global _GLOBAL_LOG_BUFFER
    if _GLOBAL_LOG_BUFFER is None:
        buf = LiveLogBuffer(maxlen=400)
        buf.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        root_hugo = logging.getLogger("hugo")
        root_hugo.addHandler(buf)
        if root_hugo.level == logging.NOTSET:
            root_hugo.setLevel(logging.INFO)
        _GLOBAL_LOG_BUFFER = buf
    return _GLOBAL_LOG_BUFFER
