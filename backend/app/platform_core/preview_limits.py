"""Opt-in guardrails for a single-process preview. Restarting resets these counters."""

from collections import deque
from contextlib import contextmanager
from time import monotonic

from app.config import settings

MAX_CALL_SECONDS = 12 * 60
MAX_CALLS = 4
# A reconnect loop within one visit must leave capacity for other reviewers.
MAX_VISIT_ATTEMPTS = 8
_active = 0


class HourlyLimit:
    def __init__(self, limit: int):
        self.limit = limit
        self.starts: deque[float] = deque()

    def available(self, *, reserve: int = 0) -> bool:
        if not settings.preview_limits:
            return True
        now = monotonic()
        while self.starts and self.starts[0] <= now - 3600:
            self.starts.popleft()
        return len(self.starts) < self.limit - reserve

    def allow(self, *, reserve: int = 0) -> bool:
        # Recheck and charge on the single ASGI loop only when starting an attempt.
        if not self.available(reserve=reserve):
            return False
        if settings.preview_limits:
            self.starts.append(monotonic())
        return True


visits = HourlyLimit(240)
chat_turns = HourlyLimit(2400)
text = HourlyLimit(120)
voice = HourlyLimit(20)


def start_voice(visit: HourlyLimit, *, reserve: int = 0) -> bool:
    """Charge both budgets or neither. Runs without an await on the ASGI loop."""
    if not visit.available() or not voice.allow(reserve=reserve):
        return False
    return visit.allow()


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
