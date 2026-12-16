"""The native card listener owns a single answer per microphone endpoint."""

import asyncio
import time
from unittest.mock import AsyncMock

import pytest
from google.genai import types

from app.platform_core.state_store import SessionState
from app.voice import session_controller as voice
from app.voice.transport import Browser, Command


@pytest.fixture
async def call():
    state = SessionState(workflow_id="credit_cards", active_account_id="CC-4519")
    controller = voice.Call(state, Browser(None, state))
    controller.ready = True
    yield controller
    await controller.close()


def packet(**content):
    return types.LiveServerMessage(server_content=content)


def partial(text):
    return packet(input_transcription={"text": text, "finished": False})


def drain(call):
    messages = []
    while not call.browser.queue.empty():
        messages.append(call.browser.queue.get_nowait()[1])
        call.browser.queue.task_done()
    return messages


async def test_partial_card_deadline_ignores_late_provider_tail_until_fresh_speech(call, monkeypatch):
    monkeypatch.setattr(voice, "CARD_INPUT_TIMEOUT", 0.08, raising=False)
    call.endpoint = time.monotonic()
    await call.message(partial("Find the"))
    first = call.timer.when()
    await asyncio.sleep(0.02)
    await call.message(partial(" Orchard"))
    assert call.timer.when() == pytest.approx(first, abs=0.003, rel=0)
    await asyncio.sleep(0.1)
    assert call.ready and call.reply is None and call.timer is None
    messages = drain(call)
    assert [m for m in messages if isinstance(m, bytes)] == [voice.CLARIFICATION_PCM]
    assert messages[-1]["type"] == "turn_complete"
    assert call.queue.empty() and not call.session.pending_action_id
    await call.message(partial(" Supply transaction."))
    await call.message(packet(turn_complete=True))
    await call.message(packet(output_transcription={"text": "Unverified"}, turn_complete=True))
    assert not drain(call) and call.reply is None

    class Provider:
        active = False

        async def send(self, command):
            self.active = True

    writer = asyncio.create_task(call.writer(Provider()))
    try:
        call.queue.put_nowait(Command("audio", bytes(640)))
        async with asyncio.timeout(1):
            while call.endpoint is not None or not call.queue.empty():
                await asyncio.sleep(0)
            await asyncio.sleep(0)
        await call.message(partial("Check the"))
        assert call.reply.customer == "Check the"
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)


async def test_new_speech_does_not_fire_the_previous_card_deadline(call, monkeypatch):
    monkeypatch.setattr(voice, "CARD_INPUT_TIMEOUT", 0.03)
    call.endpoint = time.monotonic()
    await call.message(partial("Find the"))
    provider = AsyncMock(active=False)
    provider.send.side_effect = lambda _: setattr(provider, "active", True)
    writer = asyncio.create_task(call.writer(provider))
    try:
        call.queue.put_nowait(Command("audio", bytes(640)))
        await asyncio.sleep(0.08)
        assert provider.active and call.ready and call.reply.customer == "Find the"
        assert not any(isinstance(m, bytes) for m in drain(call))
    finally:
        writer.cancel()
        await asyncio.gather(writer, return_exceptions=True)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Review the one hundred twenty nine dollar charge.", True),
        ("Review the one hundred twenty nine dollar charge or $50.", False),
        ("Review the Orchard.", False),
        ("Dispute the Orchard Supply charge.", False),
    ],
)
async def test_only_complete_read_only_card_queries_can_use_fast_settle(call, text, expected):
    reply = await call.begin()
    reply.customer = text
    assert voice._settled_read_only(call.session, reply, "review_charge") is expected


@pytest.mark.parametrize(
    ("fragment", "finished"),
    [
        ("Find the Orchard", False),
        ("Find the Orchard.", True),
        ("Find the Orchard Supply.", True),
    ],
)
@pytest.mark.parametrize("suggested", ["$129", ""])
async def test_provider_cannot_fill_in_a_partial_charge(
    call, monkeypatch, fragment, finished, suggested
):
    monkeypatch.setattr(voice, "TRANSCRIPT_TIMEOUT", 0.01)
    execute = AsyncMock(return_value=[])
    monkeypatch.setattr(voice.orchestrator, "execute", execute)
    call.endpoint = time.monotonic()
    await call.message(packet(input_transcription={"text": fragment, "finished": finished}))
    await call.message(
        types.LiveServerMessage(
            tool_call={
                "function_calls": [
                    {
                        "id": "lookup",
                        "name": "review_charge",
                        "args": {"currency": "USD", "raw_amount_text": suggested},
                    }
                ]
            }
        )
    )
    result = await asyncio.wait_for(call.queue.get(), 1)
    execute.assert_not_called()
    assert result.kind == "result" and result.data["response"] == {"error": voice.CLARIFICATION}
    await call.message(packet(output_transcription={"text": "Which charge?"}, turn_complete=True))
    messages = drain(call)
    assert [m for m in messages if isinstance(m, bytes)] == [voice.CLARIFICATION_PCM]
    assert messages[-1]["type"] == "turn_complete"
    assert call.reply is None and not call.session.pending_action_id


async def test_spoken_merchant_overrides_a_conflicting_model_amount(call, monkeypatch):
    execute = AsyncMock(return_value=[])
    monkeypatch.setattr(voice.orchestrator, "execute", execute)
    call.endpoint = time.monotonic()
    await call.message(
        packet(input_transcription={"text": "Find the Orchard Supply transaction.", "finished": True})
    )
    await call.message(
        types.LiveServerMessage(
            tool_call={
                "function_calls": [
                    {
                        "id": "lookup",
                        "name": "review_charge",
                        "args": {"currency": "USD", "raw_amount_text": "$489"},
                    }
                ]
            }
        )
    )
    await asyncio.wait_for(call.queue.get(), 1)
    execute.assert_awaited_once()
    assert execute.call_args.kwargs["arguments"] == {"currency": "USD", "raw_amount_text": ""}
