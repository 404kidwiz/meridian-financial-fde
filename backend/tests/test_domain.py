from pathlib import Path

import pytest
import yaml

from app.domains.evidence import spoken
from app.domains.guided import amount, refuses_action
from app.domains.loans.tools import early_payoff
from app.mock_enterprise import policy_api, seed
from app.mock_enterprise.context import Context
from app.platform_core import connector_runtime
from app.platform_core.state_store import SessionState
from app.platform_core.tool_registry import handle, parse


@pytest.fixture
def mock_reads(monkeypatch):
    missing = set()

    async def fetch(session, system):
        if system in missing:
            return None
        account = session.active_account_id
        ctx = Context(session.tenant_id, session.customer_id, session.session_id, account)
        if system == "policies":
            return {"policies": policy_api.select(ctx)}
        if system == "loans":
            return {"account_id": account, **seed.LOANS[account]}
        if system == "cards":
            return {"account_id": account, **seed.CARDS[account]}
        if system == "payments":
            return {"payments": seed.PAYMENTS[account], "good_standing": True, "waiver_used": False}
        if system == "servicing":
            return {"requests": []}
        if system == "crm":
            return {"escalation_policy": policy_api.select(ctx)["POL-ESC-01"]}
        raise AssertionError(system)

    monkeypatch.setattr(connector_runtime, "fetch", fetch)
    return missing


async def ask(s, message):
    name, args = parse(s, message)
    return await handle(s, name, args, message)


@pytest.mark.parametrize(
    "case", yaml.safe_load((Path(__file__).parent / "fixtures/conversations.yaml").read_text())
)
async def test_guided_read_only(case, mock_reads):
    s = SessionState()
    message = case["message"]
    name, args = parse(s, message)
    assert name == case["tool"]
    response = await handle(s, name, args, message)
    assert "proposal" not in response
    cards = [response["calculation"]] if response.get("calculation") else []
    cards.extend(response.get("additional_calculations", []))
    assert [c["kind"] for c in cards] == case["cards"]
    if "amount_cents" in case:
        assert response["last_scenario"]["amount_cents"] == case["amount_cents"]


async def test_context_strategy_and_injected_model_decision(mock_reads):
    s = SessionState()
    response = await ask(s, "Why did my EMI increase and what if I pay $5,000?")
    explanation = response["calculation"]
    assert explanation["rate_change_cents"] == 620 and explanation["fee_cents"] == 3500
    assert explanation["total_due_cents"] == 83039 and explanation["change_cents"] == 4120
    assert any("PAY-9118" in source for source in explanation["sources"])
    s.last_scenario = response["last_scenario"]
    response = await ask(s, "What if $2,000 instead?")
    assert response["last_scenario"]["strategy"] == "both"
    s.last_scenario = response["last_scenario"]
    assert "proposal" not in await ask(s, "Request a prepayment")
    assert "proposal" not in await handle(
        s,
        "request_prepayment",
        {"raw_amount_text": "", "currency": "USD", "strategy": "reduce_term"},
        "Request a prepayment",
    )
    proposal = (await ask(s, "Request a prepayment to reduce term"))["proposal"]
    assert proposal["strategy"] == "reduce_term" and proposal["amount_cents"] == 200000
    s.last_scenario["strategy"] = "reduce_payment"
    assert (await ask(s, "What if $700 instead?"))["last_scenario"]["strategy"] == "reduce_payment"


@pytest.mark.parametrize(
    "message",
    [
        "I meant ₹50,000",
        "one lakh",
        "twenty thousand rupees",
        "INR 2500",
        "what if $550?",
        "",
        "what if $5,000 and $600?",
    ],
)
async def test_mismatched_or_missing_transcript_is_not_authority(message):
    response = await handle(
        SessionState(), "simulate_prepayment", {"raw_amount_text": "$5,000", "currency": "USD"}, message
    )
    assert response["currency"] == "awaiting_usd"
    assert not response.get("calculation") and not response.get("proposal")


async def test_confirm_currency_and_invalid_amounts(mock_reads):
    s = SessionState(currency="awaiting_usd")
    assert (await ask(s, "What if 5000?"))["currency"] == "awaiting_usd"
    assert (await ask(s, "What if 5000 USD?"))["currency"] == "USD"
    s.currency = "USD"
    for value in ["-50", "0", "1.234", "250.00 and $500"]:
        r = await ask(s, "What if $" + value + "?")
        assert "calculation" not in r
    assert "minimum_cents" in (await ask(s, "What if $249.99?"))["calculation"]
    assert (await ask(s, "What if $250?"))["calculation"]["kind"] == "scenario_comparison"
    assert "payoff" in (await ask(s, "What if $18,023.23?"))["text"]
    assert "calculation" not in await ask(s, "What if I pay $500 mid-cycle?")


async def test_ledger_and_partial(mock_reads):
    s = SessionState()
    assert (await ask(s, "Check my last payment"))["calculation"]["date"] == "2026-11-01"
    failures = (await ask(s, "Show failed payments"))["calculation"]
    assert [(p["recovered_on"], p["fee_cents"]) for p in failures["payments"]] == [
        ("2026-10-08", 3500),
        ("2026-08-07", 0),
    ]
    assert failures["waiver_eligible"]
    mock_reads.add("payments")
    partial = (await ask(s, "Explain my payment"))["calculation"]
    assert partial["rate_change_cents"] == 620 and partial["missing_fields"] == ["fee_cents"]
    assert "fee_cents" not in partial
    mock_reads.add("policies")
    assert "proposal" not in await ask(s, "Request a $500 prepayment to reduce payment")
    assert (await ask(s, "Escalate to an agent"))["proposal"]["operation"] == "escalate_to_agent"


@pytest.mark.parametrize(
    "customer,count,expected,fee",
    [
        (seed.ELENA, 4, False, "3.00"),
        (seed.ELENA, 5, False, "3.00"),
        (seed.ELENA, 6, True, "3.00"),
        (seed.MARCUS, 6, True, "0.00"),
        (seed.MARCUS, 11, True, "0.00"),
    ],
)
def test_six_payment_boundary(customer, count, expected, fee):
    account = seed.CUSTOMERS[customer]["loan_id"]
    ctx = Context(seed.TENANT, customer, "session", account)
    rules = policy_api.select(ctx)
    data = {
        "loans": {**seed.LOANS[account], "completed_payments": count},
        "policies": {"policies": rules},
    }
    eligibility = early_payoff(data)["calculation"]
    assert eligibility["eligible"] is expected
    assert eligibility["fee_percent"] == fee
    assert "payoff" in eligibility["after"]
    selected = eligibility["policies"][0]
    selected["effective_to"] = "2026-12-13"
    assert early_payoff(data)["calculation"]["missing_fields"]


async def test_dispute_scope(mock_reads):
    s = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    assert "proposal" not in await ask(s, "Dispute this charge")
    review = await ask(s, "Review the $489 Apex Cloud Digital charge")
    assert review["calculation"]["transaction_id"] == "TXN-CC-7721"
    assert "proposal" not in review
    s.last_scenario = review["last_scenario"]
    assert "proposal" not in await ask(s, "Can I dispute this?")
    assert "proposal" not in await ask(s, "Dispute $999")
    assert (await ask(s, "Dispute this charge"))["proposal"]["amount_cents"] == 48900
    mock_reads.add("policies")
    assert "proposal" not in await ask(s, "Dispute this charge")


def test_spoken():
    assert amount("two thousand dollars") == 200000
    assert spoken(79539) == "seven hundred ninety-five dollars and thirty-nine cents"


@pytest.mark.parametrize(
    "message",
    [
        "What if $1 instead?",
        "What if $18,023.23 instead?",
        "What if $80,000?",
        "What if -$500?",
        "What if $200 tomorrow?",
        "I meant ₹20,000",
        "What if $600.002?",
        "What if $600 or $500?",
        "What if $0?",
    ],
)
async def test_invalid_amount_cannot_reuse_older_scenario(message, mock_reads):
    s = SessionState()
    s.last_scenario = (await ask(s, "Request a $2,000 prepayment to reduce term"))["last_scenario"]
    s.pending_action_id = "pending"
    blocked = await ask(s, message)
    assert blocked["supersede"] and blocked["last_scenario"] is None
    assert "proposal" not in blocked
    s.last_scenario = blocked["last_scenario"]
    assert "proposal" not in await ask(s, "Request a prepayment to reduce term")


@pytest.mark.parametrize("dependency", ["policies", "loans"])
async def test_unverified_amount_clears_context(dependency, mock_reads):
    s = SessionState()
    s.last_scenario = (await ask(s, "Request a $2,000 prepayment to reduce term"))["last_scenario"]
    mock_reads.add(dependency)
    blocked = await ask(s, "What if $500 instead?")
    assert blocked["supersede"] and blocked["last_scenario"] is None
    assert blocked["calculation"]["missing_fields"]


async def test_assignment_prompts(mock_reads):
    s = SessionState()
    change = await ask(s, "Why was my previous EMI different from my current one?")
    assert change["calculation"]["kind"] == "payment_change"
    assert change["text"].count("(EMI)") == 1
    options = await ask(s, "Based on my current loan and applicable terms, what are my options?")
    assert options["calculation"]["eligible"]
    assert [p["policy_id"] for p in options["calculation"]["policies"]] == ["POL-PO-01", "POL-PP-01"]
    assert "proposal" not in options


async def test_explicit_strategy_after_request(mock_reads):
    s = SessionState()
    s.last_scenario = (await ask(s, "What if $2,000?"))["last_scenario"]
    assert "proposal" not in await ask(s, "Reduce term")
    prompt = await ask(s, "Request it")
    assert "proposal" not in prompt
    s.last_scenario = prompt["last_scenario"]
    assert (await ask(s, "Reduce payment"))["proposal"]["strategy"] == "reduce_payment"


@pytest.mark.parametrize(
    "message",
    [
        "How can I request a $500 prepayment to reduce term?",
        "Can an agent review my case?",
        "What would happen if I make a $500 extra payment?",
        "Should I request a $500 prepayment?",
        "Do not request a $500 prepayment",
        "Why did my payment increase?",
    ],
)
async def test_inquiry_is_not_action(message, mock_reads):
    assert "proposal" not in await ask(SessionState(), message)


@pytest.mark.parametrize(
    "message, tool",
    [
        ("Don't make a $2,000 extra payment to reduce term", "request_prepayment"),
        ("I don't want you to make a $2,000 extra payment to reduce term", "request_prepayment"),
        ("I don’t want to dispute the $489 charge", "request_dispute"),
        ("Please do not open a dispute for the $489 charge", "request_dispute"),
        ("Don't connect me to an agent", "escalate_to_agent"),
        ("I don't want an agent", "escalate_to_agent"),
    ],
)
async def test_explicit_refusal_blocks_guided_and_provider_actions(message, tool, mock_reads):
    session = SessionState()
    if tool == "request_dispute":
        session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    assert refuses_action(message)
    assert parse(session, message)[0] == "help"
    assert "proposal" not in await ask(session, message)
    args = {} if tool == "escalate_to_agent" else {"raw_amount_text": message, "currency": "USD"}
    assert "proposal" not in await handle(session, tool, args, message)


@pytest.mark.parametrize(
    "currency", ["Canadian dollars", "Australian dollars", "New Zealand dollars", "pesos", "MXN"]
)
async def test_non_us_dollar_phrases_never_create_a_usd_proposal(currency, mock_reads):
    message = f"I want to prepay $1,500 {currency} to reduce term"
    result = await ask(SessionState(), message)
    assert result["currency"] == "awaiting_usd"
    assert "proposal" not in result and "calculation" not in result


@pytest.mark.parametrize("message", ["Are there any penalties?", "What is the prepayment penalty?"])
async def test_penalty_question_reads_early_payoff_policy(message, mock_reads):
    result = await ask(SessionState(), message)
    assert result["calculation"]["kind"] == "eligibility"
    assert "no early payoff penalty" in result["text"]
    mock_reads.add("policies")
    result = await ask(SessionState(), message)
    assert result["calculation"]["missing_fields"] and "no early payoff penalty" not in result["text"]


def test_late_penalty_is_not_a_payoff_question():
    assert parse(SessionState(), "Is there a penalty for a late payment?")[0] != "early_payoff"


async def test_unknown_presentation_renders_rows(monkeypatch, mock_reads):
    from app.platform_core.tool_registry import PACKS
    from app.platform_core.workflow_pack import WorkflowPack

    s = SessionState()
    data = PACKS[s.workflow_id].model_dump()
    journey = next(j for j in data["journeys"] if j["handler"] == "early_payoff")
    journey["presentation"] = "new_eligibility_panel"
    journey["aliases"] = ["My custom policy prompt"]
    monkeypatch.setitem(PACKS, s.workflow_id, WorkflowPack.model_validate(data))
    out = await ask(s, "My custom policy prompt")
    assert out["calculation"]["kind"] == "result"
    assert out["calculation"]["rows"] and out["calculation"]["sources"]


async def test_reading_dispute_interest_and_no_ledger(mock_reads):
    s = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    interest = await ask(s, "Show my posted interest")
    assert interest["calculation"]["interest_cents"] == 9142
    assert "not recalculated" in interest["text"]
    mock_reads.add("cards")
    missing = await ask(s, "Dispute the $489 charge")
    assert "proposal" not in missing and missing["calculation"]["missing_fields"]


async def test_inquiry_never_promoted_by_model(mock_reads):
    s = SessionState()
    inquiry = await handle(
        s,
        "request_prepayment",
        {"raw_amount_text": "$500", "currency": "USD", "strategy": "reduce_term"},
        "What if I pay $500 to reduce term?",
    )
    assert "proposal" not in inquiry
    assert "proposal" not in await handle(s, "escalate_to_agent", {}, "What is an agent?")
    s.pending_action_id = "pending"
    assert (await ask(s, "Yes, do it."))["review"] is True


async def test_negated_reads_idiomatic_word_amounts_and_zero_apr_floor(mock_reads):
    from app.domains.guided import amount
    from app.domains.loans.calculators import scheduled_payment

    assert amount("What if I pay a thousand dollars extra?") == 100000
    assert amount("What if I pay twenty five hundred dollars extra?") == 250000
    assert amount("fifteen hundred") == 150000
    assert amount("two thousand five thousand") == -1
    assert scheduled_payment(5, "0.00", 12) == 1

    loan_session = SessionState()
    assert not refuses_action("I don't understand why my EMI went up")
    assert (await ask(loan_session, "I don't understand why my EMI went up"))["calculation"][
        "kind"
    ] == "payment_change"
    assert (await ask(loan_session, "Never mind, check my last payment"))["calculation"][
        "kind"
    ] == "result"
    assert "proposal" not in await ask(loan_session, "Don't submit a prepayment")

    card_session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    for phrase in (
        "I don't recognize the $489 Apex Cloud Digital charge",
        "I never authorized the $489 charge",
    ):
        assert not refuses_action(phrase)
        res = await ask(card_session, phrase)
        assert res["calculation"]["kind"] == "transaction_review" and "proposal" not in res


async def test_partial_ledger_and_rule_outages(mock_reads):
    s = SessionState()
    mock_reads.add("policies")
    incomplete = await ask(s, "Show failed payments")
    assert incomplete["calculation"]["missing_fields"] == ["waiver_eligible"]
    assert len(incomplete["calculation"]["payments"]) == 2
    assert (await ask(s, "Explain my payment"))["calculation"]["missing_fields"] == [
        "rate_change_cents",
        "fee_cents",
    ]
    mock_reads.update(["payments", "loans", "crm", "servicing"])
    for question in [
        "Check my last payment",
        "Show failed payments",
        "Explain my payment",
        "What are my options?",
        "Ask for an agent",
        "Check my request status",
    ]:
        response = await ask(s, question)
        assert response["calculation"]["missing_fields"]
        assert "proposal" not in response


async def test_payment_outage_preserves_independently_verified_terms(mock_reads):
    mock_reads.add("payments")
    response = await ask(SessionState(), "Show failed payments in the last six months")
    assert "payments" in response["calculation"]["reason"].lower()
    assert len(response["calculation"]["missing_fields"]) == 3
    (terms,) = response["additional_calculations"]
    assert terms["scheduled_payment_cents"] == 79539 and terms["apr"] == "9.25"
    assert "fee_cents" not in terms and "PAY-9118" not in str(response)
