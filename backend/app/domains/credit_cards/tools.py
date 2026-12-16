import re
from datetime import date

from app.domains.evidence import card, citation, result, rule, terms, unavailable, usd
from app.domains.guided import CARD_DATE, NUMBER, TRANSACTION_ID, WORD_AMOUNT, card_text

# Match the request verb only at the start. A bag of permitted words would erase
# an unknown merchant such as "Open" in "Dispute the $489 charge from Open".
_LEAD = re.compile(
    r"^(?:please )?(?:(?:i (?:want|need|would like) to|(?:can|could|would) you(?: help me)?|"
    r"can i|should i|how do i|how can i|help me|what if i) )?"
    r"(?:(?:file|submit|request|open) (?:a )?dispute(?: for| on)?|"
    r"(?:review|find|check|show|look up)(?: me)?|dispute|challenge|contest|"
    r"i (?:don't recognize|do not recognize|never authorized|need help with))\b *"
)
_NOUN = r"(?:charge|purchase|transaction)"
# @ represents a ledger selector, never arbitrary customer words.
_DETAILS = re.compile(rf"(?:the |a |my )?(?:posted )?(?:@ )*(?:(?:posted )?{_NOUN}(?: @)*|@)")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def _identifies_charge(text: str, named: list[dict], amount: int | None, request: bool) -> bool:
    if "@" in text:
        return False
    text = re.sub(r"\bi'd\b", "i would", text.replace("’", "'"))
    text = re.sub(r"\bon (?:my |the )?(?:credit )?card\b", " ", text)
    text = TRANSACTION_ID.sub(" @ ", text)
    text = CARD_DATE.sub(" @ ", text)
    text = re.sub(r"\b(?:on|from|dated) +@", "@", text)
    for item in named:
        merchant = re.escape(item["merchant"].casefold())
        text = re.sub(r"\b(?:(?:at|from|by|with|to) )?" + merchant + r"\b", " @ ", text)
    if amount is not None:
        # The shared amount parser already validated the whole numeric expression.
        text = WORD_AMOUNT.sub("@", NUMBER.sub("@", text))
        text = re.sub(r"@(?:[- ](?:and )?@)+", "@", text)
        text = re.sub(r"\b(?:of|for) +(?=(?:usd *)?\$? *@)", "", text)
        text = re.sub(r"(?:\busd *|\$ *)?@(?: *(?:usd|(?:us )?dollars?)\b)?", " @ ", text)
    text = " ".join(text.strip(" ?!.,").split())
    if not request and text.startswith("is ") and text.endswith(" eligible"):
        text = text.removeprefix("is ").removesuffix(" eligible")
    details = _LEAD.sub("", text).removesuffix(" please")
    if "@" in details:
        return bool(_DETAILS.fullmatch(details))
    if not request and details in {"the posted charge", "the posted transaction"}:
        return True
    return bool(re.fullmatch(rf"(?:it|(?:this|that)(?: {_NOUN}| one)?)", details))


def _matches_date(item: dict, supplied: re.Match) -> bool:
    if supplied["iso"]:
        return item["date"] == supplied["iso"]
    posted = date.fromisoformat(item["date"])
    return (
        _MONTHS[posted.month - 1] == supplied["month"][:3]
        and posted.day == int(supplied["day"])
        and (not supplied["year"] or posted.year == int(supplied["year"]))
    )


def review_charge(session, data: dict, amount: int | None, request: bool, message: str) -> dict:
    account = data.get("cards")
    if not account:
        return unavailable("card transactions")
    if "interest" in message.lower() and not request:
        interest = account["interest_cents"]
        return result(
            f"Posted interest is {usd(interest)}. This is a ledger figure, not recalculated.",
            card(
                "result",
                "Posted interest",
                [account["interest_source"]],
                interest_cents=interest,
                rows=[{"label": "Posted interest", "value": usd(interest)}],
            ),
        )
    previous = session.last_scenario or {}
    selection = previous.get("transaction_id") if previous.get("intent") == "review_charge" else None
    text = card_text(message)
    # The card and one merchant share a brand. Never use the product as the merchant.
    text = re.sub(r"\b(?:(?:on|with) (?:my |the )?)?apex rewards visa\b", " ", text)
    references = TRANSACTION_ID.findall(text)
    dates = list(CARD_DATE.finditer(text))
    named = [
        t
        for t in account["transactions"]
        if re.search(r"\b" + re.escape(t["merchant"].casefold()) + r"\b", text)
    ]
    if len(references) > 1 or len(dates) > 1 or not _identifies_charge(text, named, amount, request):
        return {
            "text": "Which charge do you mean? Choose it in Activity & requests or give the merchant and USD amount.",
            "last_scenario": None,
            "supersede": True,
        }
    if amount is None and not named and not references and not dates and not selection:
        return {"text": "Which charge would you like to review? Please give the USD amount."}
    # A new amount or merchant must never silently reuse a prior selection.
    matches = named or account["transactions"]
    if dates:
        matches = [t for t in matches if _matches_date(t, dates[0])]
    if references:
        matches = [t for t in matches if t["transaction_id"].casefold() == references[0]]
    if amount is not None:
        matches = [t for t in matches if t["amount_cents"] == amount]
    elif not named and not references and not dates:
        matches = [t for t in matches if t["transaction_id"] == selection]
    if len(matches) != 1 or len(named) > 1:
        prompt = "I couldn't match a single charge. Please check the merchant, date and amount in Activity & requests."
        if len(matches) > 1:
            options = " or ".join(t["merchant"] for t in matches)
            prompt = f"Which charge do you mean, {options}? Choose it in Activity & requests or include the merchant and amount."
        return {"text": prompt, "last_scenario": None, "supersede": True}
    item = matches[0]
    policy = rule(data, "POL-DIS-01")
    age = (date.fromisoformat(account["as_of"]) - date.fromisoformat(item["date"])).days
    evidence = card(
        "transaction_review",
        "Review charge",
        [item["transaction_id"] + " · Card ledger"],
        currency="USD",
        **item,
    )
    if not policy:
        evidence.update(
            missing_fields=["dispute_policy"], reason="I couldn't verify the dispute policy."
        )
        return result(
            "I found the charge, but couldn't verify the dispute policy. Please retry.",
            evidence,
            last_scenario=None,
            supersede=True,
        )
    evidence["sources"].append(citation(policy))
    evidence["policies"] = [policy]
    evidence["eligible"] = item["status"] == "posted" and 0 <= age <= policy["window_days"]
    if not evidence["eligible"]:
        reason = {
            "pending": "This charge is pending. Check again after it posts.",
            "reversed": "This charge was reversed. No dispute is needed for this entry.",
        }.get(
            item["status"],
            f"This charge is outside the {policy['window_days']}-day dispute window. An agent can help review it.",
        )
        return result(reason, evidence, last_scenario=None, supersede=True)
    if not data.get("servicing"):
        return unavailable("existing disputes")
    existing = next(
        (
            r
            for r in data["servicing"]["requests"]
            if r.get("operation") == "request_dispute"
            and r.get("transaction_id") == item["transaction_id"]
        ),
        None,
    )
    if existing:
        evidence["eligible"] = False
        return result(
            f"You already have a dispute for this charge. Check request {existing['ticket_id']} in Activity & requests.",
            evidence,
            last_scenario=None,
            supersede=True,
        )
    selection = {
        "intent": "review_charge",
        "transaction_id": item["transaction_id"],
        "currency": "USD",
        "amount_cents": item["amount_cents"],
        "policy_version": policy["version"],
    }
    description = f"{usd(item['amount_cents'])} {item['merchant']} charge"
    if request:
        return {
            "text": f"Review the dispute for the {description}. Nothing has been submitted.",
            "last_scenario": selection,
            "currency": "USD",
            "proposal": terms(
                session,
                "request_dispute",
                policy,
                amount_cents=item["amount_cents"],
                currency="USD",
                merchant=item["merchant"],
                transaction_id=item["transaction_id"],
            ),
        }
    return result(
        f"I found the {description} posted on {item['date']}. You can request a dispute.",
        evidence,
        last_scenario=selection,
        currency="USD",
    )
