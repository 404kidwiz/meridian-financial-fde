"""Project verified evidence for Gemini. Full cards stay on screen and in grounding checks."""

from app.domains.evidence import spoken, usd
from app.platform_core.telemetry import redact


def _fields(record: dict, *names: str) -> dict:
    # Only server-owned scalar terms cross this boundary. Newly added card fields,
    # freeform notes, identifiers, receipts and verification details stay private.
    return {
        name: redact(value) if isinstance(value, str) else value
        for name in names
        if type(value := record.get(name)) in (str, bool, int)
    }


def _calculation(card: dict, answer: str) -> dict:
    summary = _fields(
        card,
        "kind",
        "amount_cents",
        "currency",
        "strategy",
        "projection",
        "eligible",
        "waiver_eligible",
        "completed_payments",
        "required_payments",
        "reason",
    )
    # Only send pronunciations used by the answer, not every underlying balance,
    # schedule row, default policy minimum and intermediate projection.
    pronunciations = [
        _fields(figure, "display", "spoken")
        for figure in card.get("figures", [])
        if figure["display"] in answer
    ]
    if pronunciations:
        summary["figures"] = pronunciations
    if card.get("kind") == "scenario_comparison":
        for choice in ("reduce_term", "reduce_payment"):
            summary[choice] = _fields(
                card[choice], "months_saved", "regular_payment_cents", "interest_saved_cents"
            )
    return summary


def compact_result(result: dict) -> dict:
    """Return a new provider-only payload. A failed lookup cannot revive old terms."""
    if "error" in result:
        return {"error": redact(result["error"])}
    answer = redact(result.get("answer", ""))
    if not answer:
        return {"error": "Could not verify that information."}
    response = {"answer": answer}
    if cards := result.get("calculations"):
        response["calculations"] = [_calculation(card, answer) for card in cards]
    if action := result.get("pending_action"):
        terms = _fields(
            action,
            "operation",
            "state",
            "amount_cents",
            "currency",
            "strategy",
            "merchant",
            "requires_otp",
        )
        suffix = action.get("account_suffix")
        if isinstance(suffix, str) and len(suffix) == 4 and suffix.isdigit():
            terms["account_suffix"] = suffix
        if type(amount := terms.get("amount_cents")) is int:
            terms["figures"] = [{"display": usd(amount), "spoken": spoken(amount)}]
        response["pending_action"] = terms
    return response
