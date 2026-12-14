import asyncio
import random
import time
import httpx
from fastapi import HTTPException
from app.config import settings
from app.platform_core import telemetry

client: httpx.AsyncClient | None = None
DEADLINE = 2.5


def headers(s, attempt=1):
    return {
        "X-Internal-Secret": settings.internal_secret,
        "X-Tenant-Id": s.tenant_id,
        "X-Customer-Id": s.customer_id,
        "X-Session-Id": s.session_id,
        "X-Account-Id": s.active_account_id,
        "X-Attempt": str(attempt),
    }


async def fetch(session, system: str) -> dict | None:
    assert client is not None
    if system not in {"loans", "cards", "payments", "policies", "crm", "servicing"}:
        raise ValueError("Unknown dependency")
    trace = telemetry.active.get()
    deadline = time.monotonic() + DEADLINE
    if trace:
        trace.deadline = trace.deadline or deadline
        deadline = trace.deadline

    def emit(phase):
        if trace and session.current(trace.turn):
            trace.turn.events.put_nowait(trace.turn.event("status", dependency=system, phase=phase))

    timer = asyncio.get_running_loop().call_later(0.35, emit, "pending")
    phase = "complete"
    active_span = None
    try:
        async with asyncio.timeout_at(
            asyncio.get_running_loop().time() + max(0, deadline - time.monotonic())
        ):
            for attempt in (1, 2):
                with telemetry.span(system, attempt) as item:
                    active_span = item
                    try:
                        res = await client.get(
                            f"/mock/{system}/snapshot", headers=headers(session, attempt)
                        )
                        if res.is_success:
                            active_span = None
                            return res.json()
                        item["status"] = str(res.status_code)
                        active_span = None
                        if res.status_code not in (429, 502, 503, 504):
                            return None
                    except httpx.TransportError:
                        item["status"] = "network"
                        active_span = None
                if attempt == 1:
                    await asyncio.sleep(random.uniform(0.025, 0.075))
    except TimeoutError:
        phase = "deadline"
        if active_span is not None:
            active_span["status"] = "deadline"
    finally:
        if timer.when() <= asyncio.get_running_loop().time():
            emit(phase)
        timer.cancel()
    return None


async def submit(session, payload: dict) -> dict:
    assert client is not None
    with telemetry.span("submit") as item:
        try:
            res = await client.post(
                "/mock/servicing/requests", headers=headers(session), json=payload, timeout=2.5
            )
            if res.is_success:
                return res.json()
        except (httpx.TransportError, ValueError):
            raise HTTPException(504, "Checking request status") from None
        item["status"] = str(res.status_code)
        if res.status_code >= 500:
            raise HTTPException(504, "Checking request status")
        raise HTTPException(res.status_code, "Request rejected by servicing")
