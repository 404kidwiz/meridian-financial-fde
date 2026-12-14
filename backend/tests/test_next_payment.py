"""The next installment and total due can differ. Neither is the last settled payment."""

import pytest

from app.domains.loans.tools import next_payment
from app.mock_enterprise import chaos, seed
from app.platform_core.state_store import SessionState
from app.platform_core.tool_registry import declarations, parse, valid_call
from app.voice.gemini_live import config
from test_e2e_journeys import Journey


@pytest.mark.parametrize(
    "customer,question,scheduled,due",
    [
        (seed.MARCUS, "What's my next EMI?", 79539, 83039),
        (seed.ELENA, "When is my next monthly payment due?", 58420, 58420),
    ],
)
async def test_upcoming_payment_uses_bound_loan(client, monkeypatch, customer, question, scheduled, due):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))
    flow = await Journey(client).login(customer)
    events = await flow.turn(question)
    card = events["result"]
    assert card["title"] == "Next payment"
    assert card["scheduled_payment_cents"] == scheduled and card["total_due_cents"] == due
    assert card["sources"] == [f"Loan repayment schedule · as of {seed.AS_OF}"]
    assert "exact due date" in events["delta"]["text"]
    assert "pending_action" not in events
    assert not events["done"]["grounding_warning"]
    previous = await flow.turn("Actually, check my last payment first.")
    assert previous["result"]["title"] == "Last payment"


def test_next_payment_is_read_only_and_loan_only():
    assert valid_call("personal_loans", "next_payment", {})
    assert not valid_call("personal_loans", "next_payment", {"customer_id": seed.ELENA})
    for product in ("personal_loans", "credit_cards"):
        text = {f["function"]["name"] for f in declarations(product)}
        voice = {f.name for f in config(product, None).tools[0].function_declarations}
        assert ("next_payment" in text) == ("next_payment" in voice) == (product == "personal_loans")
    assert next_payment({"loans": None})["calculation"]["missing_fields"]
    session = SessionState()
    assert parse(session, "What's my next payment?")[0] == "next_payment"
    assert parse(session, "Why did my next EMI increase?")[0] == "explain_payment"
    assert parse(session, "What if I pay $2,000 before my next payment?")[0] == "simulate_prepayment"
