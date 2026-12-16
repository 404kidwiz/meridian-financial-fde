"""Four simultaneous loan turns on real loopback sockets with a simulated voice provider.

From backend, run uv run --frozen pytest -q -s tests/test_voice_capacity.py for timings.
The measurement includes the real HTTP connectors but excludes ASR, synthesis and playback.
"""

import asyncio
import json
import socket
from contextlib import AsyncExitStack, asynccontextmanager
from time import perf_counter

import httpx
import uvicorn
from google.genai.types import LiveServerMessage
from websockets.asyncio.client import connect

from app.config import settings
from app.main import app
from app.platform_core import preview_limits as limits
from app.voice import gemini_live, read_model
from app.voice.session_controller import active_calls


@asynccontextmanager
async def loopback(monkeypatch):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        monkeypatch.setattr(settings, "origins", [base])
        monkeypatch.setattr(settings, "internal_base_url", base)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Local test server stopped during setup")
                await asyncio.sleep(0.01)
            async with httpx.AsyncClient(base_url=base, trust_env=False) as client:
                yield client, base
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 5)


def audio_marker(tag):
    return bytes([0, tag, 0, 256 - tag]) * 120


async def test_active_calls_are_isolated_and_a_slow_provider_does_not_block_peers(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "offline-test")
    monkeypatch.setattr(settings, "preview_limits", True)
    monkeypatch.setattr(settings, "allow_operator", False)
    monkeypatch.setattr(read_model, "warm_up", lambda: None)
    for name in ("voice", "visits"):
        monkeypatch.setattr(limits, name, limits.HourlyLimit(getattr(limits, name).limit))

    # The first sample tags each synthetic input and its unique comparison amount.
    # Force all four to reach the provider before any can start a lookup.
    cohort = asyncio.Barrier(4)
    blocked, release = asyncio.Event(), asyncio.Event()

    class SimulatedProvider:
        def __init__(self):
            self.inbox = asyncio.Queue()

        def emit(self, **event):
            self.inbox.put_nowait(LiveServerMessage(**event))

        async def send(self, command):
            if command.kind == "audio":
                self.tag = command.data[0]
                if self.tag <= 4:
                    await cohort.wait()
                amount = f"${self.tag},000"
                heard = {"text": f"What if I pay {amount} instead?", "finished": True}
                self.emit(server_content={"input_transcription": heard})
                call = {
                    "id": "same-id-on-every-connection",
                    "name": "simulate_prepayment",
                    "args": {"raw_amount_text": amount, "currency": "USD", "strategy": "both"},
                }
                self.emit(tool_call={"function_calls": [call]})
            elif command.kind == "result":
                result = command.data["response"]
                assert result["calculations"][0]["amount_cents"] == self.tag * 100000
                if self.tag == 1:
                    blocked.set()
                    await release.wait()
                elif self.tag <= 4:
                    await blocked.wait()
                blob = {"mime_type": "audio/pcm;rate=24000", "data": audio_marker(self.tag)}
                self.emit(
                    server_content={
                        "output_transcription": {"text": result["answer"]},
                        "model_turn": {"parts": [{"inline_data": blob}]},
                        "turn_complete": True,
                    }
                )

        async def messages(self):
            while True:
                yield await self.inbox.get()

    @asynccontextmanager
    async def provider(workflow, handle):
        assert workflow == "personal_loans" and handle is None
        yield SimulatedProvider()

    monkeypatch.setattr(gemini_live, "connect", provider)
    async with asyncio.timeout(15), loopback(monkeypatch) as (client, base), AsyncExitStack() as stack:

        async def login():
            response = await client.post("/api/auth/session", json={})
            return response.raise_for_status().json()

        async def open_call(session):
            url = base.replace("http:", "ws:") + "/ws/voice/" + session["session_id"]
            ws = await stack.enter_async_context(connect(url, origin=base, proxy=None))
            await ws.send(json.dumps({"type": "authenticate", "token": session["token"]}))
            return ws, json.loads(await ws.recv())

        async def turn(ws, session, tag):
            start = perf_counter()
            await ws.send(bytes([tag]) * 640)
            amounts, chunks = [], []
            while True:
                frame = await ws.recv()
                if isinstance(frame, bytes):
                    chunks.append(frame)
                    continue
                event = json.loads(frame)
                assert event["type"] not in {"error", "interrupt_flush", "pending_action"}
                if event["type"] == "calculation":
                    amounts.append(event["amount_cents"])
                if event["type"] == "turn_complete":
                    elapsed = round(1000 * (perf_counter() - start), 1)
                    assert not event["text_only"] and not event["grounding_warning"]
                    break
            assert amounts == [tag * 100000]
            assert chunks == [audio_marker(tag)]
            state = await client.get(
                "/api/sessions/" + session["session_id"],
                headers={"Authorization": "Bearer " + session["token"]},
            )
            saved = state.raise_for_status().json()
            assert saved["last_scenario"]["amount_cents"] == tag * 100000
            assert saved["pending_action"] is None
            return elapsed

        sessions = await asyncio.gather(*(login() for _ in range(5)))
        calls = await asyncio.gather(*(open_call(s) for s in sessions[:4]))
        assert all(event["type"] == "ready" for _, event in calls)
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(turn(ws, sessions[i], i + 1)) for i, (ws, _) in enumerate(calls)]
            await blocked.wait()
            busy, error = await open_call(sessions[4])
            assert error["type"] == "error" and "busy" in error["message"]
            await busy.wait_closed()
            assert busy.close_code == 4429 and len(limits.voice.starts) == 4
            await asyncio.gather(*tasks[1:])
            assert not tasks[0].done()
            release.set()

        for ws, _ in calls:
            await ws.send('{"type":"stop"}')
            await ws.wait_closed()
            assert ws.close_code == 1000
        replacement, event = await open_call(sessions[4])
        assert event["type"] == "ready"
        solo = await turn(replacement, sessions[4], 5)
        await replacement.send('{"type":"stop"}')
        await replacement.wait_closed()
        assert replacement.close_code == 1000 and len(limits.voice.starts) == 5
        print(
            "Simulated turn ms",
            {"held": tasks[0].result(), "peers": [t.result() for t in tasks[1:]], "solo": solo},
        )
    assert not active_calls and limits._active == 0
