"""Frame alignment must never repair a merchant, amount or currency by guessing."""

from unittest.mock import Mock

import pytest

from app.platform_core.state_store import SessionState
from app.voice import quick_read


# Both edge samples include one zero byte. Keep them and the entire internal pause.
SPEECH = b"\0\x01" + bytes(3200) + b"\x01\0"
ALIGNED = bytes(7 * 640) + SPEECH + bytes(8 * 640)


def test_capture_phase_does_not_change_decoded_samples():
    for shift in range(320):
        pcm = bytes(4480 + shift * 2) + SPEECH + bytes(6400 - shift * 2)
        assert quick_read._align_card_pcm(pcm) == ALIGNED


@pytest.mark.parametrize("pcm", [
    b"", bytes(12000), SPEECH, bytes(638) + SPEECH + bytes(640),
    bytes(640) + SPEECH + bytes(638), bytes(641) + SPEECH + bytes(640),
    bytes(640) + SPEECH + bytes(4 * 32000),
])
def test_leave_uncertain_edges_and_long_commands_untouched(pcm):
    assert quick_read._align_card_pcm(pcm) == pcm


@pytest.mark.parametrize("phrase", [
    "reviews a one hundred twenty nine dollur charge",
    "reviews the one hundred twenty nine hour charge",
    "reviews a one hundrednd and twenty nine dollar charge",
    "Review the $129 or $164 charge",
    "Review the $129 charge and dispute it",
    "Review the Orchard Market $129 charge",
])
def test_alignment_cannot_override_ambiguous_utterance(phrase):
    decode = Mock(return_value=phrase)
    session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    text = quick_read.recognize_card(decode, bytes(800) + SPEECH + bytes(6400))
    decode.assert_called_once_with(ALIGNED)
    assert quick_read.select(session, text) is None
