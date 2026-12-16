"""Public demo budgets are opt-in, process-wide and independent of session identity."""

import asyncio
from contextlib import ExitStack, asynccontextmanager, contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.platform_core import llm_client, orchestrator, preview_limits as limits
from app.platform_core.state_store import sessions
from app.voice import gemini_live


@pytest.fixture(autouse=True)
def preview(monkeypatch):
    monkeypatch.setattr(settings, "preview_limits", True)
    monkeypatch.setattr(limits, "voice", limits.HourlyLimit(20))
    monkeypatch.setattr(limits, "text", limits.HourlyLimit(120))


def test_window_moves_and_disabled_mode_bypasses_usage(monkeypatch):
    now = 10
    monkeypatch.setattr(limits, "monotonic", lambda: now)
    assert limits.voice.allow()
    now += 1
    assert all(limits.voice.allow() for _ in range(19))
    assert not limits.voice.allow()
    assert all(limits.text.allow() for _ in range(120))
    assert not limits.text.allow()
    now = 3610
    assert limits.voice.allow() and not limits.voice.allow()
    assert not limits.text.allow()
    monkeypatch.setattr(settings, "preview_limits", False)
    assert limits.voice.allow() and limits.text.allow()
    assert len(limits.voice.starts) == 20 and len(limits.text.starts) == 120


async def test_exhausted_text_budget_uses_verified_guided_path(client, monkeypatch):
    create = AsyncMock()
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm_client, "client", sdk)
    monkeypatch.setattr(settings, "openrouter_api_key", "offline")
    monkeypatch.setattr(limits, "text", limits.HourlyLimit(0))
    for _ in range(2):
        issued = await client.post("/api/auth/session", json={})
        s = sessions[issued.json()["session_id"]]
        turn = await orchestrator.begin_turn(s)
        events = await orchestrator.execute(s, turn, "What was my last payment?")
        assert events[-1]["text_mode"] == "Live"
        assert any(e["type"] == "calculation" for e in events)
        assert "789.19" in str(events)
        assert not s.pending_action_id
        turn = await orchestrator.begin_turn(s)
        free_form = await orchestrator.execute(s, turn, "Which installment cleared most recently?")
        assert free_form[-1]["text_mode"] == "Degraded"
    create.assert_not_awaited()


@pytest.fixture
def voice_client(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "offline")

    class Live:
        async def send(self, command):
            pass

        async def messages(self):
            await asyncio.Event().wait()
            yield

    @asynccontextmanager
    async def connect(*_):
        yield Live()

    monkeypatch.setattr(gemini_live, "connect", connect)
    with TestClient(app) as client:
        yield client


@contextmanager
def open_call(client):
    s = client.post("/api/auth/session", json={}).json()
    with client.websocket_connect(
        "/ws/voice/" + s["session_id"], headers={"origin": "http://localhost:5173"}
    ) as ws:
        ws.send_json({"type": "authenticate", "token": s["token"]})
        yield ws


def test_concurrent_capacity_rejection_does_not_consume_another_provider_start(voice_client):
    with ExitStack() as stack:
        sockets = []
        for _ in range(4):
            ws = stack.enter_context(open_call(voice_client))
            sockets.append(ws)
            assert ws.receive_json()["type"] == "ready"
        with open_call(voice_client) as busy:
            assert "busy" in busy.receive_json()["message"]
            assert busy.receive()["code"] == 4429
        assert len(limits.voice.starts) == 4
        for ws in sockets:
            ws.send_json({"type": "stop"})
            assert ws.receive()["code"] == 1000
    with open_call(voice_client) as next_call:
        assert next_call.receive_json()["type"] == "ready"
        next_call.send_json({"type": "stop"})
        assert next_call.receive()["code"] == 1000


def test_new_session_cannot_bypass_hourly_limit(voice_client, monkeypatch):
    monkeypatch.setattr(limits, "voice", limits.HourlyLimit(1))
    with open_call(voice_client) as first:
        assert first.receive_json()["type"] == "ready"
        first.send_json({"type": "stop"})
        assert first.receive()["code"] == 1000
    with open_call(voice_client) as second:
        event = second.receive_json()
        assert event["scope"] == "connection" and not event["retryable"]
        assert "hourly" in event["message"]
        assert second.receive()["code"] == 1000


def test_time_limit_closes_socket_and_releases_slot(voice_client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_CALL_SECONDS", 0.1)
    with open_call(voice_client) as ws:
        assert ws.receive_json()["type"] == "ready"
        assert "time limit" in ws.receive_json()["message"]
        assert ws.receive()["code"] == 4429
    assert limits._active == 0


def test_reconnect_cannot_bypass_voice_budget(voice_client, monkeypatch):
    monkeypatch.setattr(limits, "voice", limits.HourlyLimit(1))
    attempts = []

    @asynccontextmanager
    async def failing(*_):
        attempts.append(True)
        raise OSError("simulated network loss")
        yield

    monkeypatch.setattr(gemini_live, "connect", failing)
    with open_call(voice_client) as ws:
        assert ws.receive_json()["phase"] == "reconnecting"
        event = ws.receive_json()
        assert event["scope"] == "connection" and "hourly" in event["message"]
        assert ws.receive()["code"] == 1000
    assert len(attempts) == 1


async def test_guided_commands_preserve_provider_quota(client, monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", "offline")
    plan = AsyncMock(return_value=("last_payment", {}))
    monkeypatch.setattr(llm_client, "plan", plan)
    issued = await client.post("/api/auth/session", json={})
    s = sessions[issued.json()["session_id"]]
    for message in ("Show failed payments", "What if $5,000 instead?", "What was my last payment?"):
        result = await orchestrator.execute(s, await orchestrator.begin_turn(s), message)
        assert any(e["type"] == "calculation" for e in result)
    plan.assert_not_awaited()
    await orchestrator.execute(
        s, await orchestrator.begin_turn(s), "Which installment cleared most recently?"
    )
    plan.assert_awaited_once()


async def test_public_visit_budget_and_browser_headers(client, monkeypatch):
    monkeypatch.setattr(limits, "visits", limits.HourlyLimit(1))
    issued = await client.post("/api/auth/session", json={})
    assert "frame-ancestors 'none'" in issued.headers["content-security-policy"]
    assert issued.headers["x-frame-options"] == "DENY"
    assert issued.headers["strict-transport-security"] == "max-age=31536000"
    assert (await client.post("/api/auth/session", json={})).status_code == 429
    switched = await client.post(
        "/api/auth/session",
        json={"workflow_id": "credit_cards"},
        headers={"Authorization": "Bearer " + issued.json()["token"]},
    )
    assert switched.status_code == 200


async def test_expired_isolated_history_pruned_and_chat_limited(client, monkeypatch):
    from app.mock_enterprise import db

    monkeypatch.setattr(limits, "chat_turns", limits.HourlyLimit(0))
    issued = (await client.post("/api/auth/session", json={})).json()
    s = sessions[issued["session_id"]]
    response = await client.post(
        "/api/chat/turn",
        json={
            "session_id": s.session_id,
            "workflow_id": s.workflow_id,
            "client_turn_id": "test",
            "message": "What is my next payment?",
        },
        headers={"Authorization": "Bearer " + issued["token"]},
    )
    assert response.status_code == 429 and s.generation == 0
    await db.audit(s.tenant_id, s.customer_id, "test", "preview")
    assert await db.audits(s.tenant_id, s.customer_id)
    s.expires_at = 0
    assert (await client.post("/api/auth/session", json={})).status_code == 200
    assert not await db.audits(s.tenant_id, s.customer_id)


def test_an_exhausted_visit_preserves_other_reviewers_and_survives_switches(voice_client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_VISIT_ATTEMPTS", 1)
    issued = voice_client.post("/api/auth/session", json={}).json()
    assert limits.start_voice(sessions[issued["session_id"]].voice_budget)
    switched = voice_client.post(
        "/api/auth/session",
        json={"workflow_id": "credit_cards"},
        headers={"authorization": "Bearer " + issued["token"]},
    ).json()
    with voice_client.websocket_connect(
        "/ws/voice/" + switched["session_id"], headers={"origin": "http://localhost:5173"}
    ) as ws:
        ws.send_json({"type": "authenticate", "token": switched["token"]})
        assert "hourly" in ws.receive_json()["message"]
        assert ws.receive()["code"] == 1000
    assert len(limits.voice.starts) == 1
    with open_call(voice_client) as second:
        assert second.receive_json()["type"] == "ready"
        second.send_json({"type": "stop"})
        assert second.receive()["code"] == 1000
    assert len(limits.voice.starts) == 2


def test_reserved_attempt_does_not_debit_visit_and_window_expires(monkeypatch):
    now = 10
    monkeypatch.setattr(limits, "monotonic", lambda: now)
    visit = limits.HourlyLimit(1)
    assert not limits.start_voice(visit, reserve=20)
    assert not visit.starts
    assert limits.start_voice(visit)
    assert not limits.start_voice(visit)
    now += 3600
    assert limits.start_voice(visit)


def test_preview_reload_preserves_only_voice_allowance(voice_client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_VISIT_ATTEMPTS", 1)
    url = "/api/auth/session"
    first = voice_client.post(url, json={})
    cookie = "__Secure-meridian-voice"
    flags = first.headers["set-cookie"].lower()
    assert all(k in flags for k in ("secure", "httponly", "samesite=strict", "max-age=3600", "path=" + url))
    original = sessions[first.json()["session_id"]]
    assert limits.start_voice(original.voice_budget)
    marker = first.cookies[cookie]
    assert marker not in first.text and original.session_id not in marker
    headers = {"cookie": f"{cookie}={marker}"}
    refreshed = voice_client.post(url, headers=headers, json={"workflow_id": "credit_cards"})
    new = sessions[refreshed.json()["session_id"]]
    assert new.tenant_id != original.tenant_id and new.session_id != original.session_id
    assert new.voice_budget is original.voice_budget and not new.voice_budget.available()
    forged = voice_client.post(url, headers={"cookie": f"{cookie}=unknown"}, json={})
    assert forged.cookies[cookie] not in (marker, "unknown")
    assert sessions[forged.json()["session_id"]].voice_budget.available()
