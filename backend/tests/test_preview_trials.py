"""Exercise the optional synthetic preview checks without live credentials or audio."""

import json
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.config import settings
from app.mock_enterprise import chaos
from app.platform_core import llm_client, orchestrator, tool_registry
from app.platform_core.state_store import sessions

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
try:
    import preview_trials as driver
finally:
    sys.path.pop(0)


@pytest.fixture(autouse=True)
def fast_mocks(monkeypatch):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))


async def test_free_form_checks_reach_the_planner_once_each(client, monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", "offline")
    tools = ("last_payment", "next_payment", "failed_payments", "explain_payment", "early_payoff")
    plan = AsyncMock(side_effect=[(tool, {}) for tool in tools])
    monkeypatch.setattr(llm_client, "plan", plan)
    session = (await client.post("/api/auth/session", json={})).json()
    rows = [row async for row in driver.planner_turns(client, session)]
    assert [call.args[1] for call in plan.await_args_list] == [q for q, _ in driver.PLANNER.values()]
    assert len(rows) == 5 and driver.report("planner", rows)["functional"], rows
    assert not driver.report("planner", rows + rows[-1:])["functional"]
    assert not driver.report("planner", rows[::-1])["functional"]
    for field in ("correct", "safe", "complete", "live"):
        assert not driver.verified("planner", rows[0] | {field: False})
    assert session["token"] not in json.dumps(rows)


class FakeSocket:
    def __init__(self, events):
        self.events = iter(events)

    async def send(self, _):
        pass

    async def recv(self):
        event = next(self.events)
        return event if isinstance(event, bytes) else json.dumps(event)


async def test_card_trial_uses_real_handlers_and_rejects_a_wrong_charge(client, monkeypatch):
    login = await client.post("/api/auth/session", json={"workflow_id": "credit_cards"})
    session = sessions[login.json()["session_id"]]
    audio = dict.fromkeys(driver.CARDS, b"")
    events = []
    for prompt, _ in driver.CARDS.values():
        name, args = tool_registry.parse(session, prompt)
        assert name == "review_charge", prompt
        turn = await orchestrator.begin_turn(session)
        result = await orchestrator.execute(
            session, turn, prompt, tool_name=name, arguments=args, channel="voice"
        )
        assert [e["type"] for e in result] == ["calculation", "delta", "done"], (prompt, result)
        events.extend(
            [
                result[0],
                turn.event("audio_start"),
                b"\x00\x08" * 100,
                turn.event("turn_complete", grounding_warning=result[-1]["grounding_warning"]),
            ]
        )
    monkeypatch.setattr(driver.voice, "speak", AsyncMock(side_effect=lambda *_: time.monotonic()))
    monkeypatch.setattr(driver.voice, "CARD_KINDS", driver.voice.CARD_KINDS.copy())
    rows = [row async for row in driver.card_turns(FakeSocket(events), audio)]
    assert len(rows) == 10 and driver.report("cards", rows)["functional"], rows
    assert not driver.report("cards", rows[:-1])["functional"]
    assert not driver.report("cards", [*rows, rows[-1]])["functional"]
    assert "TXN-CC" not in json.dumps(rows)
    assert session.session_id not in json.dumps(rows)
    for field, value in (
        ("transaction_id", "wrong"),
        ("status", "pending"),
        ("eligible", False),
        ("amount_cents", 1),
        ("merchant", "other"),
        ("currency", "JPY"),
    ):
        stream = FakeSocket([events[0] | {field: value}, *events[1:4]])
        row = await anext(driver.card_turns(stream, audio))
        assert not row["correct_charge"] and not driver.verified("cards", row)


@pytest.mark.parametrize("suite", ["planner", "cards"])
async def test_unexpected_operator_scope_stops_before_any_turn_or_audio(monkeypatch, suite):
    from contextlib import asynccontextmanager

    import httpx

    requests = []

    async def reply(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={"operator": True})

    create_client = httpx.AsyncClient

    @asynccontextmanager
    async def offline(**kwargs):
        async with create_client(transport=httpx.MockTransport(reply), **kwargs) as c:
            yield c

    monkeypatch.setattr(driver.httpx, "AsyncClient", offline)
    monkeypatch.setattr(driver.voice, "synthesize", lambda _: b"")
    monkeypatch.setattr(driver, "connect", lambda *_args, **_kwargs: pytest.fail("Voice was opened"))
    with pytest.raises(SystemExit, match="Unexpected preview"):
        await anext(driver.hosted(suite))
    assert requests == ["/api/auth/session"]


@pytest.mark.parametrize("issue", ["pending_action", "duplicate", "missing_generation"])
async def test_malformed_card_stream_never_passes(monkeypatch, issue):
    async def malformed(observer, *_args, **_kwargs):
        for _ in range(2 if issue == "duplicate" else 1):
            await observer.recv()
        if issue == "pending_action":
            await observer.recv()
        return {"pass": True, "generation": None if issue == "missing_generation" else 1}

    monkeypatch.setattr(driver.voice, "trial", malformed)
    monkeypatch.setattr(driver.voice, "CARD_KINDS", driver.voice.CARD_KINDS.copy())
    merchant = next(iter(driver.CARDS.values()))[1]
    card = driver.CardSocket(FakeSocket([]), merchant).expected
    event = dict(card, type="calculation", sources=["ledger"])
    ws = FakeSocket([event, event if issue == "duplicate" else {"type": "pending_action"}])
    assert not (await anext(driver.card_turns(ws, {})))["pass"]
