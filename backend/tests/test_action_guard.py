"""Exercise the real FastAPI approval routes, SQLite and loopback service handlers."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.auth.jwt_guard import issue
from app.mock_enterprise import chaos, db
from app.platform_core import action_guard as guard
from app.platform_core import connector_runtime, orchestrator, telemetry
from app.platform_core.state_store import SessionState, sessions
from app.voice.session_controller import Call
from app.voice.transport import Browser
from google.genai.types import LiveServerMessage


def _headers(session):
    return {"Authorization": f"Bearer {issue(session)}"}


def _terms(session, amount=100_000):
    return {
        "operation": "request_prepayment",
        "account_id": session.active_account_id,
        "policy_id": "POL-PP-01",
        "policy_version": "2026-12-01",
        "amount_cents": amount,
        "currency": "USD",
        "strategy": "reduce_term",
    }


async def _prepare(session, amount=100_000, terms=None):
    async with session.lock:
        session.revision += 1
        action = await guard.prepare(session, terms or _terms(session, amount))
    assert "idempotency_key" not in action and "account_id" not in action
    return f"/api/actions/{action['action_id']}", {
        "session_id": session.session_id,
        "expected_revision": action["revision"],
    }


async def _confirm(client, url, body, *, approved=True):
    return await client.post(f"{url}/confirm", json={**body, "approved": approved})


def _verification(body, inbox, *, wrong=False):
    code = inbox["demo_code"]
    if wrong:
        code = f"{(int(code) + 1) % 1_000_000:06d}"
    return {**body, "challenge_id": inbox["challenge_id"], "otp_code": code}


@pytest.fixture
async def approval(client, monkeypatch):
    session = SessionState()
    guard.reset_limits(session)
    monkeypatch.setitem(sessions, session.session_id, session)
    monkeypatch.setattr(chaos, "PROFILES", {key: (0, 0, 0) for key in chaos.PROFILES})
    client.headers.update(_headers(session))
    yield session, client
    guard.reset_limits(session)


@pytest.mark.parametrize("channel", ["voice", "text"])
async def test_refusal_invalidates_existing_review_even_if_model_proposes_action(approval, channel):
    session, client = approval
    url, body = await _prepare(session)
    turn = await orchestrator.begin_turn(session)
    events = await orchestrator.execute(
        session,
        turn,
        "Don't make a $1,000 extra payment to reduce term",
        channel=channel,
        tool_name="request_prepayment",
        arguments={"currency": "USD", "raw_amount_text": "$1,000", "strategy": "reduce_term"},
    )
    assert not any(e["type"] == "pending_action" for e in events)
    assert not session.pending_action_id
    response = await _confirm(client, url, body)
    assert response.status_code == 409 and response.json()["state"] == "superseded"
    assert not await db.audits(session.tenant_id, session.customer_id)


async def test_spoken_no_without_a_tool_retires_review_only_after_final_input(approval):
    session, client = approval
    url, body = await _prepare(session)
    call = Call(session, Browser(None, session))
    call.ready = True
    try:
        for text, finished in (("No", False), (", thanks.", True)):
            await call.message(
                LiveServerMessage(
                    server_content={"input_transcription": {"text": text, "finished": finished}}
                )
            )
            assert bool(session.pending_action_id) is not finished
        assert (await _confirm(client, url, body)).status_code == 409
    finally:
        await call.close()


async def test_boundary_concurrency_and_prior_session_receipt(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session)
    assert guard.pending(session)["requires_otp"] is False
    first, second = await asyncio.gather(*(_confirm(client, url, body) for _ in range(2)))
    assert [first.status_code, second.status_code] == [200, 200]
    assert first.json()["receipt"] == second.json()["receipt"]
    assert sorted([first.json()["replayed"], second.json()["replayed"]]) == [False, True]
    assert (await _confirm(client, url, body)).json()["replayed"]
    assert (await _confirm(client, url, body, approved=False)).status_code == 409
    assert len((await connector_runtime.fetch(session, "servicing"))["requests"]) == 1
    assert len(await db.audits(session.tenant_id, session.customer_id)) == 1

    replacement = SessionState()
    monkeypatch.setitem(sessions, replacement.session_id, replacement)
    client.headers.update(_headers(replacement))
    assert (await client.get(url)).json()["receipt"] == first.json()["receipt"]
    assert (
        await _confirm(client, url, {**body, "session_id": replacement.session_id})
    ).status_code == 404


async def test_otp_recovery_wrong_code_and_single_use(approval, monkeypatch):
    from app.voice import session_controller

    notify = AsyncMock()
    monkeypatch.setattr(session_controller, "push_context_delta", notify)
    session, client = approval
    url, body = await _prepare(session, 100_001)
    assert guard.pending(session)["requires_otp"]
    first = await _confirm(client, url, body)
    assert first.headers["cache-control"] == "no-store"
    inbox = first.json()
    assert inbox["state"] == "awaiting_otp" and len(inbox["demo_code"]) == 6
    status = (await client.get(url)).json()
    assert "demo_code" not in status and "challenge_id" not in status
    assert "demo_code" not in guard.pending(session)
    assert "demo_code" not in (await db.get_action(inbox["action_id"]))
    assert "demo_code" not in str(telemetry.records)

    invalid = _verification(body, inbox, wrong=True)
    wrong = await client.post(f"{url}/verify", json=invalid)
    assert wrong.status_code == 400 and wrong.json()["attempts_remaining"] == 2
    recovered = (await _confirm(client, url, body)).json()
    assert recovered == {**inbox, "attempts_remaining": 2}
    correct = _verification(body, recovered)
    assert (
        await client.post(f"{url}/verify", json={**correct, "challenge_id": "another"})
    ).status_code == 409
    first, second = await asyncio.gather(*(client.post(f"{url}/verify", json=correct) for _ in range(2)))
    assert first.json()["state"] == "requested" and first.json()["receipt"] == second.json()["receipt"]
    assert sorted([first.json()["replayed"], second.json()["replayed"]]) == [False, True]
    assert (await client.post(f"{url}/verify", json=invalid)).status_code == 409
    assert [call.args[1] for call in notify.await_args_list] == [
        {"state": "awaiting_otp", "operation": "request_prepayment"},
        {
            "state": "requested",
            "operation": "request_prepayment",
            "ticket_id": first.json()["ticket_id"],
        },
    ]
    assert len(await db.audits(session.tenant_id, session.customer_id)) == 1


async def test_expiry_decline_and_attempts_survive_reissue(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session, 200_000)
    inbox = (await _confirm(client, url, body)).json()
    await client.post(f"{url}/verify", json=_verification(body, inbox, wrong=True))
    now = guard._now()
    monkeypatch.setattr(guard, "_now", lambda: now + guard.CHALLENGE_TTL)
    expired = await client.post(f"{url}/verify", json=_verification(body, inbox))
    assert expired.status_code == 410 and expired.json()["reason"] == "expired"

    url, body = await _prepare(session, 200_000)
    inbox = (await _confirm(client, url, body)).json()
    assert inbox["attempts_remaining"] == 2
    assert (await _confirm(client, url, body, approved=False)).json()["state"] == "declined"
    assert (await client.post(f"{url}/verify", json=_verification(body, inbox))).status_code == 409

    url, body = await _prepare(session, 200_000)
    inbox = (await _confirm(client, url, body)).json()
    for left in (1, 0):
        wrong = await client.post(f"{url}/verify", json=_verification(body, inbox, wrong=True))
        assert wrong.json()["attempts_remaining"] == left
    assert wrong.status_code == 410 and wrong.json()["reason"] == "locked"
    assert 179 <= wrong.json()["retry_after_seconds"] <= 180
    assert (await client.get(url)).json()["retry_after_seconds"] == wrong.json()["retry_after_seconds"]
    url, body = await _prepare(session, 200_000)
    assert (await _confirm(client, url, body)).status_code == 410
    assert not await db.audits(session.tenant_id, session.customer_id)
    monkeypatch.setattr(guard, "_now", lambda: now + timedelta(minutes=10))
    url, body = await _prepare(session, 200_000)
    assert (await _confirm(client, url, body)).json()["attempts_remaining"] == 3


async def test_no_approval_bypass_or_cross_session_access(approval, monkeypatch):
    session, client = approval
    terms = _terms(session)
    del terms["strategy"]
    with pytest.raises(ValidationError):
        await _prepare(session, terms=terms)
    url, body = await _prepare(session, 500_000)
    assert (await _confirm(client, url, {**body, "amount_cents": 100})).status_code == 422
    assert (await _confirm(client, url, body, approved="true")).status_code == 422
    assert (await _confirm(client, url, {**body, "expected_revision": 0})).status_code == 409
    assert (await _confirm(client, url, {**body, "session_id": "invalid"})).status_code == 403
    assert (
        await client.post(f"{url}/verify", json={**body, "challenge_id": "fake", "otp_code": "000000"})
    ).status_code == 409
    for other in (
        SessionState(),
        SessionState(customer_id="cust_elena_02"),
        SessionState(tenant_id="other"),
    ):
        monkeypatch.setitem(sessions, other.session_id, other)
        client.headers.update(_headers(other))
        assert (await client.get(url)).status_code == 404
        assert (await _confirm(client, url, {**body, "session_id": other.session_id})).status_code == 404
    client.headers.update(_headers(session))
    await _prepare(session, 200_000)
    stale = await _confirm(client, url, body)
    assert stale.status_code == 409 and stale.json()["state"] == "superseded"
    assert not await db.audits(session.tenant_id, session.customer_id)


async def test_policy_outage_and_change_before_verification(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session, 200_000)
    chaos.set_chaos(session.session_id, "policy_unavailable")
    assert (await _confirm(client, url, body)).status_code == 503
    chaos.set_chaos(session.session_id, "normal")
    inbox = (await _confirm(client, url, body)).json()
    fetch = connector_runtime.fetch

    async def updated(session, system):
        data = await fetch(session, system)
        if system == "policies":
            data["policies"]["POL-PP-01"]["version"] = "v2"
        return data

    monkeypatch.setattr(connector_runtime, "fetch", updated)
    stale = await client.post(f"{url}/verify", json=_verification(body, inbox))
    assert stale.status_code == 409 and stale.json()["reason"] == "policy_changed"
    assert not await db.audits(session.tenant_id, session.customer_id)


async def test_lost_receipt_is_pollable(approval):
    session, client = approval
    url, body = await _prepare(session)
    chaos.set_chaos(session.session_id, "lost_receipt")
    assert (await _confirm(client, url, body)).status_code == 504
    receipt = (await client.get(url)).json()
    assert receipt["state"] == "requested"
    assert (await _confirm(client, url, body)).json()["receipt"] == receipt["receipt"]
    assert len(await db.audits(session.tenant_id, session.customer_id)) == 1


async def test_cancelled_browser_waiter_does_not_abandon_claimed_write(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session)
    entered, release = asyncio.Event(), asyncio.Event()
    submit = connector_runtime.submit

    async def delayed(session, payload):
        assert not session.lock.locked()
        entered.set()
        await release.wait()
        return await submit(session, payload)

    monkeypatch.setattr(connector_runtime, "submit", delayed)
    waiter = asyncio.create_task(_confirm(client, url, body))
    await asyncio.wait_for(entered.wait(), 2)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert (await client.get(url)).json()["state"] == "submitting"
    await _prepare(session, 200_000)
    release.set()
    replay = await _confirm(client, url, body)
    assert replay.json()["state"] == "requested" and replay.json()["replayed"]
    assert guard.pending(session)["amount_cents"] == 200_000
    assert len(await db.audits(session.tenant_id, session.customer_id)) == 1


async def test_signed_terms_and_expiry(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session)
    row = await db.get_action(session.pending_action_id)
    row["arguments"]["strategy"] = "reduce_payment"
    await db.save_action(row)
    assert (await _confirm(client, url, body)).status_code == 409
    url, body = await _prepare(session)
    now = guard._now()
    monkeypatch.setattr(guard, "_now", lambda: now + guard.REVIEW_TTL)
    assert (await _confirm(client, url, body)).status_code == 410
    assert guard.pending(session) is None
    assert not await db.audits(session.tenant_id, session.customer_id)


async def test_new_amount_while_approval_reads_are_pending(approval, monkeypatch):
    session, client = approval
    url, body = await _prepare(session)
    entered, release = asyncio.Event(), asyncio.Event()
    fetch = connector_runtime.fetch

    async def stalled(session, system):
        assert not session.lock.locked()
        entered.set()
        await release.wait()
        return await fetch(session, system)

    monkeypatch.setattr(connector_runtime, "fetch", stalled)
    approval_task = asyncio.create_task(_confirm(client, url, body))
    await asyncio.wait_for(entered.wait(), 2)
    await _prepare(session, 200_000)
    release.set()
    response = await approval_task
    assert response.status_code == 409 and response.json()["state"] == "superseded"
    assert not await db.audits(session.tenant_id, session.customer_id)


async def test_charge_identity_and_agent_fallback(approval):
    session, client = approval
    session.workflow_id, session.active_account_id = "credit_cards", "CC-4519"
    client.headers.update(_headers(session))
    terms = {
        "operation": "request_dispute",
        "account_id": session.active_account_id,
        "policy_id": "POL-DIS-01",
        "policy_version": "2026-12-01",
        "amount_cents": 48_900,
        "currency": "USD",
        "transaction_id": "TXN-CC-7721",
        "merchant": "Wrong merchant",
    }
    url, body = await _prepare(session, terms=terms)
    assert (await _confirm(client, url, body)).json()["reason"] == "transaction_changed"
    terms["merchant"] = "Apex Cloud Digital"
    url, body = await _prepare(session, terms=terms)
    assert (await _confirm(client, url, body)).json()["state"] == "requested"

    chaos.set_chaos(session.session_id, "policy_unavailable")
    url, body = await _prepare(
        session,
        terms={
            "operation": "escalate_to_agent",
            "account_id": session.active_account_id,
            "policy_id": "POL-ESC-01",
            "policy_version": "2026-12-01",
            "summary": "Customer requested help with a posted charge.",
        },
    )
    result = (await _confirm(client, url, body)).json()
    assert result["state"] == "requested"
    assert "currency" not in result and "amount_cents" not in result


async def test_preview_receipts_are_private_across_visits_but_survive_product_switch(
    client, monkeypatch
):
    from app.config import settings

    monkeypatch.setattr(settings, "allow_operator", False)
    monkeypatch.setattr(settings, "preview_limits", True)

    async def visit(previous=None, workflow="personal_loans"):
        response = await client.post(
            "/api/auth/session",
            headers=_headers(previous) if previous else {},
            json={"workflow_id": workflow, "operator": True},
        )
        assert response.status_code == 200 and not response.json()["operator"]
        return sessions[response.json()["session_id"]]

    async def requests(session):
        snapshot = await client.get(
            "/api/account/snapshot?workflow_id=personal_loans", headers=_headers(session)
        )
        return snapshot.json()["servicing"]["requests"]

    owner, visitor = await visit(), await visit()
    assert owner.tenant_id != visitor.tenant_id
    url, body = await _prepare(owner)
    receipt = await client.post(
        url + "/confirm", headers=_headers(owner), json={**body, "approved": True}
    )
    assert receipt.json()["state"] == "requested"
    assert not await requests(visitor)
    assert (await client.get(url, headers=_headers(visitor))).status_code == 404
    for _ in range(3):
        guard._attempts(owner, failed=True)
    cards = await visit(owner, "credit_cards")
    returned = await visit(cards)
    assert returned.tenant_id == owner.tenant_id
    assert guard._attempts(returned) == 0
    assert guard._attempts(visitor) == 3
    assert [row["ticket_id"] for row in await requests(returned)] == [receipt.json()["ticket_id"]]
    assert (await client.get(url, headers=_headers(returned))).status_code == 200
    guard.reset_limits(returned)
