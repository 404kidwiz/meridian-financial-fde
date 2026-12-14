"""Exercise policy editing against a temporary copy while both workflows are in use."""

import pytest
from test_e2e_journeys import Journey

from app.mock_enterprise import chaos, policy_api
from app.platform_core import orchestrator
from app.platform_core.state_store import sessions


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))
    path = tmp_path / "policies.yaml"
    path.write_text(policy_api.POLICY_PATH.read_text())
    monkeypatch.setattr(policy_api, "POLICY_PATH", path)
    try:
        yield path
    finally:
        policy_api.restore()


async def test_reload_affects_both_channels_preserves_receipts_and_cards(client, catalog):
    loans = await Journey(client).login()
    cards = await Journey(client).login(workflow="credit_cards")
    receipt_action = (await loans.turn("Request a $500 prepayment to reduce term"))["pending_action"]
    saved = (await loans.approve(receipt_action)).raise_for_status().json()
    old = (await loans.turn("Request a $499 prepayment to reduce payment"))["pending_action"]
    await cards.turn("Review the $489 Apex Cloud Digital charge")
    dispute = (await cards.turn("Dispute this charge"))["pending_action"]

    changed = (
        catalog.read_text()
        .replace("minimum_cents: 25000", "minimum_cents: 50000")
        .replace("2026-12-01", "2026-12-14", 1)
    )
    catalog.write_text(changed)
    updated = (
        (await client.post("/api/policies/reload", headers=loans.headers)).raise_for_status().json()
    )
    assert updated["version"] == "2026-12-14" and "$500.00" in updated["clause"]
    rejected = await loans.approve(old)
    assert rejected.status_code == 409 and rejected.json()["state"] == "superseded"
    assert (await cards.approve(dispute)).raise_for_status().json()["state"] == "requested"
    assert [row["ticket_id"] for row in (await loans.snapshot())["servicing"]["requests"]] == [
        saved["ticket_id"]
    ]
    too_low = await loans.turn("Request a $499 prepayment to reduce term")
    assert "pending_action" not in too_low and too_low["result"]["minimum_cents"] == 50000
    assert updated["clause"] in too_low["delta"]["text"]

    # A synthetic finalized voice tool event exercises the shared execution path without a network model.
    session = sessions[loans.session["session_id"]]
    transcript = "What if I pay $499?"
    voice = await orchestrator.execute(
        session,
        await orchestrator.begin_turn(session),
        transcript,
        channel="voice",
        tool_name="simulate_prepayment",
        arguments={"raw_amount_text": "$499", "currency": "USD"},
    )
    assert any(e["type"] == "delta" and updated["clause"] in e["text"] for e in voice)
    assert not any(e["type"] == "pending_action" for e in voice)
    valid = (await loans.turn("Request a $500 prepayment to reduce term"))["pending_action"]
    assert valid["policy_version"] == updated["version"]
    assert (await loans.approve(valid)).raise_for_status().json()["state"] == "requested"


async def test_operator_required_and_invalid_rule_never_replaces_valid_catalog(client, catalog):
    customer = await Journey(client).login(operator=False)
    assert (await client.post("/api/policies/reload", headers=customer.headers)).status_code == 403
    operator = await Journey(client).login()
    catalog.write_text("not a catalog")
    assert (await client.post("/api/policies/reload", headers=operator.headers)).status_code == 422
    valid = (await operator.turn("Request a $250 prepayment to reduce term"))["pending_action"]
    assert valid["policy_version"] == "2026-12-01"
