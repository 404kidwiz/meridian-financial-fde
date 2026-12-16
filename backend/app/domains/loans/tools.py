"""Read-only loan journeys. Return proposal terms only for an explicit request."""

from decimal import Decimal

from app.domains.evidence import AS_OF, card, citation, result, rule, terms, unavailable, usd
from app.platform_core import telemetry

from .calculators import scheduled_payment, simulate_prepayment

MONTHLY = "Monthly illustration as of December 14, 2026. Intra-month interest is excluded."


def explain_payment(data: dict) -> dict:
    loan = data.get("loans")
    if not loan:
        return unavailable("the loan balance and payment schedule")
    old, current = loan["prior_scheduled_cents"], loan["scheduled_cents"]
    if not loan.get("reset_date"):
        return result(
            f"Your fixed monthly payment is {usd(current)}."
            + (
                f" The total due is {usd(loan['due_cents'])}. Check failed payments for the fee details."
                if loan["due_cents"] > current
                else " Your rate has not changed."
            ),
            card(
                "result",
                "Current installment",
                ["Loan repayment schedule"],
                scheduled_payment_cents=current,
                total_due_cents=loan["due_cents"],
                rows=[
                    {"label": "Scheduled payment", "value": usd(current)},
                    {"label": "Total due", "value": usd(loan["due_cents"])},
                ],
            ),
        )
    with telemetry.span("calculation"):
        expected = scheduled_payment(loan["principal_cents"], loan["apr"], loan["remaining_months"])
    if current != expected:
        return unavailable("the revised schedule")
    evidence = card(
        "payment_change",
        "Payment change",
        ["Prior and current loan schedules"],
        previous_payment_cents=old,
        scheduled_payment_cents=current,
        previous_apr=loan["prior_apr"],
        apr=loan["apr"],
        principal_cents=loan["principal_cents"],
        remaining_months=loan["remaining_months"],
        total_due_cents=loan["due_cents"],
        change_cents=loan["due_cents"] - old,
        assumptions=[MONTHLY],
        policies=[],
    )
    rate = rule(data, "POL-RATE-02")
    fee = rule(data, "POL-FEE-04")
    missing, phrases = [], []
    if (
        rate
        and rate["version"] == loan["rate_policy_version"]
        and (Decimal(loan["apr"]) - Decimal(loan["prior_apr"])) * 100 == rate["increase_bps"]
    ):
        evidence["rate_change_cents"] = current - old
        evidence["sources"].append(citation(rate))
        evidence["policies"].append(rate)
        phrases.append(f"The rate reset added {usd(current - old)} to your monthly payment.")
    else:
        missing.append("rate_change_cents")
    entries = [p for p in (data.get("payments") or {}).get("payments", []) if p.get("fee_cents")]
    entry = entries[0] if len(entries) == 1 else None
    if (
        fee
        and entry
        and entry["policy_id"] == fee["policy_id"]
        and entry["policy_version"] == fee["version"]
        and entry["fee_cents"] == fee["fee_cents"] == loan["due_cents"] - current
    ):
        evidence["fee_cents"] = fee["fee_cents"]
        evidence["policies"].append(fee)
        evidence["sources"].extend(
            [f"{entry['payment_id']} · {entry['date']} · ACH return", citation(fee)]
        )
        phrases.append(
            f"A separate {usd(fee['fee_cents'])} ACH return fee brings the amount due to {usd(loan['due_cents'])}."
        )
    else:
        missing.append("fee_cents")
    if missing:
        reason = (
            "I couldn't verify the fee or the rate policy."
            if len(missing) == 2
            else "I couldn't verify the fee."
            if "fee_cents" in missing
            else "I couldn't verify the rate policy."
        )
        evidence.update(missing_fields=missing, reason=reason)
        phrases.append(reason + " Please retry or contact an agent.")
    return result(" ".join(phrases), evidence)


def prepayment(session, data: dict, amount: int, strategy: str, request: bool) -> dict:
    loan = data.get("loans")
    policy = rule(data, "POL-PP-01")
    if not loan or not policy or policy["fee_percent"] != "0.00":
        return unavailable("the loan" if not loan else "the prepayment policy")
    if loan["principal_cents"] <= policy["minimum_cents"]:
        return {
            "text": f"Your remaining principal of {usd(loan['principal_cents'])} is at or below the {usd(policy['minimum_cents'])} minimum for a partial prepayment. Check early payoff instead.",
            "supersede": True,
            "last_scenario": None,
        }
    if amount >= loan["principal_cents"]:
        return {
            "text": "That would cover the outstanding principal. Ask about early payoff for a payoff review."
        }
    if amount < policy["minimum_cents"]:
        return result(
            policy["clause"],
            card(
                "result",
                "Minimum prepayment",
                [citation(policy)],
                policies=[policy],
                minimum_cents=policy["minimum_cents"],
                rows=[{"label": "Minimum", "value": usd(policy["minimum_cents"])}],
            ),
        )
    scenario = {
        "intent": "simulate_prepayment",
        "amount_cents": amount,
        "strategy": strategy,
        "currency": "USD",
        "effective_date": loan["as_of"],
        "policy_version": policy["version"],
    }
    if request and strategy == "both":
        scenario["awaiting_strategy"] = True
        return {
            "text": "Which would you like to request, reduce term or reduce payment?",
            "last_scenario": scenario,
            "currency": "USD",
        }
    with telemetry.span("calculation"):
        projections = simulate_prepayment(
            loan["principal_cents"],
            loan["apr"],
            loan["remaining_months"],
            loan["scheduled_cents"],
            amount,
        )
    if request:
        label = "reduce the term" if strategy == "reduce_term" else "reduce the monthly payment"
        return {
            "text": f"Review the {usd(amount)} request to {label}. Nothing has been submitted.",
            "last_scenario": scenario,
            "currency": "USD",
            "proposal": terms(
                session,
                "request_prepayment",
                policy,
                amount_cents=amount,
                strategy=strategy,
                currency="USD",
            ),
        }
    evidence = card(
        "scenario_comparison",
        "Prepayment comparison",
        [
            f"Loan schedule · {loan['as_of']} · {usd(loan['principal_cents'])} outstanding at {loan['apr']}% APR",
            citation(policy),
        ],
        assumptions=[
            MONTHLY,
            "Extra principal applies before the next installment. The APR stays constant and fees remain separate.",
        ],
        principal_cents=loan["principal_cents"],
        apr=loan["apr"],
        remaining_months=loan["remaining_months"],
        projection=True,
        policies=[policy],
        fee_cents=0,
        **scenario,
        **projections,
    )
    term, recast = projections["reduce_term"], projections["reduce_payment"]
    if term["months_saved"]:
        unit = "month" if term["months_saved"] == 1 else "months"
        text = (
            f"An extra {usd(amount)} could shorten the term by {term['months_saved']} {unit} "
            f"or lower your monthly payment to {usd(recast['regular_payment_cents'])}."
        )
    else:
        text = (
            f"An extra {usd(amount)} would reduce the final payment without removing a full month. "
            f"You could also lower your monthly payment to {usd(recast['regular_payment_cents'])}."
        )
    return result(text, evidence, last_scenario=scenario, currency="USD")


def next_payment(data: dict) -> dict:
    loan = data.get("loans")
    if not loan:
        return unavailable("the next scheduled payment")
    scheduled, due = loan["scheduled_cents"], loan["due_cents"]
    text = f"Your next scheduled monthly payment is {usd(scheduled)}."
    if due != scheduled:
        text += f" The total due is {usd(due)}."
    text += " The schedule doesn't list an exact due date."
    return result(
        text,
        card(
            "result",
            "Next payment",
            [f"Loan repayment schedule · as of {loan['as_of']}"],
            scheduled_payment_cents=scheduled,
            total_due_cents=due,
            rows=[
                {"label": "Scheduled payment", "value": usd(scheduled)},
                {"label": "Total due", "value": usd(due)},
            ],
        ),
    )


def last_payment(data: dict) -> dict:
    if not data.get("payments"):
        return unavailable("the last payment")
    settled = [p for p in data["payments"]["payments"] if p["status"] == "settled"]
    if not settled:
        return {"text": "No settled payment appears in this history."}
    p = max(settled, key=lambda row: row["date"])
    return result(
        f"Your last {p['method']} payment of {usd(p['amount_cents'])} settled on {p['date']}.",
        card(
            "result",
            "Last payment",
            [p["payment_id"] + " · Payments ledger"],
            **p,
            rows=[
                {"label": "Amount", "value": usd(p["amount_cents"])},
                {"label": "Settled", "value": p["date"]},
                {"label": "Method", "value": p["method"]},
            ],
        ),
    )


def failed_payments(data: dict) -> dict:
    ledger = data.get("payments")
    if not ledger:
        reason = "The payments ledger is unavailable. Please retry or ask for an agent."
        missing = card(
            "failed_payments",
            "Payment history",
            [],
            payments=[],
            reason=reason,
            missing_fields=[
                "Latest settled installment",
                "Failed transactions",
                "Returned-payment fees",
            ],
        )
        loan = data.get("loans")
        if not loan:
            return result(reason, missing)
        schedule = card(
            "result",
            "Current loan terms",
            [f"Loan schedule · {loan['as_of']}"],
            scheduled_payment_cents=loan["scheduled_cents"],
            apr=loan["apr"],
            principal_cents=loan["principal_cents"],
            rows=[
                {"label": "Principal", "value": usd(loan["principal_cents"])},
                {"label": "APR", "value": loan["apr"] + "%"},
                {"label": "Monthly payment", "value": usd(loan["scheduled_cents"])},
            ],
        )
        return result(
            "I verified the current loan terms. " + reason, missing, additional_calculations=[schedule]
        )
    failures = [
        p for p in ledger["payments"] if p["status"] == "failed" and "2026-06-14" <= p["date"] <= AS_OF
    ]
    if not failures:
        return result(
            "No failures appear in the last six months.",
            card(
                "failed_payments", "Payment history", ["ACH ledger"], payments=[], waiver_eligible=False
            ),
        )
    policy = rule(data, "POL-FEE-04")
    evidence = card(
        "failed_payments",
        "Failed payments",
        [p["payment_id"] for p in failures],
        payments=failures,
        waiver_eligible=None,
    )
    if not policy:
        evidence.update(
            missing_fields=["waiver_eligible"], reason="I couldn't verify the waiver policy."
        )
        return result(
            "The ledger shows the payment history. I couldn't verify waiver eligibility. Please retry.",
            evidence,
        )
    evidence["policies"] = [policy]
    evidence["sources"].append(citation(policy))
    charged = [p for p in failures if p["fee_cents"]]
    eligible = bool(
        charged and ledger["good_standing"] and not ledger["waiver_used"] and policy["waiver_review"]
    )
    evidence["waiver_eligible"] = eligible
    recovered = sum(bool(p["recovered_on"]) for p in failures)
    text = f"{recovered} of {len(failures)} failed payments were recovered."
    if eligible:
        text += f" You can request a one-time review of the {usd(charged[0]['fee_cents'])} return fee."
    elif charged and ledger["waiver_used"]:
        text += " The one-time fee waiver has already been used."
    if recovered < len(failures):
        text += " Check the outstanding payment before trying again."
    return result(text, evidence)


def early_payoff(data: dict, *, options: bool = False) -> dict:
    loan = data.get("loans")
    if not loan:
        return unavailable("the loan terms")
    rules = [r for key in ("POL-PO-01", "POL-PO-02") if (r := rule(data, key))]
    if len(rules) != 1 or rules[0]["rate_type"] != loan["rate_type"]:
        return unavailable("the applicable early payoff rule")
    policy = rules[0]
    count, required = loan["completed_payments"], policy["minimum_payments"]
    percent = policy["fee_percent"]
    eligible = count >= required
    condition = (
        f"A {percent}% early payoff fee applies."
        if Decimal(percent)
        else "There is no early payoff penalty."
    )
    if eligible:
        today = f"You've made {count} payments and can request an early payoff quote."
    else:
        today = (
            f"You've made {count} payments. Keep making scheduled payments until you reach {required}."
        )
    after = f"After {required} completed payments, you can request a payoff quote. {condition}"
    answer = today + " " + (condition if eligible else after)
    policies = [policy]
    rows = []
    if options:
        if (extra := rule(data, "POL-PP-01")) and loan["principal_cents"] <= extra["minimum_cents"]:
            policies.append(extra)
            answer += " The remaining principal is too low for a partial prepayment."
        elif extra:
            policies.append(extra)
            partial = (
                f"Alternatively, compare a partial prepayment of at least {usd(extra['minimum_cents'])} "
                "to shorten your term or reduce your monthly payment."
            )
            answer += " " + partial
            rows.append({"label": "Partial prepayment", "value": partial})
        else:
            answer += " I couldn't verify the terms for partial prepayment."
    return result(
        answer,
        card(
            "eligibility",
            "Early payoff",
            ["Loan repayment history", *(citation(p) for p in policies)],
            today=today,
            after=after,
            eligible=eligible,
            completed_payments=count,
            required_payments=required,
            fee_percent=percent,
            policies=policies,
            rows=rows,
            assumptions=["Eligibility does not establish a payoff amount."],
        ),
    )
