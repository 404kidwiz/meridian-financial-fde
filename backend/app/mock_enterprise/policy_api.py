"""Validate the whole catalog before publishing a new in-memory policy snapshot."""

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from . import seed
from .context import Context, InternalContext

router = APIRouter()
POLICY_PATH = Path(__file__).with_name("policies.yaml")
FIELDS = {
    "POL-PP-01": {"minimum_cents", "fee_percent"},
    "POL-PO-01": {"minimum_payments", "fee_percent", "rate_type"},
    "POL-PO-02": {"minimum_payments", "fee_percent", "rate_type"},
    "POL-RATE-02": {"increase_bps", "rate_type"},
    "POL-FEE-04": {"fee_cents", "waiver_review"},
    "POL-DIS-01": {"window_days"},
    "POL-ESC-01": set(),
}


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    policy_id: str
    version: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    product: Literal["personal_loans", "credit_cards", "all"]
    effective_from: str = "2026-12-01"
    effective_to: str | None = None
    clause: str = Field(min_length=1, max_length=500)
    rate_type: Literal["variable", "fixed"] | None = None
    minimum_cents: int | None = Field(default=None, gt=0)
    fee_percent: str | None = Field(default=None, pattern=r"^\d{1,2}(\.\d{1,2})?$")
    minimum_payments: int | None = Field(default=None, ge=0)
    increase_bps: int | None = None
    fee_cents: int | None = Field(default=None, ge=0)
    waiver_review: bool | None = None
    window_days: int | None = Field(default=None, gt=0)

    def rendered(self) -> dict:
        today = date.fromisoformat(seed.AS_OF)
        if date.fromisoformat(self.effective_from) > today or (
            self.effective_to and today > date.fromisoformat(self.effective_to)
        ):
            raise ValueError("Inactive rule")
        data = self.model_dump(exclude_none=True)
        data["effective_to"] = self.effective_to
        fields = data.keys() - {
            "policy_id",
            "version",
            "product",
            "effective_from",
            "effective_to",
            "clause",
        }
        if fields != FIELDS[self.policy_id]:
            raise ValueError("Incomplete or conflicting policy fields")
        if self.policy_id == "POL-PP-01" and (
            self.fee_percent != "0.00" or "{minimum}" not in self.clause
        ):
            raise ValueError("Unsupported prepayment terms")
        # Only replace the supported tokens. Never evaluate expressions from a policy.
        tokens = dict(data)
        for name, cents in [("minimum", self.minimum_cents), ("fee", self.fee_cents)]:
            if cents is not None:
                tokens[name] = f"${cents // 100:,}.{cents % 100:02}"
        for name, value in tokens.items():
            data["clause"] = data["clause"].replace("{" + name + "}", str(value))
        if "{" in data["clause"] or "}" in data["clause"]:
            raise ValueError("Unknown placeholder")
        return data


def _load() -> dict:
    entries = TypeAdapter(list[Policy]).validate_python(yaml.safe_load(POLICY_PATH.read_text()))
    rules = {entry.policy_id: entry.rendered() for entry in entries}
    if len(entries) != len(rules) or rules.keys() != FIELDS.keys():
        raise ValueError("Missing or duplicated rule")
    for key, rule in rules.items():
        product = {"POL-DIS-01": "credit_cards", "POL-ESC-01": "all"}.get(key, "personal_loans")
        rate_type = {"POL-PO-01": "variable", "POL-PO-02": "fixed", "POL-RATE-02": "variable"}.get(key)
        if rule["product"] != product or rule.get("rate_type") != rate_type:
            raise ValueError("Wrong product or rate type")
    return rules


_baseline = _load()
_rules = _baseline


def restore() -> None:
    global _rules
    _rules = _baseline


def policy_summary() -> dict:
    rule = _rules["POL-PP-01"]
    return {"version": rule["version"], "clause": rule["clause"]}


def reload_policies() -> dict:
    global _rules
    try:
        candidate = _load()
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        raise HTTPException(422, "Invalid policy catalog. Check the rules, fields and dates.") from exc
    for key, rule in candidate.items():
        if rule != _rules[key] and rule["version"] == _rules[key]["version"]:
            raise HTTPException(422, f"Bump the version of {key} before reloading.")
    _rules = candidate
    return policy_summary()


def select(ctx: Context) -> dict:
    loan = seed.LOANS.get(ctx.account_id, {})
    inputs = {"product": ctx.product, "as_of": seed.AS_OF}
    if loan:
        inputs.update(rate_type=loan["rate_type"], completed_payments=loan["completed_payments"])
    return {
        key: dict(rule, evaluated_inputs=inputs, outcome="applicable")
        for key, rule in _rules.items()
        if rule["product"] in ("all", ctx.product)
        and rule.get("rate_type") in (None, loan.get("rate_type"))
    }


@router.get("/mock/policies/snapshot")
async def policies(ctx: InternalContext):
    return {"policies": select(ctx)}
