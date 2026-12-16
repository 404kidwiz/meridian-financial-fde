"""Release checks use the isolated ASGI client and synthetic data only."""

from unittest.mock import AsyncMock

from google.genai.types import LiveServerMessage

from app.config import settings
from app.platform_core import action_guard, connector_runtime
from app.platform_core.state_store import SessionState, sessions
from app.voice.session_controller import Call
from app.voice.transport import Browser


async def test_demo_issuer_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_mode", False)
    response = await client.post("/api/auth/session", json={"operator": True})
    assert response.status_code == 403
    assert "token" not in response.json()


async def test_operator_cutoff_applies_to_existing_and_new_sessions(client, monkeypatch):
    existing = await client.post("/api/auth/session", json={"operator": True})
    assert existing.json()["operator"]
    monkeypatch.setattr(settings, "allow_operator", False)
    new = await client.post("/api/auth/session", json={"operator": True})
    assert new.json()["scopes"] == ["servicing"]
    assert new.json()["operator"] is False
    for response in (existing, new):
        assert response.headers["cache-control"] == "no-store"
        headers = {"Authorization": "Bearer " + response.json()["token"]}
        assert (await client.get("/api/workflows", headers=headers)).status_code == 200
        assert (await client.get("/api/telemetry/traces", headers=headers)).status_code == 403
        assert (await client.post("/api/demo/reset", headers=headers)).status_code == 403


async def test_validation_does_not_echo_private_fields(client):
    issued = await client.post("/api/auth/session", json={})
    session = issued.json()
    marker = "synthetic-private@example.invalid"
    response = await client.post(
        "/api/actions/demo/verify",
        headers={"Authorization": "Bearer " + session["token"]},
        json={
            "session_id": session["session_id"],
            "expected_revision": 0,
            "challenge_id": "synthetic",
            "otp_code": marker,
        },
    )
    assert response.status_code == 422
    assert response.headers["cache-control"] == "no-store"
    assert marker not in response.text and session["session_id"] not in response.text


async def test_session_expiring_during_revalidation_cannot_start_submission(client, monkeypatch):
    issued = (await client.post("/api/auth/session", json={})).json()
    session = sessions[issued["session_id"]]
    async with session.lock:
        proposal = await action_guard.prepare(
            session,
            {
                "operation": "request_prepayment",
                "account_id": session.active_account_id,
                "policy_id": "POL-PP-01",
                "policy_version": "2026-12-01",
                "amount_cents": 50000,
                "currency": "USD",
                "strategy": "reduce_term",
            },
        )

    async def expire_during_read(owner, action):
        owner.expires_at = 0

    submit = AsyncMock(return_value=None)
    monkeypatch.setattr(action_guard, "_revalidate", expire_during_read)
    monkeypatch.setattr(connector_runtime, "submit", submit)
    response = await client.post(
        f"/api/actions/{proposal['action_id']}/confirm",
        headers={"Authorization": "Bearer " + issued["token"]},
        json={
            "session_id": session.session_id,
            "expected_revision": proposal["revision"],
            "approved": True,
        },
    )
    assert response.status_code == 401
    submit.assert_not_awaited()


async def test_voice_transcripts_hide_private_fragments_and_preserve_amounts():
    session = SessionState()
    call = Call(session, Browser(None, session))
    call.ready = True
    try:
        for part, finished in (
            ("My code is 654", False),
            ("321. Contact synthetic@example.invalid about $2,000.", True),
        ):
            await call.message(
                LiveServerMessage(
                    server_content={"input_transcription": {"text": part, "finished": finished}}
                )
            )
        await call.message(
            LiveServerMessage(
                server_content={
                    "output_transcription": {
                        "text": "Check synthetic@example.invalid with code 654321 for $2,000.",
                    },
                    "model_turn": {
                        "parts": [{"inline_data": {"data": b"ab" * 240, "mime_type": "audio/pcm"}}]
                    },
                    "turn_complete": True,
                }
            )
        )
        finals = set()
        while not call.browser.queue.empty():
            _, event = call.browser.queue.get_nowait()
            call.browser.queue.task_done()
            if isinstance(event, dict) and event["type"].startswith("transcript_"):
                text = event["text"]
                assert (
                    "654" not in text and "321" not in text and "synthetic@example.invalid" not in text
                )
                if event["type"] == "transcript_final":
                    assert "$2,000" in text
                    finals.add(event["role"])
        assert finals == {"customer", "assistant"}
    finally:
        await call.close()
