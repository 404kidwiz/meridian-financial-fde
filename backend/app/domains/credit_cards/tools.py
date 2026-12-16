from datetime import date

from app.domains.evidence import card, citation, result, rule, terms, unavailable, usd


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
    text = message.casefold()
    named = [
        t
        for t in account["transactions"]
        if t["merchant"].casefold() in text or ("apex" in text and t["merchant"].startswith("Apex "))
    ]
    if amount is None and not named and not selection:
        return {"text": "Which charge would you like to review? Please give the USD amount."}
    # A new amount or merchant must never silently reuse a prior selection.
    matches = named or account["transactions"]
    if amount is not None:
        matches = [t for t in matches if t["amount_cents"] == amount]
    elif not named:
        matches = [t for t in matches if t["transaction_id"] == selection]
    if len(matches) != 1 or len(named) > 1:
        prompt = "I couldn't match a single charge. Please check the transaction amount."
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
