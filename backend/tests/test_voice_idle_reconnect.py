"""A clean reconnect preserves application context and the first verified read."""

import asyncio
from contextlib import asynccontextmanager

import pytest
from test_voice_controller import FakeLive, events, message, next_event
from test_voice_readback import QUIET, VOICE, adapter

from app.platform_core.state_store import SessionState
from app.voice import gemini_live
from app.voice.session_controller import Call
from app.voice.transport import Browser, Command


@asynccontextmanager
async def reconnect(monkeypatch, session, ended, *, pending=False):
    call = Call(session, Browser(None, session))
    channels = [FakeLive(), FakeLive()]
    handles = []
    question = "What if two thousand dollars instead?"

    @asynccontextmanager
    async def connect(workflow, handle):
        channel = channels[len(handles)]
        handles.append(handle)
        provider = adapter(lambda _: question, workflow)
        provider.messages = channel.messages
        provider.live.send_client_content.side_effect = lambda **kw: channel.sent.put_nowait(kw)
        yield provider

    monkeypatch.setattr(gemini_live, "connect", connect)
    task = asyncio.create_task(call.run())
    try:
        assert (await next_event(call))["type"] == "ready"
        first = channels[0]
        await first.frames.put(
            message(session_resumption_update={"new_handle": "handle", "resumable": True})
        )
        if pending:
            call.endpoint = 1.0
        await first.frames.put(ended)
        assert (await next_event(call))["phase"] == "reconnecting"
        assert (await next_event(call))["type"] == "ready"
        yield call, handles, channels[1]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await call.close()


@pytest.mark.parametrize("warning", [True, False])
async def test_idle_reconnect_keeps_verified_amount_followup(monkeypatch, warning, client):
    session = SessionState(last_scenario={"amount_cents": 500000, "strategy": "both"})
    session.history.append({"role": "user", "content": "Compare both options. 123456"})
    ended = message(go_away={"time_left": "30s"}) if warning else ConnectionError()
    async with reconnect(monkeypatch, session, ended) as (call, handles, fresh):
        assert handles == [None, None]
        context = fresh.sent.get_nowait()
        assert not context["turn_complete"]
        assert "Compare both options. [redacted]" in str(context)
        assert '"amount_cents": 500000' in str(context) and '"strategy": "both"' in str(context)
        for frame in [VOICE] * 12 + [QUIET] * 20:
            await call.queue.put(Command("audio", frame))
        readback = await asyncio.wait_for(fresh.sent.get(), 2)
        assert readback["turn_complete"] and call.reply.direct_read
        cards = [e for e in events(call) if e["type"] == "calculation"]
        assert len(cards) == 1
        assert cards[0]["amount_cents"] == 200000 and cards[0]["strategy"] == "both"
        assert cards[0]["reduce_term"]["interest_saved_cents"] == 40440
        assert not session.pending_action_id


@pytest.mark.parametrize("pending", [True, False])
async def test_pending_input_or_approval_keeps_resume_gate(monkeypatch, pending):
    session = SessionState(pending_action_id=None if pending else "review")
    async with reconnect(monkeypatch, session, ConnectionError(), pending=pending) as (
        call,
        handles,
        fresh,
    ):
        assert handles == [None, "handle"]
        assert call.ignore_output and not call.can_buffer() and fresh.sent.empty()
