import pytest
from pydantic import ValidationError

from app.platform_core.tool_registry import declarations, valid_call
from app.platform_core.workflow_pack import WorkflowPack, load_packs


@pytest.mark.parametrize(
    "field,invalid",
    [
        ("handler", "__import__"),
        ("action", "request_dispute"),
        ("dependencies", ["evil"]),
        ("policies", ["POL-999"]),
        ("calculator", "sum"),
        ("confirmation", None),
        ("step_up_policy", "none"),
    ],
)
def test_bad_pack(field, invalid):
    pack = load_packs()["personal_loans"].model_dump()
    next(j for j in pack["journeys"] if j["id"] == "prepayment")[field] = invalid
    with pytest.raises(ValidationError):
        WorkflowPack.model_validate(pack)


def test_duplicate_and_fallback_presentation():
    pack = load_packs()["credit_cards"].model_dump()
    pack["journeys"][0]["presentation"] = "unknown_ui"
    WorkflowPack.model_validate(pack)
    pack["journeys"].append(pack["journeys"][0])
    with pytest.raises(ValidationError):
        WorkflowPack.model_validate(pack)


def test_tool_schemas_and_model_identity():
    loans = {t["function"]["name"]: t["function"] for t in declarations("personal_loans")}
    cards = {t["function"]["name"]: t["function"] for t in declarations("credit_cards")}
    assert "request_dispute" not in loans and "request_prepayment" not in cards
    for name in ("request_prepayment", "request_dispute", "simulate_prepayment", "review_charge"):
        assert set((loans | cards)[name]["parameters"]["required"]) == {"raw_amount_text", "currency"}
    assert "escalate_to_agent" in loans and "escalate_to_agent" in cards
    args = {"raw_amount_text": "$500", "currency": "USD"}
    assert valid_call("personal_loans", "simulate_prepayment", args)
    assert not valid_call(
        "personal_loans", "simulate_prepayment", {**args, "customer_id": "cust_elena_02"}
    )
    assert not valid_call("personal_loans", "request_prepayment", {"currency": "USD"})
    assert not valid_call("credit_cards", "request_prepayment", args)


def test_duplicate_pack_and_missing_manifest(tmp_path):
    from app.platform_core.workflow_pack import WORKFLOWS

    pack = (WORKFLOWS / "personal_loans.yaml").read_text()
    (tmp_path / "first.yaml").write_text(pack)
    with pytest.raises(ValueError, match="Missing workflow pack"):
        load_packs(tmp_path)
    (tmp_path / "second.yaml").write_text(pack)
    with pytest.raises(ValueError, match="Duplicate workflow"):
        load_packs(tmp_path)


@pytest.mark.parametrize(
    "name,dependencies",
    [
        ("credit_cards", ["loans"]),
        ("personal_loans", ["cards"]),
        ("personal_loans", ["payments", "payments"]),
    ],
)
def test_duplicate_and_cross_product_reads(name, dependencies):
    pack = load_packs()[name].model_dump()
    pack["journeys"][0]["dependencies"] = dependencies
    with pytest.raises(ValidationError):
        WorkflowPack.model_validate(pack)
