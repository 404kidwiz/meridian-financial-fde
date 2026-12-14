"""Synthetic monthly convention. Work in Decimal cents and round once per posting."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Payment:
    payment_cents: int
    principal_cents: int
    interest_cents: int
    balance_cents: int


def _monthly(apr: str) -> Decimal:
    value = Decimal(apr)
    if not value.is_finite() or not 0 <= value <= 100:
        raise ValueError("Invalid annual percentage rate")
    return value / 1200


def _round(cents: Decimal) -> int:
    return int(cents.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def scheduled_payment(principal_cents: int, apr: str, periods: int) -> int:
    if principal_cents <= 0 or not 1 <= periods <= 600:
        raise ValueError("Invalid principal or term")
    r = _monthly(apr)
    if r == 0:
        return max(1, _round(Decimal(principal_cents) / periods))
    return _round(principal_cents * r / (1 - (1 + r) ** -periods))


def schedule(principal_cents: int, apr: str, periods: int, payment_cents: int) -> list[Payment]:
    if principal_cents <= 0 or not 1 <= periods <= 600 or payment_cents <= 0:
        raise ValueError("Invalid schedule")
    r = _monthly(apr)
    rows = []
    balance = principal_cents
    for month in range(1, periods + 1):
        interest = _round(balance * r)
        if payment_cents <= interest:
            raise ValueError("Payment does not reduce principal")
        # In the contracted last period, absorb any accumulated cent difference.
        principal = balance if month == periods else min(balance, payment_cents - interest)
        balance -= principal
        rows.append(Payment(principal + interest, principal, interest, balance))
        if not balance:
            break
    return rows


def simulate_prepayment(
    principal_cents: int, apr: str, periods: int, scheduled_cents: int, amount_cents: int
) -> dict:
    if type(amount_cents) is not int or not 0 < amount_cents < principal_cents:
        raise ValueError("Expected a partial principal reduction")
    if scheduled_cents != scheduled_payment(principal_cents, apr, periods):
        raise ValueError("Scheduled payment disagrees with current terms")
    revised = principal_cents - amount_cents
    # A residual smaller than half a cent per month cannot be recast at that term.
    recast = max(1, scheduled_payment(revised, apr, periods))
    baseline = schedule(principal_cents, apr, periods, scheduled_cents)
    total_interest = sum(row.interest_cents for row in baseline)

    def summarize(rows: list[Payment], regular: int) -> dict:
        interest = sum(row.interest_cents for row in rows)
        return {
            "regular_payment_cents": regular,
            "payments_left": len(rows),
            "last_payment_cents": rows[-1].payment_cents,
            "future_interest_cents": interest,
            "interest_saved_cents": total_interest - interest,
            "months_saved": len(baseline) - len(rows),
        }

    return {
        "baseline": summarize(baseline, scheduled_cents),
        "reduce_term": summarize(schedule(revised, apr, periods, scheduled_cents), scheduled_cents),
        "reduce_payment": summarize(schedule(revised, apr, periods, recast), recast),
    }
