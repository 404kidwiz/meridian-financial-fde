"""No audio or credentials leave the test process. Use real Google SDK wire models."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest
from google.genai import types

from app.config import settings
from app.platform_core import orchestrator
from app.platform_core.state_store import SessionState
from app.voice import gemini_live
from app.voice.session_controller import Call
from app.voice.transport import Browser, Command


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
                    for data in (b"ab", b"cd")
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
        assert cfg.temperature == 0.2 and cfg.max_output_tokens == 256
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
            b"ab",
            b"cd",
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
            yield await self.frames.get()


async def next_event(call):
    _, event = await asyncio.wait_for(call.browser.queue.get(), 1)
    call.browser.queue.task_done()
    return event


@pytest.mark.parametrize("fail_fresh", [False, True])
async def test_goaway_stale_handle_then_one_clean_setup(call, monkeypatch, fail_fresh):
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
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


async def test_stalled_tool_result_returns_verified_text_then_unavailable(call, monkeypatch):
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
        await next_event(call)
        await provider.frames.put(spoken("Payment?"))
        await provider.frames.put(tool())
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "context"
        assert (await asyncio.wait_for(provider.sent.get(), 1)).kind == "result"
        await provider.frames.put(message(server_content={"turn_complete": True}))
        readback = await asyncio.wait_for(provider.sent.get(), 1)
        assert readback.kind == "readback" and "Verified answer" in str(readback.data)
        # If the in-session readback is also silent, fail closed with verified text.
        await provider.frames.put(message(server_content={"turn_complete": True}))
        sent = [await next_event(call) for _ in range(5)]
        assert sent[-3]["text"] == "Verified answer"
        assert sent[-2]["type"] == "turn_complete" and sent[-1]["type"] == "error"
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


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


async def test_silent_retry_rejects_unexpected_tool_call(call, monkeypatch):
    async def execute(session, turn, *args, **kwargs):
        return [turn.event("delta", text="Verified answer")]

    monkeypatch.setattr(orchestrator, "execute", execute)
    await call.message(spoken("Payment?"))
    await call.message(tool())
    assert (await asyncio.wait_for(call.queue.get(), 1)).kind == "result"
    await call.message(message(server_content={"turn_complete": True}))
    assert (await asyncio.wait_for(call.queue.get(), 1)).kind == "readback"
    await call.message(tool(cid="bad", name="request_prepayment", currency="USD", raw_amount_text="$2,000"))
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
    started = time.monotonic()
    await call.message(tool(name="simulate_prepayment", currency="USD", raw_amount_text="$5,000"))
    cmd = await asyncio.wait_for(call.queue.get(), 1)
    elapsed = time.monotonic() - started
    assert cmd.data["response"]["calculations"][0]["amount_cents"] == 500000
    assert elapsed < 0.35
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
        ["activity_end"],
    ]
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
    for index, _ in enumerate(frames):
        await provider.audio(bytes(640))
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
    assert sum(e == b"ab" for e in done) == 1
    assert done[-1]["type"] == "turn_complete" and not done[-1]["grounding_warning"]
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
