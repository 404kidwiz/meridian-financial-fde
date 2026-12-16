"""Customer-facing HTTP through the real ASGI app, including the internal connectors."""

import asyncio
import json
from uuid import uuid4

import pytest

from app.mock_enterprise import chaos, seed


@pytest.fixture(autouse=True)
def fast_mocks(monkeypatch):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))


class Journey:
    def __init__(self, client):
        self.client = client
        self.headers = {}

    async def login(self, customer=seed.MARCUS, workflow="personal_loans", operator=True):
        response = await self.client.post(
            "/api/auth/session",
            headers=self.headers,
            json={"customer_id": customer, "workflow_id": workflow, "operator": operator},
        )
        self.session = response.raise_for_status().json()
        self.headers = {"Authorization": "Bearer " + self.session["token"]}
        assert self.session["capabilities"] == {"text": "Guided", "voice": "Unavailable"}
        return self

    async def send(self, message):
        body = {
            "session_id": self.session["session_id"],
            "workflow_id": self.session["workflow_id"],
            "client_turn_id": uuid4().hex,
            "message": message,
        }
        response = await self.client.post("/api/chat/turn", json=body, headers=self.headers)
        return [
            json.loads(row[5:])
            for row in response.raise_for_status().text.splitlines()
            if row.startswith("data:")
        ]

    async def turn(self, message):
        events = await self.send(message)
        assert events[-1]["type"] == "done" and events[-1]["trace_id"]
        assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
        assert all(e["turn_id"] == events[-1]["turn_id"] and e["type"] != "error" for e in events)
        return {e.get("kind", e["type"]): e for e in events}

    async def approve(self, action):
        return await self.client.post(
            f"/api/actions/{action['action_id']}/confirm",
            headers=self.headers,
            json={
                "session_id": self.session["session_id"],
                "expected_revision": action["revision"],
                "approved": True,
            },
        )

    async def snapshot(self):
        result = await self.client.get(
            "/api/account/snapshot",
            headers=self.headers,
            params={"workflow_id": self.session["workflow_id"]},
        )
        return result.raise_for_status().json()


async def test_mixed_currency_explains_verified_bill_and_retires_previous_request(client):
    flow = await Journey(client).login()
    old = (await flow.turn("Request a $5,000 prepayment to reduce payment"))["pending_action"]
    reply = await flow.turn(
        "My EMI increased this month. Why? And if I make a ₹50,000 prepayment today, "
        "how much interest would I save?"
    )
    assert reply["payment_change"]["rate_change_cents"] == 620
    assert reply["payment_change"]["fee_cents"] == 3500
    assert "USD" in reply["delta"]["text"] and "EMI" in reply["delta"]["text"]
    assert "scenario_comparison" not in reply and "pending_action" not in reply
    assert (await flow.approve(old)).is_error
    assert "scenario_comparison" not in await flow.turn("What if 2000?")
    corrected = (await flow.turn("What if $2,000?"))["scenario_comparison"]
    assert corrected["strategy"] == "both" and corrected["amount_cents"] == 200000
    assert (await flow.snapshot())["servicing"]["requests"] == []


async def test_currency_retry_retains_only_the_requested_strategy(client):
    flow = await Journey(client).login()
    for prompt in ("₹20,000 extra, would that reduce my tenure?", "What if 2000?"):
        reply = await flow.turn(prompt)
        assert "USD" in reply["delta"]["text"]
        assert "scenario_comparison" not in reply and "pending_action" not in reply
    corrected = await flow.turn("Two thousand US dollars instead")
    assert corrected["scenario_comparison"]["strategy"] == "reduce_term"
    assert corrected["scenario_comparison"]["reduce_term"]["interest_saved_cents"] == 40440
    assert "pending_action" not in corrected


async def test_explain_compare_and_submit_once(client):
    flow = await Journey(client).login()
    comparison = await flow.turn("Why did my EMI increase and what if I pay $5,000?")
    assert "pending_action" not in comparison
    change = comparison["payment_change"]
    assert [change[k] for k in ("rate_change_cents", "fee_cents", "total_due_cents")] == [
        620,
        3500,
        83039,
    ]
    assert "PAY-9118" in str(change["sources"])
    assert comparison["scenario_comparison"]["reduce_term"]["interest_saved_cents"] == 90890
    updated = await flow.turn("What if $2,000 instead?")
    assert updated["scenario_comparison"]["amount_cents"] == 200000
    assert updated["scenario_comparison"]["reduce_payment"]["regular_payment_cents"] == 70713
    assert (await flow.snapshot())["servicing"]["requests"] == []
    proposal = (await flow.turn("Request a $2,000 prepayment to reduce term"))["pending_action"]
    assert proposal["strategy"] == "reduce_term" and proposal["requires_otp"]
    inbox = (await flow.approve(proposal)).raise_for_status().json()
    assert inbox["state"] == "awaiting_otp"
    verified = await client.post(
        f"/api/actions/{proposal['action_id']}/verify",
        headers=flow.headers,
        json={
            "session_id": flow.session["session_id"],
            "expected_revision": proposal["revision"],
            "challenge_id": inbox["challenge_id"],
            "otp_code": inbox["demo_code"],
        },
    )
    receipt = verified.raise_for_status().json()
    assert receipt["state"] == "requested"
    snapshot = await flow.snapshot()
    assert snapshot["account"]["principal_cents"] == 1802323
    assert [r["ticket_id"] for r in snapshot["servicing"]["requests"]] == [receipt["ticket_id"]]


async def test_interrupt_then_investigate_payments(client, monkeypatch):
    flow = await Journey(client).login()
    started, release = asyncio.Event(), asyncio.Event()

    async def hold_first(session, system, attempt):
        if system == "payments" and not started.is_set():
            started.set()
            await release.wait()

    monkeypatch.setattr(chaos, "delay", hold_first)
    first = asyncio.create_task(flow.send("Why did my payment increase?"))
    try:
        await asyncio.wait_for(started.wait(), 2)
        last = (await flow.turn("Actually, check my last payment first."))["result"]
    finally:
        release.set()
    assert all(e["type"] == "status" for e in await first)
    assert (last["date"], last["amount_cents"]) == ("2026-11-01", 78919)
    failures = (await flow.turn("Show failed payments in the last six months."))["failed_payments"]
    assert failures["waiver_eligible"] is True
    assert {p["payment_id"]: (p["recovered_on"], p["fee_cents"]) for p in failures["payments"]} == {
        "PAY-9118": ("2026-10-08", 3500),
        "PAY-9041": ("2026-08-07", 0),
    }


async def test_payoff_both_customers(client):
    flow = await Journey(client).login()
    marcus = (await flow.turn("Am I eligible for foreclosure without a penalty?"))["eligibility"]
    assert marcus["eligible"] and marcus["policies"][0]["policy_id"] == "POL-PO-01"
    await flow.login(seed.ELENA)
    for prompt in ("Am I eligible for early payoff?", "What are my options?"):
        elena = (await flow.turn(prompt))["eligibility"]
        assert not elena["eligible"] and elena["policies"][0]["policy_id"] == "POL-PO-02"
        assert (elena["completed_payments"], elena["required_payments"], elena["fee_percent"]) == (
            4,
            6,
            "3.00",
        )
        assert "3.00%" in elena["after"] and "3.00%" not in elena["today"]


async def test_card_switch_review_dispute_status(client):
    flow = await Journey(client).login()
    await flow.login(workflow="credit_cards")
    review = (await flow.turn("Review the $489 Apex Cloud Digital charge"))["transaction_review"]
    assert review["transaction_id"] == "TXN-CC-7721" and review["eligible"]
    action = (await flow.turn("Dispute this charge"))["pending_action"]
    assert action["amount_cents"] == 48900 and not action["requires_otp"]
    receipt = (await flow.approve(action)).raise_for_status().json()
    assert receipt["state"] == "requested"
    status = (await flow.turn("Check my request status"))["result"]
    assert status["rows"] == [{"label": receipt["ticket_id"], "value": "Requested"}]
    await flow.login()
    assert not (await flow.snapshot())["servicing"]["requests"]
    await flow.login(workflow="credit_cards")
    stored = await client.get(f"/api/actions/{action['action_id']}", headers=flow.headers)
    assert stored.raise_for_status().json()["ticket_id"] == receipt["ticket_id"]


@pytest.mark.parametrize("workflow", ["personal_loans", "credit_cards"])
async def test_policy_outage_escalation_has_one_crm_entry(client, workflow):
    flow = await Journey(client).login(workflow=workflow)
    (
        await client.post(
            "/api/chaos/config", headers=flow.headers, json={"preset": "policy_unavailable"}
        )
    ).raise_for_status()
    action = (await flow.turn("Ask for an agent"))["pending_action"]
    assert "amount_cents" not in action and "currency" not in action
    receipt = (await flow.approve(action)).raise_for_status().json()
    assert (await flow.approve(action)).json()["replayed"]
    history = (await flow.snapshot())["crm"]["interaction_history"]
    assert len(history) == 1 and history[0]["ticket_id"] == receipt["ticket_id"]
    assert history[0]["summary"] == action["summary"]


@pytest.mark.parametrize(
    "customer,count,due",
    [(seed.PRIYA, 0, 40193), (seed.JONAH, 5, 32318), (seed.NADIA, 6, 57773), (seed.THEO, 11, 20000)],
)
async def test_fixed_account_boundaries(client, customer, count, due):
    from app.domains.loans.calculators import scheduled_payment, schedule
    from app.platform_core.telemetry import redact

    flow = await Journey(client).login(customer)
    snapshot = await flow.snapshot()
    a = snapshot["account"]
    total = count + a["remaining_months"]
    assert a["completed_payments"] == count
    assert a["scheduled_cents"] == scheduled_payment(
        a["principal_cents"], a["apr"], a["remaining_months"]
    )
    rows = schedule(a["original_cents"], a["apr"], total, a["scheduled_cents"])
    assert a["principal_cents"] == (rows[count - 1].balance_cents if count else a["original_cents"])
    assert (
        sum(
            p["status"] == "settled" or bool(p["recovered_on"]) for p in snapshot["payments"]["payments"]
        )
        == count
    )
    assert (await flow.turn("What's my next payment?"))["result"]["total_due_cents"] == due
    early = (await flow.turn("Check early payoff"))["eligibility"]
    assert early["eligible"] == (count >= 6)
    assert early["fee_percent"] == "3.00"
    for profile in flow.session["profiles"]:
        assert redact(profile["name"]) == "[private]"
        if profile["id"] != customer:
            denied = await flow.turn(f"What is {profile['name']}'s next payment?")
            assert "selected account" in denied["delta"]["text"] and "result" not in denied
    assert (
        await client.post(
            "/api/auth/session", json={"customer_id": customer, "workflow_id": "credit_cards"}
        )
    ).status_code == 403
    failed = await flow.turn("Show failed payments")
    ledger = failed["failed_payments"]
    assert not ledger["waiver_eligible"]
    if customer == seed.PRIYA:
        assert (
            not ledger["payments"]
            and "No settled payment" in (await flow.turn("My last payment"))["delta"]["text"]
        )
    elif customer == seed.JONAH:
        assert "0 of 1" in failed["delta"]["text"] and not ledger["payments"][0]["recovered_on"]
    elif customer == seed.NADIA:
        assert (
            "already been used" in failed["delta"]["text"] and ledger["payments"][0]["fee_cents"] == 3500
        )
        assert (await flow.turn("Explain my payment"))["result"]["total_due_cents"] == due
    else:
        assert "too low" in (await flow.turn("What are my options?"))["delta"]["text"]
        for amount in ("100", "200", "250"):
            reply = await flow.turn(f"Request a \u0024{amount} prepayment to reduce term")
            assert "pending_action" not in reply and "minimum" in reply["delta"]["text"]


@pytest.mark.parametrize(
    "amount,status,eligible",
    [
        ("72.50", "pending", False),
        ("84", "reversed", False),
        ("129", "posted", True),
        ("164", "posted", False),
    ],
)
async def test_dispute_status_and_window(client, amount, status, eligible):
    flow = await Journey(client).login(workflow="credit_cards")
    old = (await flow.turn("Dispute the $489 charge"))["pending_action"]
    evidence = (await flow.turn(f"Review the \u0024{amount} charge"))["transaction_review"]
    assert evidence["status"] == status and evidence["eligible"] is eligible
    assert (await flow.approve(old)).is_error
    reply = await flow.turn("Dispute this charge")
    assert ("pending_action" in reply) is eligible
    if eligible:
        assert reply["pending_action"]["amount_cents"] == 12900


async def test_duplicate_card_amount_requires_selection_and_retires_previous(client):
    flow = await Journey(client).login(workflow="credit_cards")
    old = (await flow.turn("Dispute the $489 charge"))["pending_action"]
    ambiguous = await flow.turn("Dispute the $27.50 charge")
    assert "Juniper Books or Northline Cafe" in ambiguous["delta"]["text"]
    assert "pending_action" not in ambiguous
    assert (await flow.approve(old)).is_error
    assert "pending_action" not in await flow.turn("Dispute this charge")
    for merchant in ("Juniper Books", "Northline Cafe"):
        selected = await flow.turn(f"Review the $27.50 {merchant} charge")
        assert selected["transaction_review"]["merchant"] == merchant
        action = (await flow.turn("Dispute this charge"))["pending_action"]
        assert (
            action["merchant"] == merchant
            and action["transaction_id"] == selected["transaction_review"]["transaction_id"]
        )
    assert "pending_action" not in await flow.turn("Dispute the $489 Juniper Books charge")


@pytest.mark.parametrize(
    "message",
    [
        "Dispute a different charge",
        "I need help with another charge",
        "I meant another purchase",
        "A different merchant",
        "Dispute the bookstore charge",
        "Dispute the $489 bookstore charge",
        "Dispute the $489 Apex Hardware charge",
        "Dispute the $489 Apex Cloud Digital Plus charge",
        "Dispute the $489 charge from Open",
        "Dispute the $489 charge at Check",
        "Dispute the $489 Help charge",
        "Dispute the $489 charge by Look Up",
        "Dispute the $489 charge from Apex Cloud",
        "Dispute the $489 charge from Apex Cloud Digital Help",
        "Dispute a different $489 charge",
        "Dispute TXN-CC-7721 and TXN-CC-7719",
    ],
)
async def test_changed_or_unknown_merchant_clears_dispute(client, message):
    flow = await Journey(client).login(workflow="credit_cards")
    old = (await flow.turn("Dispute the $489 charge"))["pending_action"]
    reply = await flow.turn(message)
    assert "pending_action" not in reply and "transaction_review" not in reply
    assert "Activity & requests" in reply["delta"]["text"]
    assert (await flow.approve(old)).is_error
    assert "pending_action" not in await flow.turn("Dispute this charge")
    fresh = await flow.turn("Please dispute the Juniper Books charge for $27.50")
    assert fresh["pending_action"]["merchant"] == "Juniper Books"


async def test_card_brand_references_and_duplicate_disputes(client):
    flow = await Journey(client).login(workflow="credit_cards")
    review = await flow.turn("Review the $129 charge on my Apex Rewards Visa")
    assert review["transaction_review"]["merchant"] == "Orchard Supply"
    assert "pending_action" not in await flow.turn("Dispute my Apex Rewards Visa charge")
    assert "pending_action" not in await flow.turn("Dispute TXN-CC-9999")
    assert "pending_action" not in await flow.turn("Dispute TXN-CC-7721 for $129")
    assert "pending_action" not in await flow.turn("Dispute TXN-CC-7719 Northline Cafe")
    assert "selected account" in (await flow.turn("Review CC-4519"))["delta"]["text"]
    assert "transaction_review" not in await flow.turn("Review the $27.50 charge")
    assert (await flow.turn("Northline Cafe"))["transaction_review"]["transaction_id"] == "TXN-CC-7718"
    action = (await flow.turn("Dispute TXN-CC-7718"))["pending_action"]
    receipt = (await flow.approve(action)).raise_for_status().json()
    repeat = await flow.turn("Dispute the $27.50 Northline Cafe charge")
    assert receipt["ticket_id"] in repeat["delta"]["text"]
    assert not repeat["transaction_review"]["eligible"] and "pending_action" not in repeat
    assert (await flow.turn("Dispute TXN-CC-7719"))["pending_action"]["merchant"] == "Juniper Books"


@pytest.mark.parametrize(
    "amount",
    [
        "2000 JPY",
        "CHF 2000",
        "CNY2000",
        "2000 KRW",
        "₩2000",
        "2000 yuan",
        "AED2000",
        "BRL 2000",
        "2000 TRY",
    ],
)
async def test_foreign_request_retires_usd_draft(client, amount):
    flow = await Journey(client).login()
    draft = (await flow.turn("Request a $2000 prepayment to reduce term"))["pending_action"]
    result = await flow.turn(f"Request a {amount} prepayment to reduce term")
    assert "USD" in result["delta"]["text"]
    assert "pending_action" not in result and "scenario_comparison" not in result
    assert (await flow.approve(draft)).is_error


@pytest.mark.parametrize(
    "phrase",
    [
        "Dispute the $489 charge on my card",
        "Dispute the four hundred and eighty-nine dollar charge",
        "I'd like to dispute the $489 charge",
    ],
)
async def test_natural_dispute_and_selection_change(client, phrase):
    flow = await Journey(client).login(workflow="credit_cards")
    for read in (
        "Review the posted $489 charge",
        "Should I dispute the $489 charge?",
        "How do I dispute the $489 charge?",
        "What if I dispute the $489 charge?",
        "I need help with the $489 purchase.",
        "Can you help me dispute the $489 purchase?",
        "Review the $489 posted charge.",
    ):
        assert (await flow.turn(read))["transaction_review"]["merchant"] == "Apex Cloud Digital"
    action = (await flow.turn(phrase))["pending_action"]
    assert action["transaction_id"] == "TXN-CC-7721"
    await flow.turn("Something else")
    assert (await flow.approve(action)).is_error
    assert "pending_action" not in await flow.turn("Dispute this charge")


async def test_charge_date_and_merchant_must_match_same_transaction(client):
    flow = await Journey(client).login(workflow="credit_cards")
    selection = await flow.turn("Review the $27.50 purchase on Dec 5")
    assert selection["transaction_review"]["merchant"] == "Northline Cafe"
    draft = (await flow.turn("Dispute this charge"))["pending_action"]
    assert draft["transaction_id"] == "TXN-CC-7718"
    mismatch = await flow.turn("Dispute the $27.50 Juniper Books charge on December 5, 2026")
    assert "pending_action" not in mismatch and "transaction_review" not in mismatch
    assert (await flow.approve(draft)).is_error
    assert "pending_action" not in await flow.turn("Dispute this charge")
    unclear = await flow.turn("Dispute the $27.50 purchase on 12/5")
    assert "YYYY-MM-DD" in unclear["delta"]["text"] and "pending_action" not in unclear
    for message in (
        "Dispute the $489 charge on 2025-12-08",
        "Dispute the $489 charge on February 30",
        "Dispute the $489 charge on December 8 and December 7",
        "Dispute the charge from December 8",
    ):
        reply = await flow.turn(message)
        assert "pending_action" not in reply and "transaction_review" not in reply
    selected = await flow.turn("Dispute the $27.50 charge on 2026-12-07")
    assert selected["pending_action"]["transaction_id"] == "TXN-CC-7719"
    for merchant in ("Northline Café", "North Line Cafe", "North Line Café"):
        selected = await flow.turn(f"Review my {merchant} purchase")
        assert selected["transaction_review"]["transaction_id"] == "TXN-CC-7718"


@pytest.mark.parametrize("invalid", ["12/5", "Review the -$27 charge"])
async def test_rejected_card_selector_forgets_previous_purchase(client, invalid):
    flow = await Journey(client).login(workflow="credit_cards")
    assert "transaction_review" in await flow.turn("Review the $489 charge")
    assert "pending_action" not in await flow.turn(invalid)
    state = await client.get("/api/sessions/" + flow.session["session_id"], headers=flow.headers)
    assert state.raise_for_status().json()["last_scenario"] is None
    assert "pending_action" not in await flow.turn("Dispute it")
