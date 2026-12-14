"""Exercise the internal HTTP boundary with an isolated database and no provider keys."""

import asyncio
import hashlib
import json
import sqlite3

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from app import mock_enterprise as mocks
from app.config import settings
from app.mock_enterprise import chaos, db, policy_api, seed

SID = "synthetic-test-session"
OWNER = (seed.TENANT, seed.MARCUS)
LOAN = seed.CUSTOMERS[seed.MARCUS]["loan_id"]
SUBMIT = "/mock/servicing/requests"


def headers(customer=seed.MARCUS, product="loan_id"):
    return {
        "X-Internal-Secret": settings.internal_secret,
        "X-Tenant-Id": seed.TENANT,
        "X-Customer-Id": customer,
        "X-Session-Id": SID,
        "X-Account-Id": seed.CUSTOMERS[customer][product],
    }


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "db_path", str(tmp_path / "isolated.sqlite"))

    # HTTP shape, authorization and transactions still execute. Test actual profiles separately.
    async def immediate(*args):
        pass

    monkeypatch.setattr(chaos, "delay", immediate)
    app = FastAPI()
    app.include_router(mocks.router)
    await mocks.startup()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client
    finally:
        await mocks.shutdown()
        policy_api.restore()
        mocks.set_chaos(SID, "normal")


async def test_scoped_fixtures(client):
    for system in ("crm", "loans", "cards", "policies", "payments", "servicing"):
        url = f"/mock/{system}/snapshot"
        assert (await client.get(url)).status_code == 403
        wrong_owner = headers() | {"X-Customer-Id": seed.ELENA}
        assert (await client.get(url, headers=wrong_owner)).status_code == 403
        wrong_tenant = headers() | {"X-Tenant-Id": "other"}
        assert (await client.get(url, headers=wrong_tenant)).status_code == 403
    assert (await client.get("/mock/cards/snapshot", headers=headers(seed.ELENA))).status_code == 403
    crm = await client.get("/mock/crm/snapshot", headers=headers())
    assert seed.PRIVATE_CRM_NOTES[seed.MARCUS] not in crm.text
    assert crm.json()["escalation_policy"]["policy_id"] == "POL-ESC-01"
    ledger = (await client.get("/mock/payments/snapshot", headers=headers())).json()["payments"]
    assert len(ledger) == 11
    assert ledger[0]["date"] == "2026-11-01" and ledger[0]["amount_cents"] == 78919
    assert [
        (p["payment_id"], p["recovered_on"], p["fee_cents"]) for p in ledger if p["status"] == "failed"
    ] == [("PAY-9118", "2026-10-08", 3500), ("PAY-9041", "2026-08-07", 0)]
    for customer, applicable, missing in [
        (seed.MARCUS, "POL-PO-01", "POL-PO-02"),
        (seed.ELENA, "POL-PO-02", "POL-PO-01"),
    ]:
        rules = (await client.get("/mock/policies/snapshot", headers=headers(customer))).json()[
            "policies"
        ]
        assert rules[applicable]["minimum_payments"] == 6
        assert missing not in rules and "POL-DIS-01" not in rules
    card = headers(product="card_id")
    rules = (await client.get("/mock/policies/snapshot", headers=card)).json()["policies"]
    assert set(rules) == {"POL-DIS-01", "POL-ESC-01"}
    assert (await client.get("/mock/cards/snapshot", headers=card)).json()["transactions"][0][
        "amount_cents"
    ] == 48900


def submission(amount=50000):
    terms = {
        "account_id": LOAN,
        "operation": "request_prepayment",
        "arguments": {"amount_cents": amount, "currency": "USD", "strategy": "reduce_term"},
        "policy_id": "POL-PP-01",
        "policy_version": "2026-12-01",
    }
    digest = hashlib.sha256(
        json.dumps(terms, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return dict(action_id="act_test", idempotency_key="durable", terms_hash=digest, **terms)


async def approve(payload):
    await db.save_action(
        dict(
            tenant_id=seed.TENANT, customer_id=seed.MARCUS, session_id=SID, state="submitting", **payload
        )
    )


async def test_race_restart_conflict_and_reset(client):
    payload = submission()

    async def send(data):
        return await client.post(SUBMIT, headers=headers(), json=data)

    assert (await send(payload)).status_code == 403
    await approve(payload)
    results = await asyncio.gather(*(send(payload) for _ in range(12)))
    assert all(response.is_success for response in results)
    tickets = {response.json()["ticket_id"] for response in results}
    assert len(tickets) == 1
    assert sum(not response.json()["replayed"] for response in results) == 1
    await mocks.shutdown()
    await mocks.startup()
    assert (await send(payload)).json()["ticket_id"] in tickets
    assert (await send(submission(70000))).status_code == 409
    assert (await send(payload | {"arguments": submission(70000)["arguments"]})).status_code == 409
    assert len(await db.audits(*OWNER)) == 1
    assert await db.receipt(seed.TENANT, seed.ELENA, payload["action_id"]) is None
    assert (await client.get("/mock/loans/snapshot", headers=headers())).json()[
        "principal_cents"
    ] == 1802323
    await db.reset(seed.TENANT, seed.ELENA)
    assert await db.receipt(*OWNER, payload["action_id"])
    await db.reset(*OWNER)
    assert await db.audits(*OWNER) == [] and await db.get_action(payload["action_id"]) is None


async def test_audit_failure_rolls_back_and_lost_receipt_is_recoverable(client):
    payload = submission()
    await approve(payload)
    with sqlite3.connect(settings.db_path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        conn.execute("CREATE TRIGGER fail BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT,'test'); END")
        with pytest.raises(sqlite3.IntegrityError):
            await client.post(SUBMIT, headers=headers(), json=payload)
        assert await db.receipt(*OWNER, payload["action_id"]) is None
        conn.execute("DROP TRIGGER fail")
    mocks.set_chaos(SID, "lost_receipt")
    assert (await client.post(SUBMIT, headers=headers(), json=payload)).status_code == 504
    replay = (await client.post(SUBMIT, headers=headers(), json=payload)).json()
    assert replay["replayed"] is True
    assert len(await db.audits(*OWNER)) == 1
    assert replay["ticket_id"] == (await db.receipt(*OWNER, payload["action_id"]))["ticket_id"]


async def test_validated_reload_and_stale_submission(client, tmp_path, monkeypatch):
    payload = submission()
    await approve(payload)
    original = policy_api.POLICY_PATH.read_text()
    path = tmp_path / "edited.yaml"
    monkeypatch.setattr(policy_api, "POLICY_PATH", path)
    changed = original.replace("minimum_cents: 25000", "minimum_cents: 50000")
    for invalid in (
        changed,
        "[]",
        original + original,
        original.replace("minimum_cents: 25000", "minimum_cents: -1"),
    ):
        path.write_text(invalid)
        with pytest.raises(HTTPException) as caught:
            mocks.reload_policies()
        assert caught.value.status_code == 422 and "$250.00" in mocks.policy_summary()["clause"]
    path.write_text(changed.replace("2026-12-01", "2026-12-14", 1))
    assert "$500.00" in mocks.reload_policies()["clause"]
    assert (await client.post(SUBMIT, headers=headers(), json=payload)).status_code == 409
    assert await db.audits(*OWNER) == []


async def test_fault_scope_and_recovery(monkeypatch):
    delays = []

    async def record(seconds):
        delays.append(seconds)

    monkeypatch.setattr(chaos.asyncio, "sleep", record)
    try:
        mocks.set_chaos(SID, "slow_payments")
        await chaos.delay(SID, "payments", 1)
        await chaos.delay("other", "payments", 1)
        assert delays[0] == 1.5 and 0.3 <= delays[1] <= 0.9
        mocks.set_chaos(SID, "payments_unavailable")
        for attempt in (1, 2):
            with pytest.raises(HTTPException) as caught:
                await chaos.delay(SID, "payments", attempt)
            assert caught.value.status_code == 503
        assert delays[-2:] == [0.04, 3]
        mocks.set_chaos(SID, "policy_unavailable")
        with pytest.raises(HTTPException):
            await chaos.delay(SID, "policies", 1)
        await chaos.delay(SID, "crm", 1)
        mocks.set_chaos(SID, "normal")
        await chaos.delay(SID, "policies", 1)
        assert 0.02 <= delays[-1] <= 0.06
    finally:
        mocks.set_chaos(SID, "normal")
