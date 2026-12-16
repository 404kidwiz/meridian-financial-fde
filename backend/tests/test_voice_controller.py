"""No audio or credentials leave the test process. Use real Google SDK wire models."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from google.genai import types

from app.api import voice_routes
from app.config import settings
from app.platform_core import orchestrator
from app.platform_core.preview_limits import HourlyLimit
from app.platform_core.state_store import SessionState
from app.voice import gemini_live
from app.voice.session_controller import Call
from app.voice.transport import Browser, Command


# Distinguishable, non-silent 10 ms packets at 24 kHz.
PCM_A = b"ab" * 240
PCM_B = b"cd" * 240


def message(**kw):
    return types.LiveServerMessage(**kw)


def spoken(text):
    return message(server_content={"input_transcription": {"text": text, "finished": True}})


def answer(text):
    return message(
        server_content={
            "output_transcription": {"text": text, "finished": True},
            "model_turn": {
                "parts": [
                    {"inline_data": {"data": data, "mime_type": "audio/pcm;rate=24000"}}
                    for data in (PCM_A, PCM_B)
                ]
            },
            "turn_complete": True,
        }
    )


def tool(cid="fn", name="last_payment", **args):
    return message(tool_call={"function_calls": [{"id": cid, "name": name, "args": args}]})


@pytest.fixture
def call():
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    return call


def events(call):
    result = []
    while not call.browser.queue.empty():
        _, event = call.browser.queue.get_nowait()
        call.browser.queue.task_done()
        result.append(event)
    return result


async def test_sdk_audio_tool_id_and_silent_delta(monkeypatch):
    session = AsyncMock()
    provider = gemini_live.GeminiLive(session)
    await provider.send(Command("begin_audio", {}))
    await provider.send(Command("audio", bytes(640)))
    audio = session.send_realtime_input.call_args.kwargs["audio"]
    assert audio.mime_type == "audio/pcm;rate=16000" and len(audio.data) == 640
    await provider.send(
        Command("result", {"id": "fn", "name": "last_payment", "response": {"answer": "OK"}})
    )
    response = session.send_tool_response.call_args.kwargs["function_responses"]
    assert response.id == "fn" and response.name == "last_payment"
    await provider.send(Command("context", [{"role": "model", "parts": [{"text": "update"}]}]))
    assert not session.send_client_content.call_args.kwargs["turn_complete"]
    for workflow, name in [
        ("personal_loans", "simulate_prepayment"),
        ("credit_cards", "request_dispute"),
    ]:
        cfg = gemini_live.config(workflow, None)
        assert cfg.input_audio_transcription.language_codes == ["en-US"]
        assert cfg.realtime_input_config.automatic_activity_detection.disabled
        # gemini-3.8-live rejects ThinkingConfig at setup (close 1007), so it must be omitted.
        assert cfg.thinking_config is None
        assert cfg.temperature == 0.2 and cfg.max_output_tokens is None
        assert name in {f.name for f in cfg.tools[0].function_declarations}
        assert cfg.session_resumption and cfg.context_window_compression
    monkeypatch.setattr(settings, "gemini_model", "gemini-4-live")
    cfg = gemini_live.config("personal_loans", None)
    assert cfg.thinking_config.thinking_level == types.ThinkingLevel.MINIMAL


async def test_two_turns_and_grounding(call):
    for i in (1, 2):
        await call.message(spoken("Which account?"))
        await call.message(answer("Your account." if i == 1 else "$9,999.00"))
        sent = events(call)
        assert [e if isinstance(e, bytes) else e["type"] for e in sent] == [
            "transcript_partial",
            "transcript_final",
            "transcript_partial",
            "audio_start",
            PCM_A,
            PCM_B,
            "transcript_final",
            "turn_complete",
        ]
        assert sent[-1]["generation"] == i
        assert sent[-1]["grounding_warning"] == (i == 2)
        assert call.timer is None


@pytest.mark.parametrize("order", ["cancel_interrupt", "interrupt_cancel", "text"])
async def test_cancel_slow_lookup_and_replace_intent(call, monkeypatch, order):
    started = asyncio.Event()
    canceled = asyncio.Event()

    async def slow(session, turn, message, **kwargs):
        started.set()
        try:
            await asyncio.sleep(1.5)
        except asyncio.CancelledError:
            canceled.set()
            # Simulate a connector that still returns a late answer.
        return [turn.event(t) for t in ("calculation", "pending_action", "status")]

    monkeypatch.setattr(orchestrator, "execute", slow)
    await call.message(spoken("What was my last payment?"))
    await call.message(tool())
    await asyncio.wait_for(started.wait(), 1)
    await call.message(answer("Unverified preamble."))
    assert not call.reply.audio and not call.reply.assistant
    assert call.timer is None
    cancel = message(tool_call_cancellation={"ids": ["fn"]})
    interrupt = message(server_content={"interrupted": True})
    if order == "text":
        await orchestrator.begin_turn(call.session)
        await call.delta({"kind": "text_start"})
        await call.delta({"kind": "text_done"})
    else:
        for msg in [cancel, interrupt] if order == "cancel_interrupt" else [interrupt, cancel]:
            await call.message(msg)
    await asyncio.wait_for(canceled.wait(), 1)
    await call.message(answer("stale"))
    assert call.queue.empty()
    sent = events(call)
    assert [e["type"] for e in sent] == ["transcript_partial", "transcript_final", "interrupt_flush"]
    assert call.session.generation == 2
    if order != "text":
        await call.message(spoken("Early payoff instead"))
        await call.message(answer("New answer"))
        assert events(call)[-1]["generation"] == 3
    await call.close()


async def test_pause_and_read_ticket_once(call):
    await call.control({"type": "verification", "paused": True})
    call.audio(bytes(640))
    delta = {"ticket_id": "SR-106", "code": "123456"}
    await call.delta(delta)
    assert call.queue.qsize() == 1
    assert "123456" not in str(call.queue.get_nowait())
    await call.control({"type": "verification", "paused": False})
    readback = call.queue.get_nowait()
    assert readback.kind == "readback" and "SR-106" in str(readback.data)
    await call.message(answer("Ticket SR-106"))
    await call.delta(delta)
    assert call.queue.get_nowait().kind == "context" and call.queue.empty()


async def test_response_timer_never_hangs_up_idle_and_ignores_stale_callback(call, monkeypatch):
    loop = asyncio.get_running_loop()
    callbacks = []

    def timer(seconds, callback):
        assert seconds == 8
        callbacks.append(callback)
        return Mock()

    with monkeypatch.context() as scoped:
        scoped.setattr(loop, "call_later", timer)
        assert call.timer is None
        await call.message(spoken("Test"))
        await call.flush()
        await call.message(spoken("Question"))
        callbacks[0]()
        assert call.ready
        callbacks[1]()
        assert call.reason == "stalled" and not call.ready
    await call.close()


class FakeLive:
    def __init__(self):
        self.sent = asyncio.Queue()
        self.frames = asyncio.Queue()

    async def send(self, command):
        await self.sent.put(command)

    async def messages(self):
        while True:
            frame = await self.frames.get()
            if isinstance(frame, Exception):
                raise frame
            yield frame


async def next_event(call):
    _, event = await asyncio.wait_for(call.browser.queue.get(), 1)
    call.browser.queue.task_done()
    return event


@pytest.mark.parametrize("fail_fresh", [False, True])
async def test_goaway_stale_handle_then_one_clean_setup(call, monkeypatch, fail_fresh, caplog):
    attempts = []
    provider = FakeLive()

    @asynccontextmanager
    async def connect(workflow, handle):
        attempts.append(handle)
        if handle or (fail_fresh and len(attempts) > 1):
            raise ConnectionError("sensitive upstream failure")
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        await provider.frames.put(
            message(session_resumption_update={"new_handle": "secret-handle", "resumable": True})
        )
        await provider.frames.put(message(go_away={}))
        received = [await next_event(call) for _ in range(3)]
        assert attempts == [None, "secret-handle", None]
        assert [e["type"] for e in received] == ["status", "status", "error" if fail_fresh else "ready"]
        assert "secret" not in str(received) and "sensitive" not in str(received)
        assert "sensitive upstream failure" not in caplog.text
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize("watchdog", [True, False])
async def test_silent_result_keeps_verified_text_and_reconnects_once(call, monkeypatch, watchdog):
    async def execute(session, turn, *args, **kwargs):
        return [turn.event("delta", text="Verified answer")]

    monkeypatch.setattr(orchestrator, "execute", execute)
    provider = FakeLive()
    if watchdog:
        monkeypatch.setattr("app.voice.session_controller.RETRY_SPEECH_TIMEOUT", 0.15)

    @asynccontextmanager
    async def connect(*args):
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        await next_event(call)
        await provider.frames.put(spoken("Payment?"))
        await provider.frames.put(tool())
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "context"
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "result"
        await provider.frames.put(message(server_content={"turn_complete": True}))
        readback = await asyncio.wait_for(provider.sent.get(), 1)
        assert readback.kind == "readback" and "Verified answer" in str(readback.data)
        # A second silent completion and a readback that never returns both
        # retire the upstream. Never commit an unverified partial transcript.
        deadline = call.timer.when()
        if watchdog:
            await call.message(message(server_content={"output_transcription": {"text": "Partial"}}))
            assert call.timer.when() == pytest.approx(deadline, abs=0.005, rel=0)
        else:
            call.reply.assistant = "Partial"
        if not watchdog:
            await provider.frames.put(message(server_content={"turn_complete": True}))
        async with asyncio.timeout(1):
            sent = [await next_event(call) for _ in range(6 + int(watchdog))]
        assert sent[-4]["text"] == "Verified answer"
        assert sent[-3]["text_only"] is True
        assert [e["type"] for e in sent[-3:]] == ["turn_complete", "status", "ready"]
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "context"
        assert provider.sent.empty()
        if watchdog:
            await provider.frames.put(spoken("Hello"))
            await provider.frames.put(answer("Hello"))
            while (event := await next_event(call)) != PCM_A:
                assert event["type"] != "error"
            assert not call.recovered_silence
        else:
            await provider.frames.put(spoken("Hello"))
            await provider.frames.put(message(server_content={"turn_complete": True}))
            assert (await next_event(call))["type"] == "transcript_partial"
            assert (await next_event(call))["type"] == "transcript_final"
            assert (await next_event(call))["type"] == "error"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@asynccontextmanager
async def stalled_payment(call, monkeypatch, *, reject=False, slow_close=False, gate=None):
    """A verified result was delivered, but the provider never finished the turn."""
    first, fresh = FakeLive(), FakeLive()
    closed = asyncio.Event()
    attempts = []

    @asynccontextmanager
    async def connect(workflow, handle):
        attempts.append(handle)
        if len(attempts) == 1:
            try:
                yield first
            finally:
                try:
                    if slow_close:
                        await asyncio.sleep(10)
                finally:
                    closed.set()
            return
        if reject or len(attempts) > 2:
            raise ConnectionError("private setup failure")
        if gate:
            await gate.wait()
        yield fresh

    async def execute(session, turn, *args, **kwargs):
        return [turn.event("calculation", kind="result"), turn.event("delta", text="Verified answer")]

    dispatch = AsyncMock(side_effect=execute)
    monkeypatch.setattr(orchestrator, "execute", dispatch)
    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr("app.voice.session_controller.ANSWER_TIMEOUT", 0.1)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        await first.frames.put(
            message(session_resumption_update={"new_handle": "old", "resumable": True})
        )
        await first.frames.put(spoken("What was my last payment?"))
        await first.frames.put(tool())
        assert (await asyncio.wait_for(first.sent.get(), 1)).kind == "context"
        result = await asyncio.wait_for(first.sent.get(), 1)
        assert result.kind == "result" and result.data["name"] == "last_payment"
        assert call.reply.result_sent is not None
        assert [e["type"] for e in events(call)] == [
            "transcript_partial",
            "transcript_final",
            "calculation",
        ]
        yield first, fresh, result.generation
        dispatch.assert_awaited_once()
        assert attempts == [None, None]  # No resume of an unfinished function call.
        assert first.sent.empty() and fresh.sent.empty()
        assert not events(call)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.wait_for(call.close(), 2)
        assert closed.is_set()


@pytest.mark.parametrize("slow_close", [False, True])
async def test_stalled_payment_preserves_generation_and_reads_once(call, monkeypatch, slow_close):
    async with stalled_payment(call, monkeypatch, slow_close=slow_close) as (_, fresh, generation):
        async with asyncio.timeout(1):
            status, ready = await next_event(call), await next_event(call)
            assert status["type"] == "status" and status["phase"] == "reconnecting"
            assert ready["type"] == "ready"
            assert status["preserve_generation"] == ready["preserve_generation"] == generation
            assert (await fresh.sent.get()).kind == "context"
            readback = await fresh.sent.get()
            assert readback.kind == "readback" and readback.generation == generation
            assert "Verified answer" in str(readback.data)
        await fresh.frames.put(answer("Verified answer"))
        partial, start, a, b, final, done = [await next_event(call) for _ in range(6)]
        assert partial["type"] == "transcript_partial" and start["type"] == "audio_start"
        assert (a, b) == (PCM_A, PCM_B)
        assert final["type"] == "transcript_final" and final["text"] == "Verified answer"
        assert done["type"] == "turn_complete" and done["text_only"] is False
        assert start["generation"] == final["generation"] == done["generation"] == generation


@pytest.mark.parametrize("audio_arrives", [False, True])
async def test_recovered_read_deadline_tracks_pcm_not_transcript(call, monkeypatch, audio_arrives):
    monkeypatch.setattr("app.voice.session_controller.FIRST_SPEECH_TIMEOUT", 0.01)
    monkeypatch.setattr("app.voice.session_controller.RETRY_SPEECH_TIMEOUT", 0.15)
    async with stalled_payment(call, monkeypatch) as (_, fresh, generation):
        monkeypatch.setattr("app.voice.session_controller.ANSWER_TIMEOUT", 2)
        assert (await next_event(call))["phase"] == "reconnecting"
        assert (await next_event(call))["type"] == "ready"
        assert (await fresh.sent.get()).kind == "context"
        assert (await fresh.sent.get()).kind == "readback"
        deadline = call.timer.when()
        await fresh.frames.put(message(server_content={"output_transcription": {"text": "Part"}}))
        assert (await next_event(call))["type"] == "transcript_partial"
        assert call.timer.when() == pytest.approx(deadline, abs=0.005, rel=0)
        if audio_arrives:
            frame = answer("ial")
            frame.server_content.turn_complete = False
            await fresh.frames.put(frame)
            assert (await next_event(call))["type"] == "transcript_partial"
            assert (await next_event(call))["type"] == "audio_start"
            assert [await next_event(call), await next_event(call)] == [PCM_A, PCM_B]
            assert call.timer.when() > deadline + 1
            await fresh.frames.put(message(server_content={"turn_complete": True}))
        async with asyncio.timeout(0.7):
            final, done = await next_event(call), await next_event(call)
            assert final["text"] == ("Partial" if audio_arrives else "Verified answer")
            assert done["generation"] == generation and done["text_only"] is not audio_arrives
            if not audio_arrives:
                assert (await next_event(call))["type"] == "error"


async def test_stalled_payment_setup_rejection_keeps_verified_text_once(call, monkeypatch):
    async with stalled_payment(call, monkeypatch, reject=True) as (_, _, generation):
        status, final, done, error = [await next_event(call) for _ in range(4)]
        assert status["phase"] == "reconnecting" and status["preserve_generation"] == generation
        assert final["type"] == "transcript_final" and final["text"] == "Verified answer"
        assert done["type"] == "turn_complete" and done["text_only"] is True
        assert final["generation"] == done["generation"] == generation
        assert error["type"] == "error" and "private" not in str(error)


async def test_provider_disconnect_after_verified_read_keeps_only_the_answer(call, monkeypatch):
    async with stalled_payment(call, monkeypatch) as (first, fresh, generation):
        call.timer_for(None)  # Only the disconnect can trigger recovery.
        await first.frames.put(ConnectionError("upstream disconnected"))
        async with asyncio.timeout(2):
            status, ready = await next_event(call), await next_event(call)
            assert status["type"] == "status" and status["phase"] == "reconnecting"
            assert status["preserve_generation"] == ready["preserve_generation"] == generation
            assert (await fresh.sent.get()).kind == "context"
            readback = await fresh.sent.get()
            assert readback.kind == "readback" and readback.generation == generation
            assert "Verified answer" in str(readback.data)
            await fresh.frames.put(answer("Verified answer"))
            received = [await next_event(call) for _ in range(6)]
        assert [e for e in received if isinstance(e, bytes)] == [PCM_A, PCM_B]
        assert received[-1]["type"] == "turn_complete" and received[-1]["generation"] == generation
        assert not call.reply


@pytest.mark.parametrize("disconnect", [False, True])
async def test_stalled_payment_after_pcm_never_replays(call, monkeypatch, disconnect):
    async with stalled_payment(call, monkeypatch) as (first, fresh, _):
        partial = answer("Partial")
        partial.server_content.turn_complete = False
        await first.frames.put(partial)
        if disconnect:
            await first.frames.put(ConnectionError("upstream disconnected"))
        transcript, start, a, b, flush, status, ready = [await next_event(call) for _ in range(7)]
        assert transcript["type"] == "transcript_partial" and start["type"] == "audio_start"
        assert (a, b) == (PCM_A, PCM_B)
        assert flush["type"] == "interrupt_flush"
        assert flush["source"] == ("controller" if disconnect else "audio_stall")
        assert status["phase"] == "reconnecting" and ready["type"] == "ready"
        assert "preserve_generation" not in status and "preserve_generation" not in ready
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        assert call.reply is None and call.queue.empty()


async def test_verification_while_reconnecting_discards_payment_readback(call, monkeypatch):
    gate = asyncio.Event()
    async with stalled_payment(call, monkeypatch, gate=gate) as (_, fresh, generation):
        assert (await next_event(call))["preserve_generation"] == generation
        await call.control({"type": "verification", "paused": True})
        assert (await next_event(call))["source"] == "verification"
        gate.set()
        ready = await next_event(call)
        assert ready["type"] == "ready" and "preserve_generation" not in ready
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        assert call.paused and call.reply is None and call.queue.empty()


async def test_silent_post_tool_turn_recovers_in_session_with_audio(call, monkeypatch):
    async def execute(session, turn, *args, **kwargs):
        return [turn.event("delta", text="Verified answer")]

    monkeypatch.setattr(orchestrator, "execute", execute)
    provider = FakeLive()

    @asynccontextmanager
    async def connect(*args):
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        await provider.frames.put(spoken("Payment?"))
        await provider.frames.put(tool())
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "context"
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "result"
        await provider.frames.put(message(server_content={"turn_complete": True}))
        readback = await asyncio.wait_for(provider.sent.get(), 1)
        assert readback.kind == "readback" and "Verified answer" in str(readback.data)
        await provider.frames.put(answer("Verified answer"))
        received = []
        while len(received) < 10:
            ev = await next_event(call)
            received.append(ev)
            if isinstance(ev, dict) and ev["type"] == "turn_complete":
                break
        assert any(isinstance(ev, bytes) for ev in received)
        assert received[-1]["type"] == "turn_complete" and call.ready
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_ticket_readback_rejects_unexpected_tool_call(call):
    await call.delta({"ticket_id": "SR-106"})
    assert call.queue.get_nowait().kind == "context"
    assert call.queue.get_nowait().kind == "readback"
    await call.message(tool(name="request_prepayment", currency="USD", raw_amount_text="$2,000"))
    assert call.rotate.is_set() and not call.reply.calls
    assert call.queue.empty() and not call.session.pending_action_id
    await call.close()


async def test_silent_retry_rejects_unexpected_tool_call(call, monkeypatch):
    async def execute(session, turn, *args, **kwargs):
        return [turn.event("delta", text="Verified answer")]

    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(spoken("Payment?"))
    await call.message(tool())
    assert (await asyncio.wait_for(call.queue.get(), 1)).kind == "result"
    await call.message(message(server_content={"turn_complete": True}))
    assert (await asyncio.wait_for(call.queue.get(), 1)).kind == "readback"
    await call.message(
        tool(cid="bad", name="request_prepayment", currency="USD", raw_amount_text="$2,000")
    )
    assert not call.ready and call.rotate.is_set()
    assert call.queue.empty() and not call.session.pending_action_id
    await call.close()


async def test_settled_read_only_projection_uses_short_stability_window(call, client, monkeypatch):
    import time

    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.5)
    monkeypatch.setattr("app.voice.session_controller.SETTLED_TRANSCRIPT_TIMEOUT", 0.04)
    await call.message(
        message(
            server_content={
                "input_transcription": {"text": "What if I pay five thousand dollars extra?"}
            }
        )
    )
    call.endpoint = time.monotonic()
    call.reply.last_transcript = call.endpoint
    await call.message(tool(name="simulate_prepayment", currency="USD", raw_amount_text="$5,000"))
    # Only the input stability window is under test. A simulated connector
    # can take another 300 ms after the transcript has already been accepted.
    await asyncio.wait_for(call.reply.final_input.wait(), 0.35)
    cmd = await asyncio.wait_for(call.queue.get(), 1)
    assert cmd.data["response"]["calculations"][0]["amount_cents"] == 500000
    assert call.reply.timings["transcript_wait"] < 350
    await call.close()


@pytest.mark.parametrize("mode", ["late", "missing", "rupees", "mismatch"])
async def test_amount_requires_matching_final_input(call, client, monkeypatch, mode):
    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.05)
    await call.message(message(server_content={"input_transcription": {"text": "What if I pay "}}))
    await call.message(tool(name="simulate_prepayment", currency="USD", raw_amount_text="$2,000"))
    await asyncio.sleep(0)
    assert call.queue.empty() and call.session.revision == 0
    if mode != "missing":
        await call.message(
            spoken({"late": "$2,000", "rupees": "2,000 rupees", "mismatch": "$5,000"}[mode])
        )
    result = await asyncio.wait_for(call.queue.get(), 2)
    if mode == "late":
        assert result.data["response"]["calculations"][0]["amount_cents"] == 200000
    else:
        assert "USD" in result.data["response"]["answer"]
        assert call.session.last_scenario is None and call.session.pending_action_id is None
    await call.close()


@pytest.mark.parametrize("kind", ["unflagged", "interim", "unfinished", "late_currency"])
async def test_voice_transcription_boundary(call, client, monkeypatch, kind):
    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.05)
    key = "interim_input_transcription" if kind == "interim" else "input_transcription"
    fields = {"text": "What if I pay $2,000"}
    if kind == "unfinished":
        fields["finished"] = False
    await call.message(message(server_content={key: fields}))
    await call.message(tool(name="simulate_prepayment", currency="USD", raw_amount_text="$2,000"))
    if kind == "late_currency":
        await asyncio.sleep(0.01)
        await call.message(message(server_content={"input_transcription": {"text": " rupees"}}))
    result = await asyncio.wait_for(call.queue.get(), 2)
    response = result.data["response"]
    if kind == "unflagged":
        assert response["calculations"][0]["amount_cents"] == 200000
    else:
        assert "USD" in response["answer"]
        assert call.session.last_scenario is None
    assert call.session.pending_action_id is None
    await call.close()


@pytest.mark.parametrize(
    "name,text",
    [
        ("review_request", "Yes"),
        ("escalate_to_agent", "Connect me to an agent"),
        ("request_dispute", "Dispute the charge"),
        ("request_prepayment", "Please prepay $2,000"),
    ],
)
async def test_unfinished_speech_never_dispatches_an_action(call, monkeypatch, name, text):
    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.04)
    execute = AsyncMock()
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(
        message(server_content={"input_transcription": {"text": text, "finished": False}})
    )
    await call.message(tool(name=name))
    result = await asyncio.wait_for(call.queue.get(), 1)
    assert "Incomplete request" in result.data["response"]["error"]
    execute.assert_not_awaited()
    assert not call.session.pending_action_id
    await call.close()


async def test_both_compound_cards_reach_voice(call, client):
    await call.message(spoken("Why did my payment increase and what if I pay $5,000 extra?"))
    await call.message(tool(name="compare_payment", currency="USD", raw_amount_text="$5,000"))
    result = await asyncio.wait_for(call.queue.get(), 3)
    calculations = result.data["response"]["calculations"]
    assert len(calculations) == 2 and calculations[1]["kind"] == "scenario_comparison"
    await call.close()


@pytest.mark.parametrize("order", ["old_first", "new_first", "sequential"])
async def test_interrupted_lookup_cannot_return_in_new_generation(call, client, order):
    await call.message(spoken("Show failed payments"))
    await call.message(message(server_content={"interrupted": True}))
    await call.message(spoken("Actually, am I eligible for early payoff?"))
    calls = [
        {"name": "early_payoff", "id": "new", "args": {}},
        {"name": "failed_payments", "id": "stale", "args": {}},
    ]
    if order == "old_first":
        calls.reverse()
    if order == "sequential":
        await call.message(tool("new", "early_payoff"))
        first = await asyncio.wait_for(call.queue.get(), 3)
        await call.message(tool("stale", "failed_payments"))
    else:
        await call.message(message(tool_call={"function_calls": calls}))
        first = await asyncio.wait_for(call.queue.get(), 3)
    second = await asyncio.wait_for(call.queue.get(), 3)
    results = {cmd.data["id"]: cmd.data["response"] for cmd in (first, second)}
    assert "error" in results["stale"]
    assert results["new"]["calculations"][0]["kind"] == "eligibility"
    assert [e["kind"] for e in events(call) if e["type"] == "calculation"] == ["eligibility"]
    assert call.session.revision == 1
    await call.close()


async def test_provider_cannot_add_an_unasked_rate_explanation(call, client):
    await call.message(spoken("What if I pay $5,000 extra? Compare both choices."))
    await call.message(tool(name="compare_payment", currency="USD", raw_amount_text="$5,000"))
    cmd = await asyncio.wait_for(call.queue.get(), 3)
    assert cmd.data["name"] == "compare_payment"
    assert [c["kind"] for c in cmd.data["response"]["calculations"]] == ["scenario_comparison"]
    await call.close()


@pytest.mark.parametrize("old_projection", [True, False])
async def test_barge_in_selects_after_final_input_across_tool_types(call, client, old_projection):
    old, new = (
        ("simulate_prepayment", "failed_payments")
        if old_projection
        else ("failed_payments", "simulate_prepayment")
    )
    amount = {"raw_amount_text": "$2,000", "currency": "USD"}
    await call.message(spoken("What if $2,000?" if old_projection else "Show failed payments"))
    await call.message(message(server_content={"interrupted": True}))
    await call.message(
        message(server_content={"input_transcription": {"text": "Actually, ", "finished": False}})
    )
    await call.message(tool("old", old, **(amount if old_projection else {})))
    await call.message(tool("new", new, **({} if old_projection else amount)))
    await asyncio.sleep(0)
    assert call.queue.empty() and call.session.revision == 0
    await call.message(spoken("show failed payments" if old_projection else "what if $2,000 extra?"))
    commands = [await asyncio.wait_for(call.queue.get(), 3) for _ in range(2)]
    responses = {cmd.data["id"]: cmd.data["response"] for cmd in commands}
    assert "error" in responses["old"]
    kind = "failed_payments" if old_projection else "scenario_comparison"
    assert responses["new"]["calculations"][0]["kind"] == kind
    assert [e["kind"] for e in events(call) if e["type"] == "calculation"] == [kind]
    assert call.session.revision == 1
    await call.close()


async def test_unfinished_replacement_expires_without_dispatch(call, client, monkeypatch):
    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.02)
    await call.message(spoken("What was my last payment?"))
    await call.message(message(server_content={"interrupted": True}))
    await call.message(
        message(server_content={"input_transcription": {"text": "Actually", "finished": False}})
    )
    await call.message(tool("old", "last_payment"))
    result = await asyncio.wait_for(call.queue.get(), 1)
    assert "error" in result.data["response"]
    assert call.session.revision == 0 and not call.session.last_scenario
    assert not any(e["type"] == "calculation" for e in events(call))
    await call.close()


@pytest.mark.parametrize("failure", ["transient", "persistent", "rejected"])
async def test_initial_setup_retries_only_transient_failures(call, monkeypatch, failure, caplog):
    attempts = []
    provider = FakeLive()

    @asynccontextmanager
    async def connect(workflow, handle):
        attempts.append(handle)
        if failure == "rejected":
            error = ValueError("private provider detail")
            error.rcvd = Mock(code=1007)
            raise error
        if len(attempts) == 1 or failure == "persistent":
            raise ConnectionError("private provider detail")
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        if failure != "rejected":
            assert (await next_event(call))["phase"] == "reconnecting"
        event = await next_event(call)
        assert event["type"] == ("ready" if failure == "transient" else "error")
        assert attempts == ([None] if failure == "rejected" else [None, None])
        assert "private provider detail" not in caplog.text + str(event)
        if failure == "rejected":
            assert "code=1007" in caplog.text and "rejected" in event["message"]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_immediate_drops_exhaust_one_fresh_setup(call, monkeypatch):
    attempts = []

    class BrokenLive(FakeLive):
        async def messages(self):
            yield message(go_away={})

    @asynccontextmanager
    async def connect(workflow, handle):
        attempts.append(handle)
        yield BrokenLive()

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        sent = [await next_event(call) for _ in range(4)]
        assert [event["type"] for event in sent] == ["ready", "status", "ready", "error"]
        assert attempts == [None, None]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_watchdog_refreshes_during_playback_and_expires_if_pcm_stalls(call, monkeypatch):
    callbacks = []

    def capture(seconds, cb):
        assert seconds == 8
        callbacks.append(cb)
        return Mock()

    partial = answer("Part of a sentence")
    partial.server_content.turn_complete = False
    with monkeypatch.context() as scoped:
        scoped.setattr(asyncio.get_running_loop(), "call_later", capture)
        await call.message(partial)
        assert call.reply.audio and call.timer
        first = callbacks[-1]
        await call.message(partial)
        first()
        assert call.ready and not call.rotate.is_set()
        callbacks[-1]()
        assert not call.ready and call.reason == "stalled"
    await call.close()
    assert "turn_complete" not in {e["type"] for e in events(call) if isinstance(e, dict)}


async def test_provider_flush_clears_watchdog_and_names_source(call):
    await call.message(spoken("Check my payments"))
    await call.message(message(server_content={"interrupted": True}))
    assert call.reply is None and call.timer is None
    event = events(call)[-1]
    assert event["type"] == "interrupt_flush" and event["source"] == "provider"
    await call.close()


async def test_speech_gate_preserves_onset_and_ignores_short_pauses():
    remote = AsyncMock()
    provider = gemini_live.GeminiLive(remote)
    provider.vad = Mock()
    # A spike, silence, speech, mid-amount pause, speech and final silence.
    classification = [True] + [False] * 12 + [True] * 3 + [False] * 12 + [True] + [False] * 20
    provider.vad.is_speech.side_effect = classification
    frames = [bytes([n]) * 640 for n in range(len(classification))]
    for n, frame in enumerate(frames):
        await provider.send(Command("audio", frame))
        if n < 15:
            assert not remote.send_realtime_input.called
    sent = [call.kwargs for call in remote.send_realtime_input.call_args_list]
    assert list(sent[0]) == ["activity_start"] and list(sent[-1]) == ["activity_end"]
    assert [item["audio"].data for item in sent[1:-1]] == frames[6:-4]
    assert not provider.active and not provider.manual


async def test_push_to_talk_uses_explicit_boundaries_in_silence():
    remote = AsyncMock()
    provider = gemini_live.GeminiLive(remote)
    for kind in ["audio", "begin_audio", "begin_audio", "audio", "end_audio", "end_audio"]:
        await provider.send(Command(kind, bytes(640) if kind == "audio" else {}))
    assert [list(c.kwargs) for c in remote.send_realtime_input.call_args_list] == [
        ["activity_start"],
        ["audio"],
        ["audio"],
        ["activity_end"],
    ]
    tail = remote.send_realtime_input.call_args_list[-2].kwargs["audio"]
    assert tail.data == bytes(6400) and tail.mime_type == "audio/pcm;rate=16000"
    assert not provider.active and not provider.preroll


async def test_watchdog_recovers_stalled_pcm_without_false_completion(call, monkeypatch):
    provider = FakeLive()

    @asynccontextmanager
    async def connect(*_):
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr("app.voice.session_controller.ANSWER_TIMEOUT", 0.04)
    task = asyncio.create_task(call.run())
    try:
        await next_event(call)
        partial = answer("Partial answer")
        partial.server_content.turn_complete = False
        await provider.frames.put(partial)
        received = []
        while len(received) < 10:
            event = await next_event(call)
            if isinstance(event, dict):
                received.append(event)
                if event["type"] == "ready":
                    break
        assert [e["type"] for e in received][-3:] == ["interrupt_flush", "status", "ready"]
        assert received[-3]["source"] == "audio_stall"
        assert all(e["type"] != "turn_complete" for e in received)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_early_read_signal_does_not_split_sustained_speech():
    remote = AsyncMock()
    provider = gemini_live.GeminiLive(remote)
    provider.vad = Mock()
    # A normal utterance includes a short pause between amount and currency.
    frames = [True] * 40 + [False] * 15 + [True] * 15 + [False] * 16
    provider.vad.is_speech.side_effect = frames
    hints = []
    for index, speech in enumerate(frames):
        await provider.audio(b"\x00\x04" * 320 if speech else bytes(640))
        if provider.preparing:
            hints.append(index)
    assert hints == [49, 79]
    calls = [c.kwargs for c in remote.send_realtime_input.call_args_list]
    assert sum("activity_start" in c for c in calls) == 1
    assert sum("activity_end" in c for c in calls) == 1
    assert "activity_end" in calls[-1]
    assert not provider.active


async def test_voice_timings_are_numeric_and_isolated_per_turn(call, client):
    await call.message(spoken("When was my last payment?"))
    await call.message(tool())
    await asyncio.wait_for(call.queue.get(), 3)
    await call.message(answer("The last payment is on screen."))
    metrics = events(call)[-1]["voice_ms"]
    assert metrics["dispatch"] > 0
    assert metrics["transcript_wait"] >= 0
    assert all(type(value) in (float, int) and value >= 0 for value in metrics.values())
    await call.message(spoken("Can you clarify?"))
    await call.message(answer("Please ask about your loan."))
    assert "dispatch" not in events(call)[-1]["voice_ms"]
    await call.close()


async def test_unverified_repeat_is_withheld_until_fresh_readback(call, client):
    await call.message(spoken("Is there a penalty if I pay off my loan now?"))
    await call.message(answer("An unverified $999 penalty."))
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "no early payoff penalty" in str(cmd.data)
    received = events(call)
    assert any(e.get("kind") == "eligibility" for e in received)
    assert "unverified" not in str(received)
    assert not any(e["type"] in ("turn_complete", "audio_start") for e in received)
    await call.message(answer("There is no early payoff penalty."))
    done = events(call)
    assert sum(e == PCM_A for e in done) == 1
    assert done[-1]["type"] == "turn_complete" and not done[-1]["grounding_warning"]
    await call.close()


async def test_verified_direct_card_lookup_can_recover_before_first_speech_only(call, client):
    call.session.workflow_id = "credit_cards"
    call.session.active_account_id = "CC-4519"
    reply = await call.begin()
    assert call.route_read("Check the Harbor Market purchase.")
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "pending" in str(cmd.data)
    assert reply.direct_read and reply.verified_read and not call.session.pending_action_id
    assert not call.can_restore(reply)
    reply.result_sent = asyncio.get_running_loop().time()
    assert call.can_restore(reply)
    reply.audio = True
    assert not call.can_restore(reply)
    await call.close()


@pytest.mark.parametrize("settled", [False, True])
async def test_skipped_card_read_discards_unverified_speech_until_fresh_charge(call, client, settled):
    call.session.workflow_id = "credit_cards"
    call.session.active_account_id = "CC-4519"
    question = spoken("Check the Harbor Market purchase.")
    if settled:
        question.server_content.input_transcription.finished = None
    await call.message(question)
    if settled:
        call.reply.last_transcript -= 1
    await call.message(answer("Unverified. This posted yesterday."))
    received = events(call)
    assert all(isinstance(e, dict) and e["type"] != "audio_start" for e in received)
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "pending" in str(cmd.data)
    received.extend(events(call))
    assert "Unverified" not in str(received)
    assert all(isinstance(e, dict) and e["type"] != "pending_action" for e in received)
    [charge] = [e for e in received if e["type"] == "calculation"]
    assert charge["merchant"] == "Harbor Market" and charge["status"] == "pending"
    assert charge["amount_cents"] == 7250 and not call.session.pending_action_id
    await call.message(answer("This charge is pending."))
    done = events(call)
    assert [e for e in done if isinstance(e, bytes)] == [PCM_A, PCM_B]
    assert done[-1]["type"] == "turn_complete" and done[-1]["refreshed"]
    assert call.reply is None and call.queue.empty()
    await call.close()


async def test_card_interim_withholds_preamble_but_allows_the_actual_tool(call, client):
    call.session.workflow_id = "credit_cards"
    call.session.active_account_id = "CC-4519"
    partial = spoken("Show the Juniper Books charge")
    partial.server_content.input_transcription.finished = False
    await call.message(partial)
    early = answer("Unverified.")
    early.server_content.turn_complete = False
    await call.message(early)
    assert not call.reply.audio and not call.reply.input_done and call.queue.empty()
    assert all(isinstance(e, dict) and e.get("role") != "assistant" for e in events(call))
    await call.message(spoken("."))
    await call.message(tool(name="review_charge", raw_amount_text="", currency="USD"))
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "result"
    assert cmd.data["response"]["calculations"][0]["amount_cents"] == 2750
    [charge] = [e for e in events(call) if e["type"] == "calculation"]
    assert charge["merchant"] == "Juniper Books"
    await call.message(answer("This charge is posted."))
    sent = events(call)
    assert PCM_A in sent and not sent[-1]["refreshed"]
    await call.close()


@pytest.mark.parametrize(
    "question",
    [
        "Dispute the Juniper Books charge.",
        "Confirm my dispute.",
        "Show the Harbor Books purchase.",
        "Review the $45 or $489 charge.",
        "",
    ],
)
async def test_skipped_card_tool_cannot_invent_a_charge_or_action(call, monkeypatch, question):
    call.session.workflow_id = "credit_cards"
    call.session.active_account_id = "CC-4519"
    execute = AsyncMock()
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(spoken(question))
    await call.message(answer("Unverified. I filed the dispute."))
    sent = events(call)
    assert PCM_A not in sent and PCM_B not in sent
    assert "Unverified" not in str(sent)
    assert sent[-2]["text"] == "Could you repeat your question in English?"
    assert sent[-1]["type"] == "turn_complete" and not sent[-1]["text_only"]
    assert call.reply is None and call.queue.empty() and not call.session.pending_action_id
    execute.assert_not_called()
    await call.close()


async def test_skipped_foreign_tool_withholds_conversion_and_invalidates_old_scenario(call, client):
    call.session.last_scenario = {"amount_cents": 500000, "strategy": "reduce_payment"}
    await call.message(spoken("Twenty thousand rupees extra, would that reduce my tenure?"))
    await call.message(answer("That's $240."))
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "USD" in str(cmd.data)
    assert call.session.last_scenario is None and call.session.currency == "awaiting_usd"
    assert call.session.currency_strategy == "reduce_term"
    withheld = events(call)
    assert "$240" not in str(withheld)
    assert not any(isinstance(e, bytes) or e["type"] == "calculation" for e in withheld)
    await call.message(answer("What amount in US dollars should I use?"))
    assert events(call)[-1]["refreshed"]
    await call.close()


@pytest.mark.parametrize("unsafe", ["That's about $240. Shall I use it?", "Yes, I've submitted it.", ""])
async def test_only_verified_currency_prompt_reaches_playback(call, client, unsafe):
    await call.message(spoken("What if I pay twenty thousand rupees?"))
    await call.message(tool(name="clarify_currency"))
    assert "USD" in (await asyncio.wait_for(call.queue.get(), 2)).data["response"]["answer"]
    assert any(e["type"] == "delta" and "USD" in e["text"] for e in events(call))
    await call.message(answer(unsafe))
    received = events(call)
    assert all(isinstance(e, dict) and e["type"] != "audio_start" for e in received)
    assert all(not unsafe or unsafe not in str(e) for e in received)
    assert received[-1]["text_only"] and "USD" in received[-2]["text"]
    await call.close()


async def test_spoken_usd_question_waits_for_complete_transcript_and_plays_once(call, client):
    await call.message(spoken("Twenty thousand rupees extra?"))
    await call.message(tool(name="clarify_currency"))
    await asyncio.wait_for(call.queue.get(), 2)
    start = answer("What amount in U.S. ")
    start.server_content.turn_complete = False
    await call.message(start)
    assert not any(isinstance(e, bytes) for e in events(call))
    end = answer("dollars should I use?")
    end.server_content.generation_complete = True
    end.server_content.turn_complete = False
    await call.message(end)
    await call.message(message(server_content={"turn_complete": True}))
    output = events(call)
    assert [e for e in output if isinstance(e, bytes)] == [PCM_A + PCM_B + PCM_A + PCM_B]
    assert not output[-1]["text_only"]
    await call.close()


async def test_skipped_followup_recomputes_only_an_explicit_read_only_amount(call, client):
    call.session.currency = "awaiting_usd"
    call.session.currency_strategy = "reduce_term"
    await call.message(spoken("What if I pay $2,000 instead?"))
    await call.message(answer("It saves ten months."))
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "ten months" not in str(cmd.data)
    received = events(call)
    assert not any(isinstance(e, bytes) for e in received)
    card = next(e for e in received if e["type"] == "calculation")
    assert card["amount_cents"] == 200000 and card["strategy"] == "reduce_term"
    assert card["reduce_term"]["interest_saved_cents"] == 40440
    assert not call.session.pending_action_id and not call.session.currency_strategy
    await call.close()


async def test_currency_tool_waits_for_customer_and_ignores_model_strategy_default(call, client):
    await call.message(tool(name="clarify_currency"))
    await asyncio.sleep(0)
    assert call.queue.empty()
    await call.message(spoken("Twenty thousand rupees extra. Would that reduce my tenure?"))
    await asyncio.wait_for(call.queue.get(), 2)
    await call.message(answer("What amount in US dollars should I use?"))
    await call.message(spoken("What if I pay $2,000 instead?"))
    await call.message(
        tool(name="simulate_prepayment", raw_amount_text="$2,000", currency="USD", strategy="both")
    )
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.data["response"]["calculations"][0]["strategy"] == "reduce_term"
    assert call.session.currency == "USD" and call.session.currency_strategy is None
    assert not call.session.pending_action_id
    await call.close()


@pytest.mark.parametrize("late", [" rupees", ", actually submit the payment"])
async def test_skipped_projection_cannot_turn_late_corrections_into_actions(
    call, client, monkeypatch, late
):
    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.05)
    await call.message(message(server_content={"input_transcription": {"text": "Prepay $2,000"}}))
    await call.message(answer("Done."))
    await call.message(spoken(late))
    cmd = await asyncio.wait_for(call.queue.get(), 2)
    assert cmd.kind == "readback" and "USD" in str(cmd.data)
    assert not call.session.pending_action_id and not call.session.last_scenario
    assert not any(isinstance(e, bytes) or e["type"] == "calculation" for e in events(call))
    await call.close()


async def test_foreign_replacement_supersedes_interrupted_lookup_without_an_action(call, client):
    await call.message(spoken("What was my last payment?"))
    await call.message(message(server_content={"interrupted": True}))
    await call.message(spoken("Actually, prepay fifty thousand rupees."))
    await call.message(tool(name="request_prepayment", currency="USD", raw_amount_text="$50,000"))
    result = await asyncio.wait_for(call.queue.get(), 2)
    assert "USD" in result.data["response"]["answer"]
    assert call.session.currency == "awaiting_usd"
    assert call.session.last_scenario is None and not call.session.pending_action_id
    await call.close()


async def test_interruption_during_refresh_cannot_replay_stale_audio(call, client):
    await call.message(spoken("Show failed payments"))
    stale = answer("Stale answer.")
    stale.server_content.turn_complete = False
    await call.message(stale)
    assert not any(isinstance(e, bytes) for e in events(call))
    await call.message(message(server_content={"interrupted": True}))
    await call.message(answer("Late audio."))
    assert call.queue.empty()
    assert [e["type"] for e in events(call)] == ["interrupt_flush"]
    await call.close()


async def test_amount_wait_includes_elapsed_stability_and_resets_on_correction(
    call, client, monkeypatch
):
    import time

    monkeypatch.setattr("app.voice.session_controller.TRANSCRIPT_TIMEOUT", 0.2)
    await call.message(message(server_content={"input_transcription": {"text": "What if $2,000"}}))
    call.endpoint = time.monotonic() - 0.18
    call.reply.last_transcript = call.endpoint
    await call.message(tool(name="simulate_prepayment", currency="USD", raw_amount_text="$2,000"))
    await asyncio.sleep(0)
    await call.message(message(server_content={"input_transcription": {"text": " rupees"}}))
    await asyncio.sleep(0.04)
    assert not call.reply.final_input.is_set() and call.queue.empty()
    result = await asyncio.wait_for(call.queue.get(), 2)
    assert "USD" in result.data["response"]["answer"]
    assert not call.session.last_scenario
    await call.close()


async def test_refresh_rejects_unexpected_action_and_suppresses_success_audio(call, client):
    await call.message(spoken("Is there a penalty if I pay off my loan now?"))
    await call.message(answer("Unverified answer."))
    assert (await asyncio.wait_for(call.queue.get(), 2)).kind == "readback"
    events(call)
    await call.message(tool(name="request_prepayment", currency="USD", raw_amount_text="$2,000"))
    await call.message(answer("Your payment has been submitted."))
    assert not call.ready and call.rotate.is_set()
    assert call.queue.empty() and not call.session.pending_action_id
    assert not events(call)
    await call.close()


@pytest.mark.parametrize(
    "lead",
    [bytes(4800), b"\x03\x00" * 2400, b"\xff\x7f" + bytes(4798), b"\xff\x7f", b"\xff\x7f" * 23],
)
async def test_silent_lead_cannot_start_audio_or_extend_deadline(call, lead):
    await call.message(spoken("Hello"))
    deadline = call.timer
    silent = answer("")
    silent.server_content.turn_complete = False
    for part, packet in zip(silent.server_content.model_turn.parts, (bytes(2), lead), strict=True):
        part.inline_data.data = packet
    await call.message(silent)
    assert not call.reply.audio and call.timer is deadline
    assert [event["type"] for event in events(call)] == ["transcript_partial", "transcript_final"]
    await call.message(answer("Welcome."))
    assert events(call)[-1]["text_only"] is False
    await call.close()


async def test_quiet_packet_within_an_answer_keeps_its_full_duration(call):
    await call.message(spoken("Hello"))
    packet = answer("Welcome.")
    quiet = b"\x03\x00" * 2400
    packet.server_content.model_turn.parts[-1].inline_data.data = quiet
    await call.message(packet)
    assert [e for e in events(call) if isinstance(e, bytes)] == [PCM_A, quiet]
    await call.close()


async def test_first_millisecond_split_across_packets_is_played_once(call):
    await call.message(spoken("Hello"))
    events(call)
    packet = answer("")
    packet.server_content.turn_complete = False
    packet.server_content.model_turn.parts.pop()
    part = packet.server_content.model_turn.parts[0].inline_data
    part.data = PCM_A[:46]
    await call.message(packet)
    assert not events(call)
    part.data = PCM_A[46:48]
    await call.message(packet)
    start, pcm = events(call)
    assert start["type"] == "audio_start" and pcm == PCM_A[:48]
    await call.close()


@pytest.mark.parametrize("buffered, expected", [(0, 8), (9, 11), (100, 20)])
async def test_generation_complete_waits_for_playout_but_still_times_out(
    call, monkeypatch, buffered, expected
):
    timers = []
    with monkeypatch.context() as scoped:

        def capture(seconds, callback):
            timers.append((seconds, callback))
            return Mock()

        scoped.setattr(asyncio.get_running_loop(), "call_later", capture)
        part = answer("Verified answer")
        part.server_content.turn_complete = False
        await call.message(part)
        assert timers[-1][0] == 8
        stale = timers[-1][1]
        call.reply.playout_until = asyncio.get_running_loop().time() + buffered
        await call.message(message(server_content={"generation_complete": True}))
        assert timers[-1][0] == pytest.approx(expected, abs=0.1)
        await call.message(message(server_content={"output_transcription": {"text": " done"}}))
        assert timers[-1][0] == pytest.approx(expected, abs=0.1)
        stale()
        assert call.ready and call.reply
        timers[-1][1]()
        assert not call.ready and call.reason == "stalled"
    await call.close()
    assert "turn_complete" not in {e["type"] for e in events(call) if isinstance(e, dict)}


async def test_silent_prelude_before_account_tool_does_not_trigger_refresh(call, client):
    await call.message(spoken("What was my last payment?"))
    silent = answer("")
    silent.server_content.turn_complete = False
    for part in silent.server_content.model_turn.parts:
        part.inline_data.data = bytes(2)
    await call.message(silent)
    assert call.reply.discarded_turn is None and not call.reply.calls
    await call.message(tool())
    result = await asyncio.wait_for(call.queue.get(), 2)
    assert result.kind == "result" and result.data["id"] == "fn"
    assert call.ready and not call.rotate.is_set()
    await call.close()


async def test_tool_cancelled_before_first_step_cannot_strand_call(call):
    await call.message(spoken("What was my last payment?"))
    await call.message(tool())
    task = call.reply.calls["fn"]
    await call.message(message(tool_call_cancellation={"ids": ["fn"]}))
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled() and not call.reply.calls and call.timer is not None
    await call.message(answer("Stale answer"))
    assert not call.reply.audio and not call.reply.assistant
    await call.message(message(server_content={"interrupted": True}))
    assert call.timer is None and call.queue.empty()
    assert [e["type"] for e in events(call)] == [
        "transcript_partial",
        "transcript_final",
        "interrupt_flush",
    ]
    await call.close()


async def test_manual_release_warms_reads_but_suppresses_output_until_transcript(call, client):
    provider = gemini_live.GeminiLive(AsyncMock())
    writer = asyncio.create_task(call.writer(provider))
    try:
        await call.control({"type": "push_to_talk", "active": True})
        call.audio(b"\x00\x04" * 320)
        await call.control({"type": "push_to_talk", "active": False})
        async with asyncio.timeout(1):
            while not call.reply:
                await asyncio.sleep(0)
        assert call.endpoint and call.timer and call.ignore_output
        assert not call.pending_interrupt_ack
        assert set(call.reply.reads.tasks) == {"loans", "payments"}
        await call.message(answer("Late audio"))
        await call.message(tool("late"))
        assert not events(call) and not call.reply.calls
        await call.message(spoken("What was my last payment?"))
        assert not call.ignore_output
        await call.message(tool())
        await asyncio.gather(*call.reply.calls.values())
        assert any(e["type"] == "calculation" for e in events(call))
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize("order", ["ack_first", "late_ack", "no_input"])
async def test_speech_start_cancels_pending_read_before_provider_round_trip(call, monkeypatch, order):
    started = asyncio.Event()

    async def lookup(*args, **kwargs):
        started.set()
        await asyncio.sleep(5)

    monkeypatch.setattr(orchestrator, "execute", lookup)
    await call.message(spoken("What was my last payment?"))
    await call.message(tool())
    await asyncio.wait_for(started.wait(), 1)
    provider = gemini_live.GeminiLive(AsyncMock())
    provider.vad = Mock()
    provider.vad.is_speech.return_value = True
    writer = asyncio.create_task(call.writer(provider))
    try:
        call.audio(bytes(640))
        call.audio(bytes(640))
        async with asyncio.timeout(1):
            while provider.voiced < 2:
                await asyncio.sleep(0)
        assert call.reply and not call.awaiting_replacement
        call.audio(bytes(640))
        async with asyncio.timeout(1):
            while call.reply:
                await asyncio.sleep(0)
        assert call.awaiting_replacement and call.timer is None
        await call.message(answer("Stale"))
        ack = message(server_content={"interrupted": True})
        if order == "ack_first":
            await call.message(ack)
        sent = events(call)
        assert [e["type"] for e in sent] == ["transcript_partial", "transcript_final", "interrupt_flush"]
        assert sent[-1]["source"] == "speech"
        provider.vad.is_speech.return_value = False
        for _ in range(16):
            call.audio(bytes(640))
        async with asyncio.timeout(1):
            while call.endpoint is None:
                await asyncio.sleep(0)
        assert call.reply.replacement and call.timer and call.ignore_output
        if order == "no_input":
            await call.message(ack)
            assert call.timer and call.reply.replacement
            return
        await call.message(spoken("Actually check payoff eligibility"))
        if order == "late_ack":
            await call.message(ack)
        assert call.reply.replacement and not call.reply.assistant
        assert not call.pending_interrupt_ack and call.reply.customer.endswith("eligibility")
        assert not any(event["type"] == "interrupt_flush" for event in events(call))
        await call.message(ack)
        assert call.reply is None and events(call)[-1]["source"] == "provider"
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)
        await call.close()


async def test_late_provider_ack_after_manual_barge_in_preserves_replacement(call, client):
    await call.message(spoken("What was my last payment?"))
    await call.message(tool())
    provider = gemini_live.GeminiLive(AsyncMock())
    writer = asyncio.create_task(call.writer(provider))
    try:
        await call.control({"type": "push_to_talk", "active": True})
        call.audio(bytes(640))
        await call.control({"type": "push_to_talk", "active": False})
        async with asyncio.timeout(1):
            while call.endpoint is None:
                await asyncio.sleep(0)
        await call.message(spoken("Am I eligible for early payoff?"))
        await call.message(message(server_content={"interrupted": True}))
        assert call.reply.replacement and call.reply.customer == "Am I eligible for early payoff?"
        assert call.timer and not call.pending_interrupt_ack
        flushes = [e["source"] for e in events(call) if e["type"] == "interrupt_flush"]
        assert flushes == ["push_to_talk"]
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)
        await call.close()


async def test_burst_during_playback_preserves_pcm_and_does_not_interrupt(call):
    reply = await call.begin()
    reply.audio = True
    pcm = [bytes(640)] * 100 + [b"\x00\x04" * 320] * 3 + [bytes(640)] * 32
    ws = AsyncMock()
    ws.receive.side_effect = [
        *({"type": "websocket.receive", "bytes": frame} for frame in pcm),
        {"type": "websocket.disconnect"},
    ]
    provider = FakeLive()
    writer = asyncio.create_task(call.writer(provider))
    try:
        await voice_routes.read(ws, call)
        assert call.ready and not call.rotate.is_set() and call.reply is reply
        async with asyncio.timeout(1):
            assert [(await provider.sent.get()).data for _ in pcm] == pcm
        assert provider.sent.empty() and not events(call)
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)
        await call.close()


async def test_stalled_writer_still_rotates_and_logs_only_safe_cause(call, caplog):
    reply = await call.begin()
    reply.audio = True
    for _ in range(call.queue.maxsize - 1):
        call.audio(bytes(640))
    async with asyncio.timeout(1):
        await call.receive_audio(bytes(640))
    assert call.rotate.is_set() and call.reason == "backlog" and not call.ready
    with caplog.at_level("INFO", logger="meridian.voice"):
        await call.flush(cause=call.reason)
        await call.begin()
        await call.flush(cause="private provider detail")
    assert "playing=True cause=backlog" in caplog.text
    assert "private provider detail" not in caplog.text
    await call.close()


async def test_waiting_audio_never_moves_to_new_stream(call):
    for _ in range(call.queue.maxsize - 1):
        call.audio(bytes(640))
    pending = asyncio.create_task(call.receive_audio(b"\x00\x04" * 320))
    await asyncio.sleep(0)
    assert not pending.done()
    call.queue = asyncio.Queue(64)
    call.input_space.set()
    await pending
    assert call.queue.empty() and call.ready and not call.rotate.is_set()
    await call.close()


@pytest.mark.parametrize("boundary", ["stop", "retire"])
async def test_waiting_frame_is_discarded_after_call_ends(call, boundary):
    for _ in range(call.queue.maxsize - 1):
        call.audio(bytes(640))
    pending = asyncio.create_task(call.receive_audio(b"\x00\x04" * 320))
    await asyncio.sleep(0)
    assert not pending.done()
    if boundary == "stop":
        call.stop.set()
    else:
        call.session.retired = True
    call.queue.get_nowait()
    call.input_space.set()
    await pending
    assert call.queue.qsize() == call.queue.maxsize - 2
    assert not call.rotate.is_set()
    await call.close()


async def test_inbound_audio_and_ptt_queue_full_triggers_backlog_recovery(call):
    call.ready = True
    call.queue = asyncio.Queue(1)
    call.command("audio", bytes(640))
    call.audio(bytes(640))
    assert call.reason == "backlog" and not call.ready and call.rotate.is_set()

    call.ready = True
    call.reason = ""
    call.rotate.clear()
    await call.control({"type": "push_to_talk", "active": False})
    assert call.reason == "backlog" and not call.ready and call.rotate.is_set()
    await call.close()


async def test_verification_resume_readback_queue_full_recovers_and_reads_ticket_once(call, monkeypatch):
    class StalledLive(FakeLive):
        def __init__(self):
            super().__init__()
            self.blocked = asyncio.Event()
            self.release = asyncio.Event()

        async def send(self, command):
            await super().send(command)
            if command.kind == "audio":
                self.blocked.set()
                await self.release.wait()

    stalled, fresh = StalledLive(), FakeLive()
    attempts = []

    @asynccontextmanager
    async def connect(workflow, handle):
        attempts.append(handle)
        yield stalled if len(attempts) == 1 else fresh

    execute = AsyncMock()
    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr(orchestrator, "execute", execute)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        assert (await asyncio.wait_for(stalled.sent.get(), 1)).kind == "context"
        # Stall the upstream writer on one audio frame, then fill 63 of 64 queue slots with PCM.
        call.audio(bytes(640))
        await asyncio.wait_for(stalled.blocked.wait(), 1)
        assert (await asyncio.wait_for(stalled.sent.get(), 1)).kind == "audio"
        for _ in range(63):
            call.audio(bytes(640))
        assert call.queue.qsize() == 63 and not call.queue.full()

        # Pause verification, then let the action ticket delta consume the 64th slot with context.
        await call.control({"type": "verification", "paused": True})
        assert call.paused and call.ready and call.queue.qsize() == 63
        await call.delta({"ticket_id": "SR-106"})
        assert call.queue.qsize() == 64 and call.queue.full()
        assert call.ticket == "SR-106"

        # Resuming triggers readback against the full queue: preserve ticket, unwind reply, recover.
        await call.control({"type": "verification", "paused": False})
        assert call.ticket == "SR-106"
        assert "SR-106" not in call.read_tickets
        assert call.reply is None and call.last_turn is None and call.timer is None
        assert call.reason == "backlog" and not call.ready and call.rotate.is_set()
        assert not call.stop.is_set()

        # Backlog recovery rotates to a fresh stream and reads the ticket exactly once.
        status, ready = await next_event(call), await next_event(call)
        assert status["type"] == "status" and status["phase"] == "reconnecting"
        assert ready["type"] == "ready"
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        readback = await asyncio.wait_for(fresh.sent.get(), 1)
        assert readback.kind == "readback" and "SR-106" in str(readback.data)
        assert call.ticket is None and "SR-106" in call.read_tickets
        assert stalled.sent.empty()

        await fresh.frames.put(answer("Ticket SR-106"))
        received = []
        while len(received) < 10:
            event = await next_event(call)
            received.append(event)
            if isinstance(event, dict) and event["type"] == "turn_complete":
                break
        assert any(isinstance(ev, bytes) for ev in received)
        assert all(
            not isinstance(ev, dict) or ev["type"] not in ("error", "interrupt_flush") for ev in received
        )
        assert received[-1]["type"] == "turn_complete" and received[-1]["text_only"] is False

        # Re-delivering the same ticket delta never triggers a duplicate readback or action.
        await call.delta({"ticket_id": "SR-106"})
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        assert fresh.sent.empty()
        assert attempts == [None, None]
        execute.assert_not_awaited()
        assert not call.session.pending_action_id
        assert not call.stop.is_set()
    finally:
        stalled.release.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize("text", ["¿Qué?", "Um", "Uh...", "Hola", "Qué"])
async def test_noisy_or_spanish_fragment_cannot_change_language_or_start_lookup(call, monkeypatch, text):
    execute = AsyncMock()
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(spoken(text))
    await call.message(tool(name="next_payment"))
    await asyncio.sleep(0.01)
    await call.message(
        message(
            server_content={
                "model_turn": {
                    "parts": [{"inline_data": {"data": b"wrong!" * 10, "mime_type": "audio/pcm"}}]
                }
            }
        )
    )
    await call.message(answer("Puedo ayudarle con su cuenta. Your next payment is $200."))
    sent = events(call)
    execute.assert_not_called()
    audio = [e for e in sent if isinstance(e, bytes)]
    assert len(audio) == 1 and 48000 < len(audio[0]) < 200000
    replies = [e["text"] for e in sent if isinstance(e, dict) and e.get("role") == "assistant"]
    assert replies and set(replies) == {"Could you repeat your question in English?"}
    assert sent[-1]["type"] == "turn_complete"
    await call.message(spoken("Which account?"))
    await call.message(answer("Your loan account."))
    assert PCM_A in events(call)


def test_live_language_is_english_for_both_workflows():
    for workflow in ["personal_loans", "credit_cards"]:
        cfg = gemini_live.config(workflow, None)
        assert cfg.speech_config.language_code == "en-US"
        assert "English" in cfg.system_instruction


async def test_premature_lookup_waits_for_the_fragment_before_selecting_an_account_answer(
    call, monkeypatch
):
    execute = AsyncMock()
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(tool(name="next_payment"))
    await asyncio.sleep(0)
    await call.message(spoken("Um"))
    result = await asyncio.wait_for(call.queue.get(), 1)
    execute.assert_not_called()
    assert result.data["response"]["error"] == "Could you repeat your question in English?"
    await call.message(answer("You owe $200."))
    assert PCM_A not in events(call)


async def test_um_before_a_clear_question_does_not_block_it(call, monkeypatch):
    execute = AsyncMock(return_value=[])
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(
        message(server_content={"input_transcription": {"text": "Um", "finished": False}})
    )
    await call.message(tool(name="next_payment"))
    await asyncio.sleep(0)
    execute.assert_not_called()
    await call.message(spoken(", when is my next payment?"))
    await asyncio.wait_for(call.queue.get(), 1)
    execute.assert_awaited_once()
    await call.close()


async def test_partial_fragment_does_not_close_input_before_correction(call):
    await call.message(
        message(server_content={"input_transcription": {"text": "Um", "finished": False}})
    )
    prelude = answer("Puedo ayudarle.")
    prelude.server_content.turn_complete = False
    await call.message(prelude)
    assert not call.reply.input_done and not call.reply.audio
    await call.message(spoken(", which account?"))
    await call.message(answer("Your loan account."))
    sent = events(call)
    final = [e["text"] for e in sent if isinstance(e, dict) and e["type"] == "transcript_final"]
    assert final == ["Um, which account?", "Your loan account."]


async def test_clarification_ends_locally_while_live_is_still_speaking(call):
    await call.message(spoken("Um"))
    foreign = answer("Su cuenta")
    foreign.server_content.turn_complete = False
    await call.message(foreign)
    sent = events(call)
    assert sent[-1]["type"] == "turn_complete" and call.timer is None
    await call.message(foreign)
    await call.message(answer("Otra respuesta."))
    assert events(call) == []
    await call.message(spoken("Which account?"))
    await call.message(answer("Your loan account."))
    assert PCM_A in events(call)


async def test_early_tool_for_next_turn_survives_discarded_clarification_boundary(call, monkeypatch):
    await call.message(spoken("¿Qué?"))
    discarded = answer("Ayuda")
    discarded.server_content.turn_complete = False
    await call.message(discarded)
    await call.message(tool("discard", "next_payment"))
    assert call.reply is None
    await call.message(message(server_content={"turn_complete": True}))
    execute = AsyncMock(return_value=[])
    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(tool("fresh", "next_payment"))
    await asyncio.sleep(0)
    execute.assert_not_called()
    await call.message(spoken("What is my next payment?"))
    assert (await asyncio.wait_for(call.queue.get(), 1)).data["id"] == "fresh"
    execute.assert_awaited_once()
    await call.close()


async def test_generation_end_signals_short_clip_without_unlocking_new_turn(call):
    start = answer("Short")
    start.server_content.turn_complete = False
    start.server_content.generation_complete = True
    await call.message(start)
    await call.message(message(server_content={"generation_complete": True}))
    result = events(call)
    assert [e["type"] for e in result if isinstance(e, dict)] == [
        "transcript_partial",
        "audio_start",
        "audio_end",
    ]
    assert call.reply and call.reply.audio
    await call.message(message(server_content={"turn_complete": True}))
    assert events(call)[-1]["type"] == "turn_complete"
    await call.close()


async def test_first_speech_deadline_retires_old_reader_once(call, monkeypatch):
    monkeypatch.setattr("app.voice.session_controller.FIRST_SPEECH_TIMEOUT", 0.015)
    monkeypatch.setattr(settings, "preview_limits", True)
    quota = HourlyLimit(6)
    monkeypatch.setattr("app.platform_core.preview_limits.voice", quota)
    async with stalled_payment(call, monkeypatch) as (old, fresh, generation):
        status, ready = await next_event(call), await next_event(call)
        assert status["phase"] == "reconnecting" and ready["preserve_generation"] == generation
        assert call.early_recovery_used and len(quota.starts) == 2
        assert (await fresh.sent.get()).kind == "context"
        assert (await fresh.sent.get()).kind == "readback"
        await old.frames.put(answer("Stale response"))
        await old.frames.put(message(server_content={"interrupted": True}))
        await fresh.frames.put(answer("Verified answer"))
        partial, start, a, b, final, done = [await next_event(call) for _ in range(6)]
        assert partial["text"] == final["text"] == "Verified answer"
        assert start["generation"] == generation and (a, b) == (PCM_A, PCM_B)
        assert done["type"] == "turn_complete" and "result_to_recovery" in done["voice_ms"]


async def test_slow_discard_uses_only_fresh_verified_answer_and_allows_next_turn(
    call, client, monkeypatch
):
    old, fresh = FakeLive(), FakeLive()
    providers = iter([old, fresh])

    @asynccontextmanager
    async def connect(workflow, handle):
        assert not handle
        yield next(providers)

    monkeypatch.setattr(gemini_live, "connect", connect)
    monkeypatch.setattr("app.voice.session_controller.DISCARD_GRACE", 0.015)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        assert (await old.sent.get()).kind == "context"
        await old.frames.put(spoken("What if I pay $2,000 instead?"))
        stale = answer("It saves ten months.")
        stale.server_content.turn_complete = False
        await old.frames.put(stale)
        cards = []
        while (event := await next_event(call))["type"] != "status":
            assert event["type"] not in {"audio_start", "error"}
            if event["type"] == "calculation":
                cards.append(event["amount_cents"])
        assert cards == [200000] and event["phase"] == "reconnecting"
        assert (await next_event(call))["preserve_generation"] == event["preserve_generation"]
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        cmd = await asyncio.wait_for(fresh.sent.get(), 1)
        assert cmd.kind == "readback" and "ten months" not in str(cmd.data)
        assert call.reply.verified_text in str(cmd.data)
        await old.frames.put(answer("It saves ten months."))
        await fresh.frames.put(answer("Your new payment would be $707.13."))
        partial, start, a, b, final, done = [await next_event(call) for _ in range(6)]
        assert partial["text"] == final["text"] == "Your new payment would be $707.13."
        assert start["type"] == "audio_start" and (a, b) == (PCM_A, PCM_B)
        assert done["type"] == "turn_complete" and done["refreshed"]
        await fresh.frames.put(spoken("Thank you"))
        await fresh.frames.put(answer("You're welcome."))
        while (event := await next_event(call)) != PCM_A:
            assert "ten months" not in str(event)
        assert await next_event(call) == PCM_B
        assert (await next_event(call))["text"] == "You're welcome."
        assert (await next_event(call))["type"] == "turn_complete"
        assert old.sent.empty() and fresh.sent.empty() and not events(call)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize(
    "block", ["quota", "new_speech", "pending", "audio", "canceled", "stop", "used"]
)
async def test_early_recovery_respects_existing_call_and_preview_limits(call, monkeypatch, block):
    monkeypatch.setattr(settings, "preview_limits", True)
    limit = HourlyLimit(4 if block == "quota" else 20)
    monkeypatch.setattr("app.platform_core.preview_limits.voice", limit)
    reply = await call.begin()
    reply.verified_read = True
    reply.verified_text = "Verified answer"
    reply.result_sent = 1
    if block == "pending":
        call.session.pending_action_id = "review"
    elif block == "canceled":
        reply.canceled.add("fn")
    elif block == "stop":
        call.stop.set()
    elif block == "used":
        call.early_recovery_used = True
    elif block != "quota":
        setattr(reply, block, True)
    assert not call.recover_read(reply)
    assert not call.rotate.is_set() and not limit.starts
    await call.close()


@pytest.mark.parametrize("change", ["ticket", "generation", "review", "push_to_talk", "verification"])
async def test_changed_state_during_first_speech_reconnect_retires_old_reply(call, monkeypatch, change):
    monkeypatch.setattr("app.voice.session_controller.FIRST_SPEECH_TIMEOUT", 0.015)
    gate = asyncio.Event()
    async with stalled_payment(call, monkeypatch, gate=gate) as (_, fresh, generation):
        assert (await next_event(call))["preserve_generation"] == generation
        assert not call.ready
        if change == "ticket":
            await call.delta({"ticket_id": "TICKET-111"})
        elif change == "generation":
            call.session.generation += 1
        elif change == "review":
            call.session.pending_action_id = "review"
        elif change == "verification":
            await call.control({"type": "verification", "paused": True})
            await call.control({"type": "verification", "paused": False})
        else:
            await call.control({"type": "push_to_talk", "active": True})
            await call.control({"type": "push_to_talk", "active": False})
        gate.set()
        if change in {"ticket", "review"}:
            assert (await next_event(call))["text"] == "Verified answer"
            assert (await next_event(call))["text_only"]
        else:
            assert (await next_event(call))["type"] == "interrupt_flush"
        assert (await next_event(call)) == {"type": "ready"}
        assert not call.pending_interrupt_ack and not call.awaiting_replacement
        assert (await asyncio.wait_for(fresh.sent.get(), 1)).kind == "context"
        if change == "ticket":
            ticket = await asyncio.wait_for(fresh.sent.get(), 1)
            assert ticket.kind == "readback" and "TICKET-111" in str(ticket.data)
            assert "Verified answer" not in str(ticket.data)
            await fresh.frames.put(answer("Ticket requested"))
            while (event := await next_event(call)) != PCM_A:
                assert event["generation"] > generation
            assert (await next_event(call)) == PCM_B
            assert (await next_event(call))["text"] == "Ticket requested"
            assert (await next_event(call))["type"] == "turn_complete"
        assert call.reply is None and call.timer is None
        await fresh.frames.put(spoken("Thank you"))
        await fresh.frames.put(answer("You're welcome."))
        while (event := await next_event(call)) != PCM_A:
            assert event["generation"] > generation
        assert await next_event(call) == PCM_B
        assert (await next_event(call))["text"] == "You're welcome."
        assert (await next_event(call))["type"] == "turn_complete"


@pytest.mark.parametrize("finished", [False, True])
async def test_pause_in_utterance_does_not_block_recovery_but_new_speech_does(call, finished):
    provider = gemini_live.GeminiLive(AsyncMock())
    provider.vad.is_speech = Mock(return_value=True)
    reply = await call.begin()
    reply.input_done = finished
    writer = asyncio.create_task(call.writer(provider))
    try:
        for _ in range(3):
            call.audio(bytes(640))
        async with asyncio.timeout(1):
            while not provider.active or provider.live.send_realtime_input.await_count < 4:
                await asyncio.sleep(0)
            await asyncio.sleep(0)
        reply.verified_read, reply.verified_text, reply.result_sent = True, "Verified", 1
        assert reply.new_speech is finished
        assert call.can_restore(reply) is not finished
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)
        await call.close()


async def test_first_transcript_grace_is_bounded_and_stop_does_not_spend_quota(call, monkeypatch):
    monkeypatch.setattr(settings, "preview_limits", True)
    quota = HourlyLimit(7)
    monkeypatch.setattr("app.platform_core.preview_limits.voice", quota)
    reply = await call.begin()
    reply.verified_read, reply.verified_text, reply.result_sent = True, "Verified", 1
    original = asyncio.get_running_loop().call_later(0.1, call.recover_read, reply)
    reply.first_speech_timer = original
    partial = message(server_content={"output_transcription": {"text": "One"}})
    await call.message(partial)
    extended = reply.first_speech_timer
    assert original.cancelled() and extended.when() > original.when()
    await call.message(partial)
    assert extended is reply.first_speech_timer
    assert call.recover_read(reply)
    await call.close()
    assert extended.cancelled() and not quota.starts
