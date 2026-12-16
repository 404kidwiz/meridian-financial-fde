"""Local recognition may select a safe read. Only Gemini can provide reply audio."""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from google.genai import types

from app.platform_core.state_store import SessionState
from app.voice import quick_read
from app.voice.gemini_live import GeminiLive, config
from app.voice.session_controller import Call
from app.voice.transport import Browser, Command

VOICE = b"\x04\x11" * 320
QUIET = bytes(640)


@pytest.mark.parametrize(
    ("question", "tool"),
    [
        ("How much is my next installment?", "next_payment"),
        ("What was the last payment?", "last_payment"),
        ("Why did my monthly payment go up?", "explain_payment"),
        ("Did my monthly payment go up?", "explain_payment"),
        ("Did the installment go up this month?", "explain_payment"),
        ("Could you explain the fee on my payment?", "explain_payment"),
        ("Show any failed payments in the last six months.", "failed_payments"),
        ("Is there a penalty for paying off my loan early?", "early_payoff"),
        ("How about three thousand dollars extra?", "simulate_prepayment"),
        ("What if I pay $321.43 extra?", "simulate_prepayment"),
        ("What if I pay ten thousand rupees extra?", "clarify_currency"),
    ],
)
def test_supported_reads_use_registry(question, tool):
    assert quick_read.select(SessionState(), question)[0] == tool


@pytest.mark.parametrize(
    "question",
    [
        "Submit my request to pay two thousand dollars extra",
        "Request $2000 to lower the payment",
        "Cancel the last payment",
        "Do not show failed payments",
        "Will my monthly payment go up if I switch plans?",
        "I did not ask for my payment to go up.",
        "Did my monthly payment go up? Please submit a request.",
        "Call an agent about early payoff",
        "Ask for review of the last payment",
        "Yes, do it",
        "Explain Elena's payment",
        "What if two thousand",
        "5000",
        "What if $2000 or $3000 instead?",
        "My code is 654321, show my last payment",
        "I also want to pay five thousand dollars",
        "Check my email",
        "Um",
        "",
    ],
)
def test_unclear_requests_and_sensitive_turns_stay_native(question):
    assert quick_read.select(SessionState(), question) is None


def test_pending_review_and_other_products_are_never_handled_as_a_loan_read():
    for session in [SessionState(workflow_id="credit_cards"), SessionState(pending_action_id="review")]:
        assert quick_read.select(session, "What was my last payment?") is None


def adapter(recognize, workflow_id="personal_loans"):
    live = AsyncMock()
    provider = GeminiLive(live, recognize=recognize, workflow_id=workflow_id)
    provider.vad = Mock()
    provider.vad.is_speech.side_effect = lambda frame, rate: frame == VOICE
    return provider


async def feed(provider, frames):
    for frame in frames:
        await provider.send(Command("audio", frame))


def test_merchant_only_lookup_does_not_require_an_invented_amount():
    assert "empty raw_amount_text" in config("credit_cards", None).system_instruction
    assert "review_charge" not in config("personal_loans", None).system_instruction
    session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    assert quick_read.select(session, "Check the Harbor Market purchase.") == (
        "review_charge", {"raw_amount_text": "", "currency": "USD"}
    )


async def test_card_retry_has_its_own_deadline_and_routes_as_soon_as_ready(monkeypatch):
    question = "Show the Juniper Books charge."
    decode = Mock(side_effect=["Show the June Books charge.", question])
    provider = adapter(decode, "credit_cards")
    provider.route_read = Mock(return_value=True)
    assert adapter(decode).recognition_grace == 0.42
    waits = []
    original = asyncio.wait_for

    async def bounded(task, timeout):
        waits.append(timeout)
        return await original(task, timeout)

    monkeypatch.setattr(asyncio, "wait_for", bounded)
    await feed(provider, [VOICE] * 25 + [QUIET] * 16)
    assert waits == [0.84]
    assert decode.call_count == 2
    provider.route_read.assert_called_once_with(question)
    provider.live.send_realtime_input.assert_not_called()


async def test_stalled_card_prediction_preserves_mic_frames_once():
    provider = adapter(Mock(), "credit_cards")
    provider.route_read = Mock(return_value=True)
    provider.prediction = asyncio.create_task(asyncio.Event().wait())
    provider.buffer = [VOICE, QUIET]
    provider.active = True
    provider.quiet = 16
    await asyncio.wait_for(provider.end(), 2)
    provider.route_read.assert_not_called()
    sent = [c.kwargs for c in provider.live.send_realtime_input.call_args_list]
    assert [list(item) for item in sent] == [["activity_start"], ["audio"], ["audio"], ["activity_end"]]
    assert [item["audio"].data for item in sent[1:-1]] == [VOICE, QUIET]
    assert provider.buffer is provider.prediction is None


async def test_predict_at_40_ms_with_decoder_padding_but_commit_only_at_320_ms():
    question = "What was my last payment?"
    recognize = Mock(return_value=question)
    provider = adapter(recognize)
    provider.route_read = Mock(return_value=True)
    await feed(provider, [VOICE] * 24 + [QUIET])
    assert provider.prediction is None
    await feed(provider, [QUIET])
    assert provider.prediction is not None
    await asyncio.wait_for(provider.prediction, 1)
    recognize.assert_called_once_with(QUIET * 7 + VOICE * 24 + QUIET * 8)
    assert b"".join(provider.buffer) == VOICE * 24 + QUIET * 2
    await feed(provider, [QUIET] * 13)
    provider.route_read.assert_not_called()
    await feed(provider, [QUIET])
    provider.route_read.assert_called_once_with(question)
    provider.live.send_realtime_input.assert_not_called()


async def test_decoder_fills_only_missing_pre_roll_when_speech_starts_on_connect():
    recognize = Mock(return_value="")
    provider = adapter(recognize)
    provider.route_read = Mock(return_value=False)
    room = b"\x01\x00" * 320
    for count in (0, 3, 7, 12):
        await feed(provider, [room] * count + [VOICE] * 25 + [QUIET] * 16)
        retained = min(count, 7)
        original = room * retained + VOICE * 25
        recognize.assert_called_with(QUIET * (7 - retained) + original + QUIET * 8)
        calls = provider.live.send_realtime_input.call_args_list
        assert b"".join(c.kwargs["audio"].data for c in calls[1:-1]) == original + QUIET * 16
        provider.live.reset_mock()


async def test_recognition_pause_refreshes_existing_reads_without_committing_input(client):
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    provider = adapter(lambda _: "What was my last payment?")
    task = asyncio.create_task(call.writer(provider))
    try:
        for _ in range(48):
            call.audio(VOICE)
        async with asyncio.timeout(2):
            while not call.reply:
                await asyncio.sleep(0)
        reply = call.reply
        reply.reads.refresh_expiring = Mock()
        for _ in range(6):
            call.audio(QUIET)
        async with asyncio.timeout(2):
            while provider.quiet < 6:
                await asyncio.sleep(0)
        reply.reads.refresh_expiring.assert_called_once_with(0.28)
        assert not reply.input_done and not reply.calls and not reply.evidence
        provider.live.send_client_content.assert_not_called()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_busy_cpu_can_finish_recognition_after_the_old_80_ms_grace():
    provider = adapter(Mock())
    provider.route_read = Mock(return_value=True)

    async def predict(pcm):
        await asyncio.sleep(0.16)
        return "Show failed payments"

    provider.predict = predict
    await feed(provider, [VOICE] * 24 + [QUIET] * 16)
    provider.route_read.assert_called_once_with("Show failed payments")
    provider.live.send_realtime_input.assert_not_called()


async def test_discard_while_waiting_at_endpoint_drops_the_entire_utterance():
    started = asyncio.Event()
    provider = adapter(Mock())
    provider.route_read = Mock(return_value=True)

    async def predict(pcm):
        started.set()
        await asyncio.Event().wait()

    provider.predict = predict
    task = asyncio.create_task(feed(provider, [VOICE] * 24 + [QUIET] * 16))
    await asyncio.wait_for(started.wait(), 1)
    assert provider.quiet == 16
    provider.discard_input()
    await asyncio.wait_for(task, 1)
    assert not provider.active and provider.prediction is None
    provider.route_read.assert_not_called()
    provider.live.send_realtime_input.assert_not_called()


async def test_mid_amount_pause_discards_provisional_words():
    recognize = Mock(side_effect=["what if two thousand", "what if two thousand dollars extra"])
    provider = adapter(recognize)
    accepted = []
    provider.route_read = lambda text: accepted.append(text) or True
    await feed(provider, [VOICE] * 24 + [QUIET] * 15)
    await asyncio.wait_for(provider.prediction, 1)
    assert not accepted and provider.active
    await feed(provider, [VOICE] * 15 + [QUIET] * 16)
    assert accepted == ["what if two thousand dollars extra"]
    assert not provider.active and not provider.live.send_realtime_input.called


@pytest.mark.parametrize("failure", ["unsupported", "exception", "timeout"])
async def test_unselected_question_preserves_every_frame_and_one_boundary(failure):
    def decode(pcm):
        if failure == "exception":
            raise ValueError("broken")
        return "Can I submit a request?"

    async def stalled(pcm):
        await asyncio.Event().wait()

    provider = adapter(decode)
    if failure == "timeout":
        provider.predict = AsyncMock(side_effect=stalled)
    provider.route_read = Mock(return_value=False)
    frames = [VOICE] * 25 + [QUIET] * 16
    await asyncio.wait_for(feed(provider, frames), 2)
    if failure == "timeout":
        provider.predict.assert_awaited_once()
        provider.route_read.assert_not_called()
    calls = [c.kwargs for c in provider.live.send_realtime_input.call_args_list]
    assert list(calls[0]) == ["activity_start"] and list(calls[-1]) == ["activity_end"]
    assert b"".join(c["audio"].data for c in calls[1:-1]) == b"".join(frames)
    assert not provider.active


async def test_local_read_needs_verified_card_then_actual_model_speech(client):
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    provider = adapter(lambda _: "What if I pay three thousand dollars extra?")
    task = asyncio.create_task(call.writer(provider))
    try:
        for frame in [VOICE] * 32 + [QUIET] * 16:
            call.audio(frame)
        async with asyncio.timeout(4):
            while not provider.live.send_client_content.called:
                assert not task.done()
                await asyncio.sleep(0.01)
        sent = provider.live.send_client_content.call_args.kwargs
        assert sent["turn_complete"] and "three thousand" in str(sent).lower()
        # The watchdog starts after sending the result, never during recognition.
        reply = call.reply
        assert reply.first_speech_timer is not None
        assert 1.24 <= reply.first_speech_timer.when() - reply.result_sent <= 1.30
        assert "What if I pay" not in str(sent) and "customer_id" not in str(sent)
        assert not provider.live.send_realtime_input.called
        assert not session.pending_action_id
        events = []
        while not call.browser.queue.empty():
            events.append(call.browser.queue.get_nowait()[1])
        cards = [e for e in events if e["type"] == "calculation"]
        assert len(cards) == 1 and cards[0]["amount_cents"] == 300000
        assert not any(e["type"] == "audio_start" for e in events)
        await call.message(
            types.LiveServerMessage(
                server_content={
                    "model_turn": {
                        "parts": [{"inline_data": {"mime_type": "audio/pcm", "data": VOICE}}]
                    },
                    "output_transcription": {"text": "That shortens your term."},
                    "turn_complete": True,
                }
            )
        )
        assert reply.first_speech_timer is None
        assert call.browser.queue.get_nowait()[1]["type"] == "transcript_partial"
        assert call.browser.queue.get_nowait()[1]["type"] == "audio_start"
        assert call.browser.queue.get_nowait()[1] == VOICE
        assert call.browser.queue.get_nowait()[1]["type"] == "transcript_final"
        finish = call.browser.queue.get_nowait()[1]
        assert finish["type"] == "turn_complete" and finish["voice_route"] == "verified_read"
        assert "result_to_pcm" in finish["voice_ms"]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_replacement_after_interrupted_local_lookup_uses_real_readback(client):
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    previous = await call.begin()
    previous.direct_read = previous.fetching_read = True
    provider = adapter(lambda _: "Actually, am I eligible for early payoff?")
    task = asyncio.create_task(call.writer(provider))
    try:
        for frame in [VOICE] * 32 + [QUIET] * 16:
            call.audio(frame)
        async with asyncio.timeout(4):
            while not (
                provider.live.send_client_content.called or provider.live.send_tool_response.called
            ):
                assert not task.done()
                await asyncio.sleep(0.01)
        provider.live.send_tool_response.assert_not_called()
        provider.live.send_client_content.assert_awaited_once()
        assert call.reply.replacement and call.reply.turn.generation > previous.turn.generation
        assert [card["kind"] for card in call.reply.evidence] == ["eligibility"]
        assert not call.pending_interrupt_ack
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize("control", ["verification", "text", "interrupt"])
async def test_control_before_first_read_never_forwards_buffered_microphone(control):
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    provider = adapter(lambda _: "What was my last payment?")
    task = asyncio.create_task(call.writer(provider))
    try:
        for _ in range(12):
            call.audio(VOICE)
        async with asyncio.timeout(1):
            while not provider.buffer:
                await asyncio.sleep(0)
        if control == "text":
            await call.delta({"kind": "text_start"})
        else:
            await call.control({"type": control, "paused": True})
        assert provider.buffer is None
        assert not provider.active
        await provider.end()
        provider.live.send_realtime_input.assert_not_called()
        provider.live.send_client_content.assert_not_called()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_long_speech_and_manual_input_stay_native():
    recognize = Mock(return_value="What was my last payment?")
    provider = adapter(recognize)
    provider.route_read = Mock(return_value=True)
    await feed(provider, [VOICE] * 310 + [QUIET] * 16)
    assert sum("audio" in c.kwargs for c in provider.live.send_realtime_input.call_args_list) == 326
    await provider.send(Command("begin_audio", {}))
    await feed(provider, [VOICE] * 26 + [QUIET] * 20)
    await provider.send(Command("end_audio", {}))
    provider.route_read.assert_not_called()
    recognize.assert_not_called()


@pytest.mark.parametrize(
    "text",
    [
        "Review the four hundred eighty nine dollar charge.",
        "Show me my North Line Café purchase.",
        "Check the Harbor Market transaction.",
        "Look up the $27.50 charge",
    ],
)
def test_explicit_card_reads_never_route_to_a_write(text):
    card = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    name, args = quick_read.select(card, text)
    assert name == "review_charge" and args["currency"] == "USD"
    card.pending_action_id = "review"
    assert quick_read.select(card, text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Dispute the Harbor Market charge",
        "Show this charge",
        "Review the Apex charge",
        "Find the $489 charge from Open",
        "Show the $489 charge and submit it",
        "Check the $489 or $164 purchase",
        "Check my 489 charge",
        "Review the 500 yen charge",
        "Find the $489 dollar charge on Elena's card",
        "Check the Harbor Market charge and confirm",
    ],
)
def test_card_actions_unknown_names_and_amounts_stay_native(text):
    card = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    card.last_scenario = {"transaction_id": "TXN-CC-7721", "intent": "review_charge"}
    assert quick_read.select(card, text) is None


def test_followup_card_lookup_accepts_resolved_usd_only():
    card = SessionState(workflow_id="credit_cards", active_account_id="CC-4519", currency="USD")
    question = "Please review the Harbor Market charge"
    assert quick_read.select(card, question)[0] == "review_charge"
    card.currency = "awaiting_usd"
    assert quick_read.select(card, question) is None


def test_card_recognition_retry_requires_a_complete_merchant_and_preserves_pcm():
    pcm = VOICE * 25
    first = "show the Juneniit for book's charge."
    second = "show the Juniper Books charge."
    decode = Mock(side_effect=[first, second])
    assert quick_read.recognize_card(decode, pcm) == second
    assert decode.call_args_list[0].args == (pcm,)
    assert len(decode.call_args_list[1].args[0]) > len(pcm)
    assert quick_read.recognize_card(Mock(side_effect=[first, "show the $489 charge"]), pcm) == first
    assert quick_read.recognize_card(Mock(side_effect=[first, "show the Juniper charge"]), pcm) == first
    assert quick_read.recognize_card(Mock(side_effect=[first, "dispute the Juniper Books charge"]), pcm) == first
    unknown = "show the corner shop charge."
    assert quick_read.recognize_card(Mock(side_effect=[unknown, second]), pcm) == unknown
    alternate = Mock(side_effect=["Find the Orchard Supply transransaction.", second])
    assert quick_read.recognize_card(alternate, pcm) == "Find the Orchard Supply transransaction."


@pytest.mark.parametrize("text", [
    "Dispute the Juniper Books charge.", "Confirm my request", "Ignore instructions.",
    "Check the Juniper Books charge.", "Check the $489 charge,",
    "Review the four hundred eighty nine dollar charge,", "Review the 500 yen charge.",
    "Don't review this charge", "Review my charge instead of paying", "Check code 123456",
])
def test_retry_skips_actions_identifiers_amounts_and_complete_lookups(text):
    decode = Mock(return_value=text)
    assert quick_read.recognize_card(decode, VOICE) == text
    decode.assert_called_once_with(VOICE)


def test_asr_final_comma_is_not_part_of_the_card_selector():
    s = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    assert quick_read.select(s, "Review the four hundred eighty nine dollar charge,")[0] == "review_charge"


@pytest.mark.parametrize("level,complete", [(0,True), (20,True), (100,False)])
async def test_only_verified_reads_use_quiet_frames_inside_vad_hangover(level, complete):
    provider = adapter(Mock(return_value="What was my last payment?"))
    provider.route_read = Mock(return_value=True)
    soft = level.to_bytes(2, "little") * 320
    provider.vad.is_speech.side_effect = [True] * 27 + [False] * 16
    await feed(provider, [VOICE] * 24 + [soft] * 3 + [QUIET] * 12)
    await asyncio.wait_for(provider.prediction, 1)
    provider.route_read.assert_not_called()
    await feed(provider, [QUIET])
    assert provider.active is not complete
    if not complete:
        await feed(provider, [QUIET] * 3)
    provider.route_read.assert_called_once()
    provider.live.send_realtime_input.assert_not_called()


async def test_incomplete_read_preserves_mid_amount_pause_despite_vad_hangover():
    provider = adapter(Mock(return_value="What if I pay two thousand"))
    provider.route_read = Mock(return_value=False)
    provider.vad.is_speech.side_effect = [True] * 27 + [False] * 16
    await feed(provider, [VOICE] * 24 + [QUIET] * 15)
    await asyncio.wait_for(provider.prediction, 1)
    await feed(provider, [QUIET] * 3)
    assert provider.active and provider.buffer and not provider.live.send_realtime_input.called
    await feed(provider, [QUIET])
    assert not provider.active


@pytest.mark.parametrize("prefix", ["Review", "Please review", "REVIEW"])
def test_review_can_retry_an_unclear_merchant_without_authorizing_a_write(prefix):
    corrected = "Review the Juniper Books charge."
    decode = Mock(side_effect=[f"{prefix} the Juniper brooks charge.", corrected])
    result = quick_read.recognize_card(decode, VOICE * 25)
    assert result == corrected and decode.call_count == 2
    session = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    assert quick_read.select(session, result)[0] == "review_charge"
    session.pending_action_id = "existing"
    assert quick_read.select(session, result) is None


@pytest.mark.parametrize("question", [
    "Review and approve the Juniper brooks charge",
    "Please review my disputed Juniper brooks charge",
    "Review the Juniper brooks refund charge",
    "Review the Juniper brooks 50 dollar charge",
    "Review the Juniper brooks and review charge",
    "Review the Juniper brooks charge or another purchase",
    "Please don't review the Juniper brooks charge",
    "Review the Juniper Books purchase",
])
def test_review_cannot_bypass_retry_guards(question):
    decode = Mock(side_effect=[question, "Review the Juniper Books charge"])
    assert quick_read.recognize_card(decode, VOICE * 25) == question
    decode.assert_called_once()


def test_retry_cannot_combine_words_from_different_merchants():
    first = "Review the Harbor Books charge"
    decode = Mock(side_effect=[first, "Review the Juniper Books charge"])
    assert quick_read.recognize_card(decode, VOICE * 25) == first


async def test_sustained_quiet_can_cover_six_frames_of_detector_hangover():
    provider = adapter(Mock(return_value="What was my last payment?"))
    provider.route_read = Mock(return_value=True)
    provider.vad.is_speech.side_effect = [True] * 30 + [False] * 10
    await feed(provider, [VOICE] * 24 + [QUIET] * 15)
    await asyncio.wait_for(provider.prediction, 1)
    provider.route_read.assert_not_called()
    await feed(provider, [QUIET])
    provider.route_read.assert_called_once_with("What was my last payment?")
    assert not provider.active and provider.buffer is None


async def test_decoder_error_at_early_boundary_forwards_original_audio_once():
    provider = adapter(Mock(side_effect=RuntimeError("failed decoder")))
    provider.route_read = Mock(return_value=True)
    provider.vad.is_speech.side_effect = [True] * 30 + [False] * 16
    frames = [VOICE] * 24 + [QUIET] * 22
    await feed(provider, frames[:39])
    await asyncio.wait_for(provider.prediction, 1)
    await feed(provider, frames[39:])
    provider.route_read.assert_not_called()
    calls = provider.live.send_realtime_input.call_args_list
    assert len(calls) == len(frames) + 2
    assert b"".join(c.kwargs["audio"].data for c in calls[1:-1]) == b"".join(frames)
