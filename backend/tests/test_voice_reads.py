"""The real action and policy paths must remain fresh while immutable reads overlap speech."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.mock_enterprise import chaos, policy_api
from app.platform_core import connector_runtime, orchestrator, telemetry, tool_registry, voice_reads
from app.platform_core.state_store import SessionState, TurnContext
from app.platform_core.voice_reads import VoiceReads


@pytest.fixture
def session():
    return SessionState()


@pytest.mark.parametrize(
    "workflow,account,expected",
    [
        ("personal_loans", "LN-2025-88412", {"loans", "payments"}),
        ("credit_cards", "CC-4519", {"cards"}),
    ],
)
async def test_pack_read_allowlist_and_binding(monkeypatch, workflow, account, expected):
    session = SessionState(workflow_id=workflow, active_account_id=account)
    lookup = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(connector_runtime, "fetch", lookup)
    reads = VoiceReads(session, TurnContext(0))
    for name in ["request_prepayment", "request_dispute", "request_status", "unknown"]:
        reads.start(name)
    assert not reads.tasks
    reads.start()
    reads.start()
    with reads.bind():
        for dep in expected:
            assert await voice_reads.fetch(session, dep) == {"ok": True}
    assert lookup.await_count == len(expected)
    assert {call.args[1] for call in lookup.await_args_list} == expected
    other = SessionState()
    with reads.bind():
        await voice_reads.fetch(other, next(iter(expected)))
        assert lookup.await_args.args[0] is other
    await voice_reads.fetch(session, next(iter(expected)))
    assert lookup.await_count == len(expected) + 2
    reads.close()


async def test_pending_only_for_demanded_read_and_trace(monkeypatch, session):
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(s, dep):
        started.set()
        await release.wait()
        return {"payments": []}

    lookup = AsyncMock(side_effect=slow)
    monkeypatch.setattr(connector_runtime, "fetch", lookup)
    turn = TurnContext(0)
    reads = VoiceReads(session, turn)
    reads.start("last_payment")
    await asyncio.wait_for(started.wait(), 1)
    assert turn.events.empty() and session.last_scenario is None
    trace = telemetry.start(session, turn, "Gemini Live")
    try:
        with reads.bind():
            demand = asyncio.create_task(voice_reads.fetch(session, "payments"))
            event = await asyncio.wait_for(turn.events.get(), 1)
            assert event["phase"] == "pending" and event["dependency"] == "payments"
            release.set()
            assert await demand == {"payments": []}
            assert turn.events.get_nowait()["phase"] == "complete"
        assert trace.data["metrics"]["payments_prefetch_wait_ms"] >= 300
        assert trace.data["spans"][0]["name"] == "payments"
        lookup.assert_awaited_once_with(session, "payments")
    finally:
        trace.finish("completed")
        reads.close()


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", 1),
        ("retired", True),
        ("expires_at", 0),
        ("tenant_id", "other"),
        ("active_account_id", "other"),
        ("customer_id", "other"),
        ("principal_id", "other"),
        ("session_id", "other"),
        ("workflow_id", "other"),
    ],
)
async def test_scope_change_discards_in_flight_result(session, monkeypatch, field, value):
    async def switch(s, dep):
        setattr(s, field, value)
        return {"private": "stale"}

    monkeypatch.setattr(connector_runtime, "fetch", switch)
    reads = VoiceReads(session, TurnContext(0))
    reads.start("next_payment")
    with reads.bind():
        assert await voice_reads.fetch(session, "loans") is None
    reads.close()


@pytest.mark.parametrize("reason", ["revision", "age", "preset", "failed_prefetch"])
async def test_changed_conditions_force_a_fresh_read(session, monkeypatch, reason):
    stale = RuntimeError() if reason == "failed_prefetch" else {"result": "old"}
    lookup = AsyncMock(side_effect=[stale, {"result": "fresh"}])
    monkeypatch.setattr(connector_runtime, "fetch", lookup)
    reads = VoiceReads(session, TurnContext(0))
    reads.start("last_payment")
    await asyncio.gather(*reads.tasks.values())
    if reason == "age":
        monkeypatch.setattr(voice_reads, "MAX_AGE", -1)
    if reason == "revision":
        session.revision += 1
    if reason == "preset":
        chaos.set_chaos(session.session_id, "payments_unavailable")
    try:
        with reads.bind():
            assert await voice_reads.fetch(session, "payments") == {"result": "fresh"}
        assert lookup.await_count == 2
    finally:
        reads.close()
        chaos.set_chaos(session.session_id, "normal")


@pytest.mark.parametrize("reason", ["expiring", "fresh", "switched", "revision", "chaos", "closed"])
async def test_refresh_only_expiring_immutable_reads_in_the_current_turn(session, monkeypatch, reason):
    lookup = AsyncMock(side_effect=[{"snapshot": 1}, {"snapshot": 2}])
    monkeypatch.setattr(connector_runtime, "fetch", lookup)
    reads = VoiceReads(session, TurnContext(0))
    try:
        reads.start("simulate_prepayment")
        initial = reads.tasks["loans"]
        reads.refresh_expiring(0.28)
        assert reads.tasks["loans"] is initial
        await initial
        if reason != "fresh":
            monkeypatch.setattr(voice_reads, "MAX_AGE", 0.2)
        if reason == "switched":
            session.active_account_id = "another"
        elif reason == "revision":
            session.revision += 1
        elif reason == "chaos":
            chaos.set_chaos(session.session_id, "slow_payments")
        elif reason == "closed":
            reads.close()
        reads.refresh_expiring(0.28)
        reads.refresh_expiring(0.28)
        await asyncio.gather(*reads.tasks.values())
        assert lookup.await_count == (2 if reason == "expiring" else 1)
        assert all(c.args[1] == "loans" for c in lookup.await_args_list)
        assert reads.turn.events.empty()
        if reason == "expiring":
            with reads.bind():
                assert await voice_reads.fetch(session, "loans") == {"snapshot": 2}
            assert lookup.await_count == 2
    finally:
        reads.close()
        chaos.set_chaos(session.session_id, "normal")


async def test_abort_cancels_unused_prefetch_and_chaos_bypasses(session, monkeypatch):
    monkeypatch.setattr(connector_runtime, "fetch", AsyncMock(side_effect=lambda *_: None))
    chaos.set_chaos(session.session_id, "slow_payments")
    reads = VoiceReads(session, TurnContext(0))
    try:
        reads.start()
        assert not reads.tasks
    finally:
        chaos.set_chaos(session.session_id, "normal")

    async def slow(*args):
        await asyncio.Event().wait()

    monkeypatch.setattr(connector_runtime, "fetch", slow)
    reads.start()
    tasks = list(reads.tasks.values())
    await asyncio.sleep(0)
    reads.close()
    await asyncio.gather(*tasks, return_exceptions=True)
    reads.start()
    assert len(tasks) == 2 and all(task.cancelled() for task in tasks)
    assert not reads.tasks and not reads.turn.events.qsize()


async def test_fresh_policy_and_explicit_proposal_reads(client, session, monkeypatch):
    monkeypatch.setattr(chaos, "PROFILES", dict.fromkeys(chaos.PROFILES, (0, 0, 0)))
    lookup = AsyncMock(wraps=connector_runtime.fetch)
    monkeypatch.setattr(connector_runtime, "fetch", lookup)
    turn = await orchestrator.begin_turn(session)
    reads = VoiceReads(session, turn)
    reads.start("simulate_prepayment")
    await asyncio.gather(*reads.tasks.values())
    original = policy_api._rules["POL-PP-01"]
    monkeypatch.setitem(
        policy_api._rules, "POL-PP-01", dict(original, minimum_cents=50000, version="v2")
    )
    args = {"raw_amount_text": "$499", "currency": "USD"}
    with reads.bind():
        events = await orchestrator.execute(
            session,
            turn,
            "What if I pay $499?",
            tool_name="simulate_prepayment",
            arguments=args,
            channel="voice",
        )
    assert any(e.get("minimum_cents") == 50000 for e in events)
    assert [c.args[1] for c in lookup.await_args_list] == ["loans", "policies"]
    assert session.pending_action_id is None
    reads.close()

    turn = await orchestrator.begin_turn(session)
    reads = VoiceReads(session, turn)
    reads.start("simulate_prepayment")
    await asyncio.gather(*reads.tasks.values())
    lookup.reset_mock()
    message = "Request a $600 prepayment to reduce term"
    name, args = tool_registry.parse(session, message)
    with reads.bind():
        reply = await tool_registry.handle(session, name, args, message)
    assert reply["proposal"]["amount_cents"] == 60000
    assert sorted(c.args[1] for c in lookup.await_args_list) == ["loans", "policies"]
    reads.close()
