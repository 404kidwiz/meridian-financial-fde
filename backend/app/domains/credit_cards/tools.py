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
    if amount is None and not selection and "apex" not in message.lower():
        return {"text": "Which charge would you like to review? Please give the USD amount."}
    matches = [
        t
        for t in account["transactions"]
        if (
            t["amount_cents"] == amount
            if amount is not None
            else t["transaction_id"] == selection
            if selection
            else "apex" in t["merchant"].lower()
        )
    ]
    if len(matches) != 1:
        return {
            "text": "I couldn't match a single charge. Please check the transaction amount.",
            "last_scenario": None,
            "supersede": True,
        }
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
            "I found the charge, but couldn't verify the dispute policy. Please retry.", evidence
        )
    evidence["sources"].append(citation(policy))
    evidence["policies"] = [policy]
    evidence["eligible"] = item["status"] == "posted" and 0 <= age <= policy["window_days"]
    if not evidence["eligible"]:
        return result("This charge is outside the dispute rules. An agent can help review it.", evidence)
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
