"""Shared display and speech evidence, generated exclusively from verified values."""

from decimal import Decimal

AS_OF = "2026-12-14"
SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
TENS = ["zero", "ten", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(n: int) -> str:
    if n < 0:
        return "minus " + words(-n)
    if n < 20:
        return SMALL[n]
    if n < 100:
        return TENS[n // 10] + ("-" + words(n % 10) if n % 10 else "")
    for scale, unit in ((1000000, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= scale:
            count, rest = divmod(n, scale)
            return f"{words(count)} {unit}" + (" " + words(rest) if rest else "")
    raise ValueError("Number out of range")


def usd(cents: int) -> str:
    return f"${Decimal(cents) / 100:,.2f}"


def spoken(cents: int) -> str:
    whole, fraction = divmod(abs(cents), 100)
    dollars = "dollar" if whole == 1 else "dollars"
    pennies = "cent" if fraction == 1 else "cents"
    return (
        ("minus " if cents < 0 else "")
        + f"{words(whole)} {dollars}"
        + (f" and {words(fraction)} {pennies}" if fraction else "")
    )


def figures(obj: dict) -> list[dict]:
    amounts = set()
    percentages = set()

    def collect(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key.endswith("_cents") and type(item) is int:
                    amounts.add(item)
                elif key in {"apr", "previous_apr", "fee_percent"} and isinstance(item, str):
                    percentages.add(item)
                else:
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(obj)
    result = [{"amount_cents": n, "display": usd(n), "spoken": spoken(n)} for n in sorted(amounts)]
    for rate in sorted(percentages):
        whole, _, decimal = rate.partition(".")
        suffix = " point " + " ".join(words(int(x)) for x in decimal) if decimal else ""
        result.append(
            {"rate": rate, "display": rate + "%", "spoken": words(int(whole)) + suffix + " percent"}
        )
    return result


def rule(data: dict, key: str) -> dict | None:
    policy = (data.get("policies") or {}).get("policies", {}).get(key)
    if key == "POL-ESC-01":
        policy = (data.get("crm") or {}).get("escalation_policy")
    if not isinstance(policy, dict) or policy.get("policy_id") != key:
        return None
    if not all(policy.get(k) for k in ("version", "clause", "effective_from")):
        return None
    if policy["effective_from"] > AS_OF or (policy.get("effective_to") or "9999-12-31") < AS_OF:
        return None
    return policy if policy.get("outcome") == "applicable" else None


def citation(policy: dict) -> str:
    return f"{policy['policy_id']} · {policy['version']} · {policy['clause']}"


def card(kind: str, title: str, sources: list[str], **fields) -> dict:
    return {"kind": kind, "title": title, "sources": sources, "assumptions": [], "rows": [], **fields}


def result(text: str, evidence: dict, **extra) -> dict:
    for item in (evidence, *extra.get("additional_calculations", [])):
        item["figures"] = figures(item)
    return {"text": text, "calculation": evidence, **extra}


def unavailable(*fields: str, title="Information unavailable") -> dict:
    reason = "I couldn't verify " + " and ".join(fields) + ". Please retry or ask for an agent."
    return result(reason, card("result", title, [], missing_fields=list(fields), reason=reason))


def terms(session, operation: str, policy: dict, **fields) -> dict:
    return dict(
        operation=operation,
        account_id=session.active_account_id,
        policy_id=policy["policy_id"],
        policy_version=policy["version"],
        **fields,
    )
