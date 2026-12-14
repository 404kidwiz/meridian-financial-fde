"""Immutable synthetic source records. Only service requests mutate in this demo."""

AS_OF = "2026-12-14"
TENANT = "demo_us"
MARCUS = "cust_marcus_01"
ELENA = "cust_elena_02"
CUSTOMERS = {
    MARCUS: {
        "name": "Marcus Vance",
        "city": "Austin",
        "location": "Austin, TX",
        "loan_id": "LN-2025-88412",
        "card_id": "CC-4519",
    },
    ELENA: {
        "name": "Elena Rostova",
        "city": "Seattle",
        "location": "Seattle, WA",
        "loan_id": "LN-2026-31094",
        "card_id": None,
    },
}

# Excluded from all projections, logs and telemetry.
PRIVATE_CRM_NOTES = {MARCUS: "CANARY-MERIDIAN-DO-NOT-LOG-7762"}

LOANS = {
    CUSTOMERS[MARCUS]["loan_id"]: {
        "as_of": AS_OF,
        "currency": "USD",
        "name": "Personal loan",
        "original_cents": 2500000,
        "principal_cents": 1802323,
        "rate_type": "variable",
        "apr": "9.25",
        "prior_apr": "8.50",
        "reset_date": "2026-12-01",
        "completed_payments": 11,
        "remaining_months": 25,
        "scheduled_cents": 79539,
        "prior_scheduled_cents": 78919,
        "last_payment_date": "2026-11-01",
        "last_payment_cents": 78919,
        "due_cents": 83039,
        "rate_policy_id": "POL-RATE-02",
        "rate_policy_version": "2026-12-01",
    },
    # A 36-month fixed term is assumed to complete the synthetic account summary.
    CUSTOMERS[ELENA]["loan_id"]: {
        "as_of": AS_OF,
        "currency": "USD",
        "name": "Personal loan",
        "original_cents": 1800000,
        "principal_cents": 1626481,
        "rate_type": "fixed",
        "apr": "10.40",
        "prior_apr": "10.40",
        "reset_date": None,
        "completed_payments": 4,
        "remaining_months": 32,
        "scheduled_cents": 58420,
        "prior_scheduled_cents": 58420,
        "last_payment_date": "2026-11-01",
        "last_payment_cents": 58420,
        "due_cents": 58420,
    },
}

CARDS = {
    "CC-4519": {
        "as_of": AS_OF,
        "currency": "USD",
        "name": "Apex Rewards Visa",
        "statement_cents": 428000,
        "prior_minimum_cents": 10500,
        "apr": "24.99",
        "interest_cents": 9142,
        "interest_source": "Posted ledger interest, not recalculated",
        "transactions": [
            {
                "transaction_id": "TXN-CC-7721",
                "date": "2026-12-08",
                "amount_cents": 48900,
                "merchant": "Apex Cloud Digital",
                "status": "posted",
            }
        ],
    }
}


def _payment(
    payment_id: str,
    date: str,
    amount: int = 78919,
    *,
    reason=None,
    recovered_on=None,
    recovery_method=None,
    fee_cents=0,
):
    return {
        "payment_id": payment_id,
        "date": date,
        "amount_cents": amount,
        "method": "ACH",
        "status": "failed" if reason else "settled",
        "reason": reason,
        "recovered_on": recovered_on,
        "recovery_method": recovery_method,
        "fee_cents": fee_cents,
        "policy_id": "POL-FEE-04" if fee_cents else None,
        "policy_version": "2026-12-01" if fee_cents else None,
    }


# Dates are attempt dates. A recovered failure counts as one credited installment.
PAYMENTS = {
    CUSTOMERS[MARCUS]["loan_id"]: [
        _payment("PAY-9165", "2026-11-01"),
        _payment(
            "PAY-9118",
            "2026-10-05",
            reason="ACH_R01_INSUFFICIENT_FUNDS",
            recovered_on="2026-10-08",
            recovery_method="debit",
            fee_cents=3500,
        ),
        _payment("PAY-9077", "2026-09-01"),
        _payment(
            "PAY-9041",
            "2026-08-05",
            reason="ACH_NETWORK_TIMEOUT",
            recovered_on="2026-08-07",
            recovery_method="retry",
        ),
        _payment("PAY-9016", "2026-07-01"),
        *[_payment(f"PAY-89{month:02}", f"2026-{month:02}-01") for month in range(6, 0, -1)],
    ],
    CUSTOMERS[ELENA]["loan_id"]: [
        _payment(f"PAY-82{month:02}", f"2026-{month:02}-01", 58420) for month in range(11, 7, -1)
    ],
}
