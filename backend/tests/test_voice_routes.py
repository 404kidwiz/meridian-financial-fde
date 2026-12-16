"""Exercise the auth, binary framing and real shared tools behind a simulated Gemini socket."""

import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import types
from starlette.websockets import WebSocketDisconnect
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.config import settings
from app.main import app
from app.platform_core import connector_runtime
from app.voice import gemini_live

ORIGIN = {"origin": "http://localhost:5173"}


def test_first_frame_origin_ownership_and_fallback():
    with TestClient(app) as client:
        session = client.post("/api/auth/session", json={}).json()
        other = client.post("/api/auth/session", json={"customer_id": "cust_elena_02"}).json()
        path = "/ws/voice/" + session["session_id"]
        assert session["capabilities"]["voice"] == "Unavailable"
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            client.websocket_connect(path, headers={"origin": "https://invalid.example"}),
        ):
            pass
        assert exc.value.code == 4403
        for token in [None, "bad", other["token"]]:
            with client.websocket_connect(path, headers=ORIGIN) as ws:
                if token:
                    ws.send_json({"type": "authenticate", "token": token})
                else:
                    ws.send_bytes(bytes(640))
                with pytest.raises(WebSocketDisconnect) as err:
                    ws.receive_json()
                assert err.value.code == 4401
        with client.websocket_connect(path, headers=ORIGIN) as ws:
            ws.send_json({"type": "authenticate", "token": session["token"]})
            assert ws.receive_json()["scope"] == "connection"


def test_text_followup_on_voice_with_real_handlers_and_account(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "fake-test-key")
    sent = []
    # Both the quiet sample and isolated click are noise. Only the 10 ms of
    # non-silent PCM should be forwarded, byte for byte, to the browser.
    pcm = b"\x00\x08\x00\xf8" * 120

    class SimulatedLive:
        def __init__(self):
            self.messages_in = asyncio.Queue()

        async def send(self, command):
            sent.append(command)
            if command.kind == "audio":
                await self.messages_in.put(
                    types.LiveServerMessage(
                        server_content={
                            "input_transcription": {"text": "What if $2,000 instead?", "finished": True}
                        }
                    )
                )
                await self.messages_in.put(
                    types.LiveServerMessage(
                        tool_call={
                            "function_calls": [
                                {
                                    "id": "test-call",
                                    "name": "simulate_prepayment",
                                    "args": {
                                        "raw_amount_text": "$2,000",
                                        "currency": "USD",
                                        "strategy": "both",
                                    },
                                }
                            ]
                        }
                    )
                )
            elif command.kind == "result":
                await self.messages_in.put(
                    types.LiveServerMessage(
                        server_content={
                            "output_transcription": {"text": "Here is your $2,000.00 comparison."},
                            "model_turn": {
                                "parts": [
                                    {
                                        "inline_data": {
                                            "mime_type": "audio/pcm;rate=24000",
                                            "data": frame,
                                        }
                                    }
                                    for frame in (b"\x01\x00", b"\xff\x7f", pcm)
                                ]
                            },
                            "turn_complete": True,
                        }
                    )
                )

        async def messages(self):
            while True:
                yield await self.messages_in.get()

    @asynccontextmanager
    async def connect(workflow, handle):
        assert workflow == "personal_loans" and handle is None
        yield SimulatedLive()

    monkeypatch.setattr(gemini_live, "connect", connect)
    with TestClient(app) as client:
        local = httpx.AsyncClient(base_url="http://localhost", transport=httpx.ASGITransport(app=app))
        monkeypatch.setattr(connector_runtime, "client", local)
        try:
            s = client.post("/api/auth/session", json={}).json()
            sid = s["session_id"]
            auth = {"Authorization": "Bearer " + s["token"]}
            assert s["capabilities"]["voice"] == "Live"
            start = client.post(
                "/api/chat/turn",
                headers=auth,
                json={
                    "session_id": sid,
                    "workflow_id": s["workflow_id"],
                    "client_turn_id": "test",
                    "message": "What if I pay $5,000 extra?",
                },
            )
            assert "scenario_comparison" in start.text
            with client.websocket_connect("/ws/voice/" + sid, headers=ORIGIN) as ws:
                ws.send_json({"type": "authenticate", "token": s["token"]})
                assert ws.receive_json()["type"] == "ready"
                assert "500000" in str(sent[0].data)
                ws.send_bytes(bytes(640))
                events = []
                while True:
                    event = ws.receive_json()
                    events.append(event)
                    if event["type"] == "audio_start":
                        assert ws.receive_bytes() == pcm
                    if event["type"] in ("turn_complete", "error"):
                        break
                ws.send_json({"type": "stop"})
                assert ws.receive()["code"] == 1000
                assert events[-1]["type"] == "turn_complete" and not events[-1]["grounding_warning"]
                comparison = next(e for e in events if e["type"] == "calculation")
                assert comparison["amount_cents"] == 200000 and comparison["strategy"] == "both"
                assert (
                    sent[-1].data["id"] == "test-call" and sent[-1].data["name"] == "simulate_prepayment"
                )
            state = client.get("/api/sessions/" + sid, headers=auth).json()
            assert state["last_scenario"]["amount_cents"] == 200000
            assert state["pending_action"] is None
        finally:
            client.portal.call(local.aclose)


def test_forwarded_https_proxy_allows_remote_wss_origin(monkeypatch):
    remote_origin = "https://meridian-demo.us-west1.run.app"
    monkeypatch.setattr(settings, "origins", [*settings.origins, remote_origin])
    proxied_app = ProxyHeadersMiddleware(app, trusted_hosts="*")
    with TestClient(proxied_app) as client:
        session = client.post("/api/auth/session", headers={"origin": remote_origin}, json={}).json()
        path = "/ws/voice/" + session["session_id"]
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            client.websocket_connect(path, headers={"origin": remote_origin}),
        ):
            pass
        assert exc.value.code == 4403
        with client.websocket_connect(
            path, headers={"origin": remote_origin, "x-forwarded-proto": "https"}
        ) as ws:
            ws.send_json({"type": "authenticate", "token": session["token"]})
            assert ws.receive_json()["scope"] == "connection"
