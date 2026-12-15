"""Opt-in guardrails for a single-process preview. Restarting resets these counters."""

from collections import deque
from contextlib import contextmanager
from time import monotonic

from app.config import settings

MAX_CALL_SECONDS = 12 * 60
MAX_CALLS = 4
_active = 0


class HourlyLimit:
    def __init__(self, limit: int):
        self.limit = limit
        self.starts: deque[float] = deque()

    def allow(self) -> bool:
        # No await between check and reservation on the single ASGI event loop.
        if not settings.preview_limits:
            return True
        now = monotonic()
        while self.starts and self.starts[0] <= now - 3600:
            self.starts.popleft()
        if len(self.starts) >= self.limit:
            return False
        self.starts.append(now)
        return True


text = HourlyLimit(120)
voice = HourlyLimit(20)


@contextmanager
def voice_slot():
    """Count authenticated browser calls, including those still shutting down."""
    global _active
    if not settings.preview_limits:
        yield True
    elif _active >= MAX_CALLS:
        yield False
    else:
        _active += 1
        try:
            yield True
        finally:
            _active -= 1
