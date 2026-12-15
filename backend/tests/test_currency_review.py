import pytest

from app.domains.guided import amount
from app.platform_core.state_store import SessionState
from app.platform_core.tool_registry import parse


@pytest.mark.parametrize(
    "message", ["two grand extra", "five k extra", "twenty grand extra", "five thousand grand"]
)
def test_unsupported_magnitude_aliases_are_not_interpreted_as_single_dollars(message):
    assert amount(message) == -1


@pytest.mark.parametrize(
    "message",
    [
        "What if I pay two thousand in Indian currency?",
        "What if I pay $1,500 Canadian?",
        "What if I pay 1,500 in Canadian currency?",
        "What if I pay INR2000?",
        "What if I pay 2000rupees?",
        "What if I pay Rs5000 extra?",
    ],
)
def test_foreign_currency_phrase_requires_usd_clarification(message):
    session = SessionState()
    name, _ = parse(session, message)

    assert name == "clarify_currency"
