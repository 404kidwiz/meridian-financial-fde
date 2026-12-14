"""Disposable customer changes. The shipped catalog, handlers and thresholds stay intact."""

import pytest
import yaml
from pydantic import ValidationError
from test_e2e_journeys import Journey
from test_workflow_extension import catalog as catalog

from app.mock_enterprise import chaos
from app.platform_core import action_guard, tool_registry, workflow_pack
from app.voice import gemini_live


async def test_pause_waiver_review_preserves_ledger(client, catalog):
    flow = await Journey(client).login()
    prompt = "Check failed payments"
    before = (await flow.turn(prompt))["failed_payments"]
    assert before["waiver_eligible"] is True

    rules = yaml.safe_load(catalog.read_text())
    rule = next(item for item in rules if item["policy_id"] == "POL-FEE-04")
    rule.update(
        waiver_review=False,
        clause="An insufficient-funds ACH return incurs a {fee} fee. Waiver reviews are paused.",
    )
    catalog.write_text(yaml.safe_dump(rules))
    url = "/api/policies/reload"
    assert (await client.post(url, headers=flow.headers)).status_code == 422
    assert (await flow.turn(prompt))["failed_payments"]["waiver_eligible"] is True

    rule["version"] = "2026-12-14-pause"
    catalog.write_text(yaml.safe_dump(rules))
    (await client.post(url, headers=flow.headers)).raise_for_status()
    events = await flow.turn(prompt)
    after = events["failed_payments"]
    assert after["waiver_eligible"] is False
    assert after["payments"] == before["payments"]
    assert after["policies"][0]["version"] == rule["version"]
    assert "$35.00 fee. Waiver reviews are paused." in after["policies"][0]["clause"]
    assert "pending_action" not in events and "request a one-time review" not in events["delta"]["text"]
    # The historical charge still cites the old version. Never rewrite it with today's rule.
    change = (await flow.turn("Explain my payment"))["payment_change"]
    assert change["total_due_cents"] == 83_039
    assert change["missing_fields"] == ["fee_cents"] and "fee_cents" not in change


@pytest.mark.parametrize("amount,step_up", [("749.99", False), ("750.00", False), ("750.01", True)])
async def test_lower_otp_threshold(client, monkeypatch, amount, step_up):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))
    monkeypatch.setattr(action_guard, "OTP_THRESHOLD", 75_000)
    flow = await Journey(client).login()
    events = await flow.turn(f"Request a ${amount} prepayment to reduce term")
    proposal = events["pending_action"]
    assert proposal["requires_otp"] is step_up
    assert (await flow.snapshot())["servicing"]["requests"] == []
    outcome = (await flow.approve(proposal)).raise_for_status().json()
    assert outcome["state"] == ("awaiting_otp" if step_up else "requested")
    assert len((await flow.snapshot())["servicing"]["requests"]) == (0 if step_up else 1)


def test_remaining_installments_pack_contract(monkeypatch):
    """Validate a new read declaration. The actual handler exercise is in docs/INTERVIEW.md."""
    name = "remaining_installments"
    spec = tool_registry.PACKS["personal_loans"].model_dump()
    if name not in tool_registry.PACKS["personal_loans"].tools():
        spec["journeys"].append(
            dict(
                id=name,
                handler=name,
                aliases=["How many installments are left?"],
                description="Return the number of remaining scheduled loan installments.",
                dependencies=["loans"],
                presentation="result",
            )
        )
    monkeypatch.setattr(workflow_pack, "READS", workflow_pack.READS - {name})
    with pytest.raises(ValidationError, match="Unknown or mismatched handler"):
        workflow_pack.WorkflowPack.model_validate(spec)
    monkeypatch.setattr(workflow_pack, "READS", workflow_pack.READS | {name})
    pack = workflow_pack.WorkflowPack.model_validate(spec)
    monkeypatch.setitem(tool_registry.PACKS, "personal_loans", pack)
    assert tool_registry.valid_call("personal_loans", name, {})
    assert not tool_registry.valid_call("personal_loans", name, {"customer_id": "other"})
    for product in ("personal_loans", "credit_cards"):
        text = {t["function"]["name"] for t in tool_registry.declarations(product)}
        voice = gemini_live.config(product, None).tools[0].function_declarations
        assert text == {function.name for function in voice}
        assert (name in text) is (product == "personal_loans")
