"""Single pack-driven entrypoint for guided text, OpenRouter and Gemini Live."""

import asyncio
import re
from decimal import InvalidOperation

from app.domains.credit_cards.tools import review_charge
from app.domains.evidence import card, result, rule, terms, unavailable
from app.domains.guided import (
    AMOUNT_TOOLS,
    FOREIGN,
    STRATEGY_TOOLS,
    USD,
    amount,
    asks_about_increase,
    denied,
    parse as guided_parse,
    strategy,
)
from app.domains.loans import tools as loans
from app.platform_core import connector_runtime, voice_reads
from app.platform_core.workflow_pack import load_packs

PACKS = load_packs()
CHOICES = ["both", "reduce_term", "reduce_payment"]
ACTIONS = {"request_prepayment", "request_dispute", "escalate_to_agent"}
CLARIFY = "Your loan is in US dollars. What amount in USD should I use?"


def parse(session, message: str) -> tuple[str, dict]:
    """Match the scripted utterances first, then exact, pack-defined read aliases."""
    name, args = guided_parse(session, message)
    if name == "help":
        for j in PACKS[session.workflow_id].journeys:
            if j.handler in ACTIONS or j.handler in AMOUNT_TOOLS:
                continue
            if any(alias.casefold() == message.strip().casefold() for alias in j.aliases):
                return j.handler, {}
    return name, args


def declarations(workflow_id: str) -> list[dict]:
    result = []
    for name, journey in PACKS[workflow_id].tools().items():
        description = journey.description
        properties = {}
        required = []
        if name in AMOUNT_TOOLS:
            properties = {
                "raw_amount_text": {
                    "type": "string",
                    "description": "Exact spoken amount including currency. Empty string if referring to an earlier selection.",
                },
                "currency": {
                    "type": "string",
                    "description": "Currency as ISO code. Never convert. Use USD if omitted on a USD account.",
                },
            }
            required = list(properties)
        if name in STRATEGY_TOOLS:
            properties["strategy"] = {"type": "string", "enum": list(CHOICES)}
        if name == "request_prepayment":
            description = (
                "Prepare a prepayment for review only on an explicit request with the chosen strategy."
            )
        if name == "request_dispute":
            description = (
                "Prepare a dispute for review only on an explicit request about a selected charge."
            )
        params = {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
        result.append(
            {
                "type": "function",
                "function": {"name": name, "description": description, "parameters": params},
            }
        )
    return result


def valid_call(workflow_id: str, name: str, arguments: dict) -> bool:
    if not isinstance(arguments, dict) or workflow_id not in PACKS or not isinstance(name, str):
        return False
    if name not in PACKS[workflow_id].tools():
        return False
    if name not in AMOUNT_TOOLS:
        return not arguments
    keys = {"currency", "raw_amount_text"}
    if not keys <= arguments.keys() <= keys | ({"strategy"} if name in STRATEGY_TOOLS else set()):
        return False
    return (
        isinstance(arguments["currency"], str)
        and 0 < len(arguments["currency"]) <= 16
        and isinstance(arguments["raw_amount_text"], str)
        and len(arguments["raw_amount_text"]) <= 2000
        and arguments.get("strategy", "both") in CHOICES
    )


def _status(data):
    if data.get("servicing") is None:
        return unavailable("service request status")
    requests = data["servicing"]["requests"]
    if not requests:
        return {"text": "No submitted requests appear on this account."}
    rows = [{"label": r["ticket_id"], "value": r["status"].capitalize()} for r in requests]
    return result(
        f"Your latest request {rows[0]['label']} is listed as {rows[0]['value']}.",
        card("result", "Request status", ["Service operations"], rows=rows),
    )


def _escalate(session, data):
    policy = rule(data, "POL-ESC-01")
    if not policy:
        return unavailable("the contact policy")
    topic = {"simulate_prepayment": "prepayment options", "review_charge": "a posted charge"}.get(
        (session.last_scenario or {}).get("intent"),
        "loan servicing" if session.workflow_id == "personal_loans" else "card servicing",
    )
    return {
        "text": "Review the request for a servicing agent to follow up.",
        "proposal": terms(
            session, "escalate_to_agent", policy, summary=f"Customer requested help with {topic}."
        ),
    }


def _clarify(session):
    return {
        "text": CLARIFY if session.workflow_id == "personal_loans" else CLARIFY.replace("loan", "card"),
        "currency": "awaiting_usd",
        "supersede": True,
    }


def _help(session):
    options = (
        "explain your payment, compare prepayments, check payment history or review early payoff"
        if session.workflow_id == "personal_loans"
        else "review a charge, prepare a dispute or check its status"
    )
    return {"text": f"I can {options}. Choose a guided question to get started."}


async def handle(session, name: str, arguments: dict, message: str) -> dict:
    response = await _dispatch(session, name, arguments, message)
    # A rejected change must not leave the preceding terms actionable, even
    # when the change failed before the calculator or connector was reached.
    if (name in AMOUNT_TOOLS or response.get("supersede")) and not response.get("last_scenario"):
        response.update(last_scenario=None, supersede=True)
    if re.search(r"\bemi\b", message, re.IGNORECASE) and "monthly payment" in response["text"]:
        response["text"] = response["text"].replace("monthly payment", "monthly payment (EMI)", 1)
    journey = PACKS[session.workflow_id].tools().get(name)
    known = {
        "result",
        "payment_change",
        "scenario_comparison",
        "failed_payments",
        "eligibility",
        "transaction_review",
    }
    if journey and journey.presentation not in known and (evidence := response.get("calculation")):
        evidence["kind"] = "result"
        if not evidence.get("rows"):
            evidence["rows"] = [{"label": "Details", "value": response["text"]}]
    return response


async def _dispatch(session, name: str, arguments: dict, message: str) -> dict:
    if denied(session, message) or name == "denied":
        return {"text": "I can only help with your selected account."}
    if FOREIGN.search(message) or name == "clarify_currency":
        clarification = _clarify(session)
        if session.workflow_id == "personal_loans":
            clarification["currency_strategy"] = strategy(message.lower())
            if asks_about_increase(message):
                # Only read the existing bill. Never send the foreign amount to a
                # projection or carry a proposal through the clarification.
                bill = await _journey(session, "explain_payment", message)
                clarification["text"] = bill["text"] + " " + clarification["text"]
                return {**bill, **clarification}
        return clarification
    if name == "clarify_foreclosure":
        return {"text": "Do you mean paying off your loan early or a lender taking possession?"}
    if not valid_call(session.workflow_id, name, arguments):
        return _help(session)
    if name in AMOUNT_TOOLS and not message.strip():
        return _clarify(session)
    guided, _ = parse(session, message)
    if name in ACTIONS | {"review_request"} and guided != name:
        return {"text": "Please specify the request you want to prepare. Nothing has been submitted."}
    if name == "review_request":
        if not session.pending_action_id:
            return {"text": "What would you like me to prepare for review?"}
        return {"text": "Please review the request on screen.", "review": True}
    value = choice = None
    if name in AMOUNT_TOOLS:
        raw = arguments["raw_amount_text"]
        is_card = session.workflow_id == "credit_cards"
        value = amount(message, card=is_card)
        if (
            arguments["currency"].upper() != "USD"
            or FOREIGN.search(raw)
            or amount(raw, card=is_card) != value
            or (session.currency == "awaiting_usd" and not USD.search(message))
        ):
            return _clarify(session)
        if value is not None and value <= 0:
            if is_card and re.search(r"\b\d{1,2}[/-]\d{1,2}\b", message):
                return {
                    "text": "Please write the date as December 5 or YYYY-MM-DD, or select the charge in Activity & requests.",
                    "supersede": True,
                }
            return {
                "text": "Please give one positive USD amount with at most two decimal places.",
                "supersede": True,
            }
    if name in STRATEGY_TOOLS:
        if re.search(
            r"mid[- ]?cycle|daily interest|accru|tomorrow|next month|on (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",
            message,
            re.IGNORECASE,
        ):
            return {
                "text": "I can only model an immediate extra payment before the next monthly installment. An agent can help with other dates.",
                "supersede": True,
            }
        previous = session.last_scenario or {}
        if previous.get("intent") != "simulate_prepayment":
            previous = {}
        if value is None and not previous.get("amount_cents"):
            return {"text": "How much extra principal would you like to use in USD?"}
        value = value if value is not None else previous["amount_cents"]
        clarified = (
            session.currency_strategy
            if session.currency == "awaiting_usd" and name not in ACTIONS
            else None
        )
        choice = (
            strategy(message.lower().replace("_", " "))
            or clarified
            or previous.get("strategy")
            or "both"
        )
        # A model default cannot overwrite the customer's explicit choice
        # while they are only correcting the currency on a read-only estimate.
        if not clarified and arguments.get("strategy", choice) != choice:
            return {
                "text": "Which strategy do you want, reduce term or reduce payment?",
                "supersede": True,
            }
    return await _journey(session, name, message, value, choice)


async def _journey(session, name, message, value=None, choice=None):
    journey = PACKS[session.workflow_id].tools()[name]
    fetch = connector_runtime.fetch if name in ACTIONS else voice_reads.fetch
    history = voice_reads.review_history(session) if name == "review_charge" else None
    deps = [dep for dep in journey.dependencies if not history or dep != "servicing"]
    reads = await asyncio.gather(*(fetch(session, dep) for dep in deps))
    data = dict(zip(deps, reads, strict=True))
    if history and "servicing" in journey.dependencies:
        # Check the version after all other awaits, even if policy was unusually slow.
        data["servicing"] = await history.consume_history()
    if data.get("policies"):
        supplied = data["policies"].get("policies")
        if not isinstance(supplied, dict):
            return unavailable("the applicable policy")
        data["policies"] = {"policies": {k: supplied[k] for k in journey.policies if k in supplied}}
    for account in ("loans", "cards"):
        if data.get(account) and data[account].get("account_id") != session.active_account_id:
            return unavailable("your selected account")
    try:
        if name == "escalate_to_agent":
            return _escalate(session, data)
        if name == "request_status":
            return _status(data)
        if name == "early_payoff":
            return loans.early_payoff(data, options="option" in message.lower())
        if name in {"review_charge", "request_dispute"}:
            return review_charge(session, data, value, name == "request_dispute", message)
        if name in STRATEGY_TOOLS:
            projection = loans.prepayment(session, data, value, choice, name == "request_prepayment")
            if name != "compare_payment":
                return projection
            explanation = loans.explain_payment(data)
            if projection.get("calculation"):
                projection["additional_calculations"] = [projection["calculation"]]
            projection["calculation"] = explanation["calculation"]
            projection["text"] = explanation["text"] + " " + projection["text"]
            return projection
        handlers = {
            "explain_payment": loans.explain_payment,
            "next_payment": loans.next_payment,
            "last_payment": loans.last_payment,
            "failed_payments": loans.failed_payments,
        }
        return handlers[name](data)
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return unavailable("the required account details")
