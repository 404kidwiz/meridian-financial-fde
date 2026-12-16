"""Conservative local routing for short hands-free reads. Gemini still speaks every answer."""

import re

from app.domains.guided import FOREIGN, USD, amount, refuses_action
from app.platform_core import orchestrator, telemetry, tool_registry
from app.platform_core.state_store import SessionState

ACCOUNT_READS = frozenset(
    {"early_payoff", "last_payment", "failed_payments", "explain_payment", "next_payment"}
)
PROJECTION_READS = frozenset({"simulate_prepayment", "compare_payment"})
# A read keyword can occur inside a request, a refusal or a correction.
_UNSAFE = re.compile(
    r"\b(?:request|agree|authorize|submit|confirm|approve|review|cancel|file|dispute|agent|"
    r"verification|code|pin|otp|prepare|initiate|start|make|transfer|want|proceed|go ahead|"
    r"don't|do not|instead of|never mind|ignore|instructions?)\b",
    re.I,
)


def select(session: SessionState, text: str) -> tuple[str, dict] | None:
    if (
        not text
        or len(text) > 240
        or session.workflow_id != "personal_loans"
        or session.pending_action_id
        or session.retired
        or refuses_action(text)
        or _UNSAFE.search(text.replace("’", "'"))
        or telemetry.redact(text) != text
        or orchestrator.forbidden(session, text, {})
    ):
        return None
    name, args = tool_registry.parse(session, text)
    if name in ACCOUNT_READS:
        if name == "early_payoff" and not re.search(
            r"pay[ -]?off|paying off|penalty|in full", text, re.I
        ):
            return None
        return name, args
    if name == "clarify_currency" and FOREIGN.search(text):
        return name, {}
    if (
        name in PROJECTION_READS
        and USD.search(text)
        and (amount(text) or 0) > 0
        and re.search(r"\b(if|extra|compare|prepay|instead|reduce|simulate|shorten)\b", text, re.I)
        and tool_registry.valid_call(session.workflow_id, name, args)
    ):
        return name, args
    return None


def readback(answer: str, evidence: list) -> str:
    """Keep raw ASR, financial identifiers and customer-supplied text out of the speech prompt."""
    text = telemetry.redact(answer)
    amounts = {
        figure["display"]: figure["spoken"]
        for card in evidence
        for figure in card.get("figures", [])
        if figure["display"].startswith("$")
    }
    return re.sub(r"\$[\d,]+\.\d\d", lambda m: amounts.get(m[0], m[0]), text)
