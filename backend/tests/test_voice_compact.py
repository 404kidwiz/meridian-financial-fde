"""Voice provider receives only the relevant subset of the verified UI evidence."""

import json
from copy import deepcopy

import pytest

from app.domains.credit_cards.tools import review_charge
from app.domains.loans import tools
from app.mock_enterprise import policy_api, seed
from app.mock_enterprise.context import Context
from app.platform_core.state_store import SessionState
from app.platform_core.telemetry import grounding_warning
from app.voice.compact import compact_result


def snapshots(session):
    account = session.active_account_id
    ctx = Context(session.tenant_id, session.customer_id, session.session_id, account)
    policies = {"policies": policy_api.select(ctx)}
    if account in seed.CARDS:
        return {"cards": seed.CARDS[account], "policies": policies, "servicing": {"requests": []}}
    return {
        "loans": seed.LOANS[account],
        "payments": {"payments": seed.PAYMENTS[account], "good_standing": True, "waiver_used": False},
        "policies": policies,
    }


def payload(*results):
    return {
        "answer": " ".join(r["text"] for r in results),
        "calculations": [r["calculation"] for r in results],
    }


def size(obj):
    return len(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode())


def test_comparison_preserves_both_answers_and_both_options_without_mutating_evidence():
    session = SessionState()
    data = snapshots(session)
    original = payload(
        tools.explain_payment(data), tools.prepayment(session, data, 200000, "both", False)
    )
    before = deepcopy(original)
    result = compact_result(original)
    assert result["answer"] == original["answer"]
    explanation, scenario = result["calculations"]
    spoken = {f["display"]: f["spoken"] for f in explanation["figures"]}
    assert spoken["$6.20"] == "six dollars and twenty cents"
    assert spoken["$35.00"] == "thirty-five dollars"
    assert scenario["amount_cents"] == 200000 and scenario["strategy"] == "both"
    assert scenario["reduce_term"]["interest_saved_cents"] == 40440
    assert scenario["reduce_term"]["months_saved"] == 3
    assert scenario["reduce_payment"]["regular_payment_cents"] > 0
    assert not grounding_warning(result["answer"], result["calculations"])
    assert size(result) < size(original) / 3
    scenario["reduce_term"].clear()
    assert original == before


def test_partial_and_missing_results_retain_uncertainty_without_exposing_ledger():
    data = snapshots(SessionState())
    history = compact_result(payload(tools.failed_payments(data)))
    assert history["calculations"][0]["waiver_eligible"]
    assert "PAY-" not in json.dumps(history)
    del data["payments"]
    partial = compact_result(payload(tools.explain_payment(data)))
    assert "couldn't verify the fee" in partial["calculations"][0]["reason"]
    assert "$35.00" not in json.dumps(partial)
    assert "couldn't verify" in compact_result(payload(tools.last_payment(data)))["answer"]


def test_card_review_preserves_charge_without_transaction_identifiers():
    session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    result = review_charge(session, snapshots(session), 48900, False, "Review $489")
    compact = compact_result(payload(result))
    assert compact["answer"] == result["text"]
    assert compact["calculations"][0]["eligible"]
    assert "TXN-" not in json.dumps(compact)


def test_screen_only_proposal_excludes_identifiers_and_private_fields():
    action = {
        "operation": "request_prepayment",
        "amount_cents": 200000,
        "strategy": "reduce_term",
        "requires_otp": True,
        "state": "proposed",
        "currency": "USD",
        "account_suffix": "8412",
    }
    original = {
        "answer": "Review the $2,000.00 request to reduce the term. Nothing has been submitted.",
        "pending_action": {
            **action,
            "action_id": "private",
            "transaction_id": "private",
            "otp": "123456",
            "account_id": "LN-2025-88412",
            "receipt": {"status": "submitted"},
            "summary": "private",
        },
    }
    assert compact_result(original) == {
        "answer": original["answer"],
        "pending_action": {
            **action,
            "figures": [{"display": "$2,000.00", "spoken": "two thousand dollars"}],
        },
    }


@pytest.mark.parametrize(
    "answer",
    [
        "I can only help with your selected account.",
        "This review has expired. Please request the action again.",
        "Your loan is in US dollars. What amount in USD would you like to use?",
    ],
)
def test_answer_only_preserves_denials_and_clarifications(answer):
    assert compact_result({"answer": answer}) == {"answer": answer}


def test_errors_never_forward_stale_actions_or_private_data():
    stale = {"pending_action": {"operation": "request_dispute"}}
    assert compact_result(stale) == {"error": "Could not verify that information."}
    assert compact_result({**stale, "error": "Session expired."}) == {"error": "Session expired."}
    assert "123456" not in compact_result({"answer": "code 123456"})["answer"]
