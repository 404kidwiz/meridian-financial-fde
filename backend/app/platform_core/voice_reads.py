"""Overlap snapshot GETs with one voice turn. Never cache actions, status or policy."""

import asyncio
import time
from contextlib import contextmanager
from contextvars import ContextVar

from app.mock_enterprise import db
from app.mock_enterprise.chaos import preset
from app.platform_core import connector_runtime, telemetry
from app.platform_core.state_store import SessionState, TurnContext

# Only these mock sources are immutable. A mutable upstream needs version validation.
IMMUTABLE = {"loans", "payments", "cards"}
MAX_AGE = 2.5
_bound: ContextVar["VoiceReads | None"] = ContextVar("voice_reads", default=None)


def _scope(s):
    return (s.tenant_id, s.principal_id, s.session_id, s.customer_id, s.workflow_id, s.active_account_id)


class VoiceReads:
    def __init__(self, session: SessionState, turn: TurnContext):
        self.session = session
        self.turn = turn
        self.scope = _scope(session)
        self.revision = session.revision
        self.tasks: dict[str, asyncio.Task] = {}
        self.closed = False

    def _current(self):
        return not self.closed and self.session.current(self.turn) and self.scope == _scope(self.session)

    def _eligible(self):
        return self.session.revision == self.revision and preset(self.session.session_id) == "normal"

    def start(self, tool: str | None = None):
        """Warm at most two dependencies, selected from the authenticated product's pack."""
        from app.platform_core.tool_registry import ACTIONS, PACKS

        if not self._current() or not self._eligible() or tool in ACTIONS:
            return
        pack = PACKS.get(self.session.workflow_id)
        if not pack:
            return
        for journey in pack.journeys:
            if tool is not None and journey.handler != tool:
                continue
            for dep in journey.dependencies:
                history = journey.handler == "review_charge" and dep == "servicing"
                if (dep in IMMUTABLE or history) and dep not in self.tasks:
                    self.tasks[dep] = asyncio.create_task(self._read(dep))

    def refresh_expiring(self, lead: float):
        """Replace snapshots that will be stale at speech end, while ASR runs."""
        if not self._current() or not self._eligible():
            return
        deadline = time.monotonic() + lead
        for dep, task in self.tasks.items():
            if task.done() and not task.cancelled():
                data, _, finished, _ = task.result()
                if data and deadline - finished > MAX_AGE:
                    self.tasks[dep] = asyncio.create_task(self._read(dep))

    async def _read(self, dep):
        # No status or trace may escape before a verified tool actually needs the read.
        telemetry.active.set(None)
        started = time.monotonic()
        data = None
        version = db.request_version() if dep == "servicing" else None
        if self._current() and self._eligible():
            try:
                data = await connector_runtime.fetch(self.session, dep)
            except Exception:
                # Speculation is optional. The normal runtime handles failed reads on demand.
                pass
        return data, started, time.monotonic(), version

    @contextmanager
    def bind(self):
        token = _bound.set(self)
        try:
            yield
        finally:
            _bound.reset(token)

    def close(self):
        self.closed = True
        for task in self.tasks.values():
            task.cancel()
        self.tasks.clear()

    async def consume_history(self):
        task = self.tasks.get("servicing")
        return await self.consume("servicing", task) if task else None

    async def consume(self, dep, task):
        started = time.monotonic()
        pending = False

        def status(phase):
            nonlocal pending
            if self._current():
                pending = True
                self.turn.events.put_nowait(self.turn.event("status", dependency=dep, phase=phase))

        # Start the user-facing patience timer only once the lookup is actually needed.
        timer = asyncio.get_running_loop().call_later(0.35, status, "pending")
        try:
            data, sent, finished, version = await task
        finally:
            timer.cancel()
            if pending:
                status("complete")
        if not self._current():
            return None
        changed = dep == "servicing" and (version is None or version is not db.request_version())
        if changed or not data or not self._eligible() or time.monotonic() - finished > MAX_AGE:
            fresh = await connector_runtime.fetch(self.session, dep)
            return fresh if self._current() else None
        trace = telemetry.active.get()
        if trace and trace.turn is self.turn:
            trace.data["spans"].append(
                dict(
                    name=dep,
                    attempt=1,
                    status="ok",
                    offset_ms=round((sent - trace.start) * 1000, 2),
                    duration_ms=round((finished - sent) * 1000, 2),
                )
            )
            trace.data["metrics"][f"{dep}_prefetch_wait_ms"] = round(
                max(0, finished - started) * 1000, 2
            )
        return data


def review_history(session: SessionState) -> VoiceReads | None:
    """Only a read-only charge review may consume a versioned servicing snapshot."""
    reads = _bound.get()
    if reads and reads.session is session and "servicing" in reads.tasks:
        return reads
    return None


async def fetch(session: SessionState, dep: str):
    reads = _bound.get()
    if reads and reads.session is session:
        if not reads._current():
            return None
        if dep in IMMUTABLE and dep in reads.tasks and reads._eligible():
            return await reads.consume(dep, reads.tasks[dep])
    return await connector_runtime.fetch(session, dep)
