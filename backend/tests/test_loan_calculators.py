import pytest

from app.domains.loans.calculators import schedule, scheduled_payment, simulate_prepayment


def test_origin_and_reset():
    old = scheduled_payment(2500000, "8.50", 36)
    assert old == 78919
    principal = schedule(2500000, "8.50", 36, old)[10].balance_cents
    assert principal == 1802323
    assert scheduled_payment(principal, "9.25", 25) - old == 620


@pytest.mark.parametrize(
    "amount,variant,expected",
    [
        (500000, "baseline", (79539, 25, 79537, 186150, 0, 0)),
        (500000, "reduce_term", (79539, 18, 45420, 95260, 90890, 7)),
        (500000, "reduce_payment", (57473, 25, 57481, 134510, 51640, 0)),
        (200000, "reduce_term", (79539, 22, 77714, 145710, 40440, 3)),
        (200000, "reduce_payment", (70713, 25, 70705, 165494, 20656, 0)),
    ],
)
def test_projection(amount, variant, expected):
    result = simulate_prepayment(1802323, "9.25", 25, 79539, amount)[variant]
    assert (
        tuple(
            result[k]
            for k in (
                "regular_payment_cents",
                "payments_left",
                "last_payment_cents",
                "future_interest_cents",
                "interest_saved_cents",
                "months_saved",
            )
        )
        == expected
    )
    opening = 1802323 - (0 if variant == "baseline" else amount)
    rows = schedule(opening, "9.25", 25, expected[0])
    assert rows[-1].balance_cents == 0
    assert sum(r.principal_cents for r in rows) == opening
    assert len(rows) == expected[1]


def test_zero_rate_half_up_and_negative_amortization():
    assert scheduled_payment(101, "0", 2) == 51
    assert schedule(101, "0", 2, 51)[-1].payment_cents == 50
    with pytest.raises(ValueError):
        schedule(100000, "12", 12, 999)


@pytest.mark.parametrize("amount", [-1, 0, 1.5, True, 1802323, 1802324])
def test_invalid_amount(amount):
    with pytest.raises(ValueError):
        simulate_prepayment(1802323, "9.25", 25, 79539, amount)


def test_inconsistent_and_invalid_terms_fail_closed():
    with pytest.raises(ValueError, match="disagrees"):
        simulate_prepayment(1802323, "9.25", 25, 78919, 500000)
    with pytest.raises(ValueError, match="Invalid principal"):
        scheduled_payment(10000, "0", 0)
    with pytest.raises(ValueError, match="Invalid schedule"):
        schedule(10000, "1.00", 12, 0)
    with pytest.raises(ValueError, match="annual percentage rate"):
        scheduled_payment(10000, "NaN", 12)
