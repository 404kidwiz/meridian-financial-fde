"""Validate the packaged, data-only service manifests at startup."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

WORKFLOWS = Path(__file__).resolve().parents[3] / "workflows"
RULES = {"POL-RATE-02", "POL-FEE-04", "POL-PO-01", "POL-PO-02", "POL-PP-01", "POL-DIS-01", "POL-ESC-01"}
READS = {
    "explain_payment",
    "compare_payment",
    "simulate_prepayment",
    "next_payment",
    "last_payment",
    "failed_payments",
    "early_payoff",
    "review_charge",
    "request_status",
    "escalate_to_agent",
    "review_request",
    "clarify_currency",
}
ACTIONS = {
    "simulate_prepayment": "request_prepayment",
    "review_charge": "request_dispute",
    "escalate_to_agent": "escalate_to_agent",
}


class Journey(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern="^[a-z_]+$")
    handler: str
    aliases: list[str] = Field(min_length=1)
    description: str = Field(min_length=1)
    dependencies: list[Literal["loans", "payments", "cards", "policies", "crm", "servicing"]]
    policies: list[str] = Field(default_factory=list)
    presentation: str = Field(min_length=1)
    calculator: Literal["simulate_prepayment"] | None = None
    action: str | None = None
    confirmation: Literal["required"] | None = None
    step_up_policy: Literal["financial_action", "none"] | None = None

    @model_validator(mode="after")
    def validate_references(self):
        if self.handler not in READS or self.action != ACTIONS.get(self.handler):
            raise ValueError("Unknown or mismatched handler")
        if set(self.policies) - RULES:
            raise ValueError("Unknown policy reference")
        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("Duplicate dependency")
        if self.action:
            step_up = "none" if self.action == "escalate_to_agent" else "financial_action"
            if self.confirmation != "required" or self.step_up_policy != step_up:
                raise ValueError("Missing action controls")
        return self


class WorkflowPack(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    workflow_id: Literal["personal_loans", "credit_cards"]
    name: str
    journeys: list[Journey] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        names = set()
        ids = set()
        for journey in self.journeys:
            tools = {journey.handler, journey.action} - {None}
            if journey.id in ids or names.intersection(tools):
                raise ValueError("Duplicate journey or tool")
            if self.workflow_id == "credit_cards" and {"loans", "payments"}.intersection(
                journey.dependencies
            ):
                raise ValueError("Loan dependency in card workflow")
            if self.workflow_id == "personal_loans" and "cards" in journey.dependencies:
                raise ValueError("Card dependency in loan workflow")
            ids.add(journey.id)
            names.update(tools)
        return self

    def tools(self) -> dict[str, Journey]:
        return {name: j for j in self.journeys for name in (j.handler, j.action) if name}


def load_packs(directory: Path = WORKFLOWS) -> dict[str, WorkflowPack]:
    packs = {}
    for path in sorted(directory.glob("*.yaml")):
        pack = WorkflowPack.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if pack.workflow_id in packs:
            raise ValueError("Duplicate workflow")
        packs[pack.workflow_id] = pack
    if set(packs) != {"personal_loans", "credit_cards"}:
        raise ValueError("Missing workflow pack")
    return packs
