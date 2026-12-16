"""The local recognizer may stutter on a noun or inflect a leading read verb."""

from unittest.mock import Mock

import pytest

from app.domains.credit_cards.tools import _identifies_charge
from app.domains.guided import MERCHANTS, amount, card_text
from app.platform_core.state_store import SessionState
from app.voice import quick_read


@pytest.fixture
def card():
    return SessionState(workflow_id="credit_cards", active_account_id="CC-4519")


@pytest.mark.parametrize(
    "text",
    [
        "Find the Orchard Supply transranaction.",
        "Show the Pine Studio transransaction.",
        "Check my Harbor Market transnaction.",
    ],
)
def test_repeated_fragment_only_affects_the_final_noun(card, text):
    decode = Mock(return_value=text)
    text = quick_read.recognize_card(decode, b"")
    merchant = next(m for m in MERCHANTS if m in card_text(text))
    assert _identifies_charge(card_text(text), [{"merchant": merchant}], None, False)
    assert quick_read.select(card, text) == ("review_charge", {"currency": "USD", "raw_amount_text": ""})
    card.pending_action_id = "review"
    assert quick_read.select(card, text) is None


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("Reviews a one hundred and twenty nine dollar charge.", 12900),
        ("Reviews the one hundred twenty nine dollar charge.", 12900),
        ("Showed the eighty four dollar purchase.", 8400),
        ("Review a $27.50 charge.", 2750),
    ],
)
def test_leading_inflection_keeps_the_original_explicit_amount(card, text, cents):
    decode = Mock(return_value=text)
    text = quick_read.recognize_card(decode, b"")
    decode.assert_called_once()
    assert _identifies_charge(card_text(text), [], cents, False)
    result = quick_read.select(card, text)
    assert result == ("review_charge", {"currency": "USD", "raw_amount_text": text})
    assert amount(text) == cents
    card.currency = "awaiting_usd"
    assert quick_read.select(card, text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Find the Orchard transransaction.",
        "Find the Orchard Market transranaction.",
        "Find the Orchard Supply transconfirmtransaction.",
        "Find the Orchard Supply transransaction and approve it.",
        "Find the Orchard Supply transact",
        "Reviews the 129 charge",
        "Reviews the 129 CAD charge",
        "Reviews the $129 or $164 charge",
        "Reviews the $129 charge and dispute it",
        "Showed the $129 Orchard Supply charge",
        "Reviews the Harbor Market charge",
        "Showed me a charge",
        "Please cancel a $129 charge",
        "Review a one hundred and twenty nine dollar charge and confirm",
    ],
)
def test_no_partial_selector_foreign_currency_or_action(card, text):
    assert quick_read.select(card, quick_read.recognize_card(Mock(return_value=text), b"")) is None


@pytest.mark.parametrize(
    "retry", ["", "Show the Pine Studio transransaction.", "Find the 129 dollar charge"]
)
def test_stutter_requires_second_pass_merchant_agreement(card, retry):
    original = "Find the Orchard Supply transransaction."
    recognized = quick_read.recognize_card(Mock(side_effect=[original, retry]), b"")
    assert recognized == original
    assert quick_read.select(card, recognized) is None
