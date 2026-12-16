"""A Live server lifetime warning is not an interruption or a socket close."""

import asyncio

import pytest
from test_voice_controller import (
    PCM_A,
    PCM_B,
    answer,
    events,
    message,
    next_event,
    spoken,
    stalled_payment,
)

from app.platform_core.state_store import SessionState
from app.voice import session_controller as voice
from app.voice.transport import Browser


@pytest.fixture
async def call():
    session = SessionState()
    controller = voice.Call(session, Browser(None, session))
    controller.ready = True
    yield controller
    await controller.close()


@pytest.mark.parametrize("remaining", ["20s", "0.015s", None, "unrecognized"])
async def test_advisory_preserves_live_pcm_deadline_and_next_turn(call, remaining):
    await call.message(spoken("Hello."))
    opening = answer("First.")
    opening.server_content.turn_complete = False
    await call.message(opening)
    timer = call.timer
    notice = message(go_away={"timeLeft": remaining})
    await call.message(notice)
    assert call.ready and call.timer is timer and not call.rotate.is_set()
    ending = answer("Second.")
    ending.go_away = notice.go_away
    await call.message(ending)
    sent = events(call)
    assert [x for x in sent if isinstance(x, bytes)] == [PCM_A, PCM_B, PCM_A, PCM_B]
    assert sent[-1]["type"] == "turn_complete"
    expected_ms = {"20s": 20000, "0.015s": 15}.get(remaining)
    assert sent[-1]["voice_ms"].get("go_away_remaining") == expected_ms
    assert not any(isinstance(x, dict) and x["type"] == "interrupt_flush" for x in sent)
    await call.message(spoken("Another question."))
    await asyncio.sleep(0.03)
    assert call.ready and call.reply.customer == "Another question."
    assert not call.rotate.is_set()


async def test_mic_capture_before_first_transcript_is_not_idle(call):
    call.input_adapter = voice.gemini_live.GeminiLive(None)
    call.input_adapter.active = True
    await call.message(message(go_away={"time_left": "20s"}))
    assert call.ready and call.reply is None and not call.rotate.is_set()
    call.input_adapter.active = False
    await call.message(message(go_away={"time_left": "15s"}))
    assert call.reason == "go_away" and call.rotate.is_set()


async def test_advisories_do_not_extend_a_real_stall(call, monkeypatch):
    monkeypatch.setattr(voice, "ANSWER_TIMEOUT", 0.04)
    await call.message(spoken("How can I get help?"))
    for _ in range(3):
        await call.message(message(go_away={"time_left": "60s"}))
        await asyncio.sleep(0.005)
    await asyncio.wait_for(call.rotate.wait(), 1)
    assert call.reason == "stalled"


async def test_notice_then_actual_disconnect_restores_only_verified_unsent_speech(call, monkeypatch):
    async with stalled_payment(call, monkeypatch) as (first, fresh, generation):
        await first.frames.put(message(go_away={"time_left": "5s"}))
        await first.frames.put(ConnectionError("synthetic close"))
        async with asyncio.timeout(1):
            status, ready = await next_event(call), await next_event(call)
            assert status["preserve_generation"] == ready["preserve_generation"] == generation
            assert (await fresh.sent.get()).kind == "context"
            readback = await fresh.sent.get()
            assert readback.kind == "readback" and readback.generation == generation
            await fresh.frames.put(answer("Verified answer"))
            received = [await next_event(call) for _ in range(6)]
            assert [x for x in received if isinstance(x, bytes)] == [PCM_A, PCM_B]
            assert received[-1]["type"] == "turn_complete"


async def test_advisory_between_activity_end_and_transcript_preserves_question(call):
    call.input_adapter = voice.gemini_live.GeminiLive(None)
    call.endpoint = voice.time.monotonic()
    await call.message(message(go_away={"time_left": "20s"}))
    assert call.ready and not call.rotate.is_set()
    await call.message(spoken("Why did my payment change?"))
    assert call.reply.customer == "Why did my payment change?"
