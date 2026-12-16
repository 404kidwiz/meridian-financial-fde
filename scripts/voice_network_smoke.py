"""Live, billable macOS probe. From backend run uv run python ../scripts/voice_network_smoke.py --live.

A process-local TCP relay forwards encrypted Gemini traffic without terminating TLS.
Drop its first connection after non-silent reply audio. Check the old generation is
flushed, no speech replays and a different synthetic question works after reconnect.
No shared fault endpoint, microphone, recorded audio, or network configuration changes.
"""

import argparse
import asyncio
import json
from pathlib import Path
import socket
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
from google.genai import live
import uvicorn
from websockets.asyncio.client import connect

from voice_trials import QUESTIONS, has_signal, speak, synthesize, trial


class Relay:
    def __init__(self):
        self.connections = 0
        self.first = None

    async def forward(self, reader, writer):
        try:
            while chunk := await reader.read(65536):
                writer.write(chunk)
                await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()

    async def handle(self, local, client):
        self.connections += 1
        try:
            remote, upstream = await asyncio.open_connection(self.host, 443)
            if self.connections == 1:
                self.first = client, upstream
            await asyncio.gather(self.forward(local, upstream), self.forward(remote, client))
        finally:
            client.close()

    def route(self, uri, **kwargs):
        target = urlsplit(uri)
        if target.scheme != "wss" or target.hostname != "generativelanguage.googleapis.com":
            raise ValueError("Expected Gemini Live")
        self.host = target.hostname
        return connect(
            uri, host="127.0.0.1", port=self.port, proxy=None, server_hostname=self.host, **kwargs
        )


async def exercise(ws, relay, audio):
    name, _, expected = QUESTIONS[0]
    end = await speak(ws, audio[name])
    evidence = []
    generation = None
    while True:
        try:
            raw = await asyncio.wait_for(ws.recv(), 0.02)
        except TimeoutError:
            await ws.send(bytes(640))
            continue
        if isinstance(raw, bytes):
            if has_signal(raw):
                break
            continue
        event = json.loads(raw)
        kind = event["type"]
        if kind == "calculation":
            evidence.append((event["kind"], event["generation"]))
        if kind == "audio_start":
            generation = event["generation"]
        if kind in ("turn_complete", "error", "interrupt_flush"):
            raise RuntimeError("Unexpected early termination")
    if generation is None or evidence != [(expected, generation)] or relay.connections != 1:
        raise RuntimeError("Unverified first answer")
    cut = time.monotonic()
    for writer in relay.first:
        writer.transport.abort()
    timeline = []
    while True:
        raw = await ws.recv()
        if isinstance(raw, bytes):
            if timeline:
                raise RuntimeError("Stale audio after flush")
            continue
        event = json.loads(raw)
        kind = event["type"]
        if kind == "interrupt_flush" and event["generation"] == generation:
            timeline.append(kind)
            flush_ms = round((time.monotonic() - cut) * 1000)
        elif kind == "status" and event.get("phase") == "reconnecting":
            timeline.append("reconnecting")
        elif kind == "ready":
            timeline.append(kind)
            break
        elif kind in ("audio_start", "turn_complete", "calculation", "error"):
            raise RuntimeError("Unexpected replay or completion")
    if timeline != ["interrupt_flush", "reconnecting", "ready"]:
        raise RuntimeError("Incorrect recovery sequence")
    ready_ms = round((time.monotonic() - cut) * 1000)
    try:
        await asyncio.wait_for(ws.recv(), 1.0)
    except TimeoutError:
        pass
    else:
        raise RuntimeError("Unexpected output before next question")
    follow, _, expected = QUESTIONS[1]
    row = await trial(ws, follow, expected, audio)
    return dict(
        passed=bool(row["pass"] and row["generation"] > generation and relay.connections == 2),
        connections=relay.connections,
        first_audio_ms=round((cut - end) * 1000),
        cut_to_flush_ms=flush_ms,
        cut_to_ready_ms=ready_ms,
        recovery=timeline,
        followup=row,
    )


async def smoke():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.config import settings
    from app.main import app

    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY locally to run this test.")
    audio = {name: synthesize(prompt) for name, prompt, _ in QUESTIONS[:2]}
    relay = Relay()
    tunnel = await asyncio.start_server(relay.handle, "127.0.0.1", 0)
    relay.port = tunnel.sockets[0].getsockname()[1]
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        settings.origins = [base]
        settings.db_path = str(Path(temp) / "smoke.sqlite")
        settings.internal_base_url = base
        settings.allow_operator = False
        settings.openrouter_api_key = ""
        settings.preview_limits = True
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="critical"))
        async with tunnel, asyncio.timeout(65):
            with patch.object(live, "ws_connect", relay.route):
                task = asyncio.create_task(server.serve(sockets=[sock]))
                try:
                    while not server.started:
                        if task.done():
                            raise RuntimeError("Startup failed")
                        await asyncio.sleep(0.05)
                    async with httpx.AsyncClient(base_url=base, trust_env=False) as client:
                        response = await client.post("/api/auth/session", json={})
                        login = response.raise_for_status().json()
                    async with connect(
                        f"{base.replace('http', 'ws', 1)}/ws/voice/{login['session_id']}",
                        origin=base,
                        proxy=None,
                    ) as ws:
                        await ws.send(json.dumps({"type": "authenticate", "token": login["token"]}))
                        if json.loads(await ws.recv())["type"] != "ready":
                            raise RuntimeError("Setup failed")
                        return await exercise(ws, relay, audio)
                finally:
                    server.should_exit = True
                    await task


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.parse_args()
    try:
        report = asyncio.run(smoke())
    except Exception as exc:
        report = {"passed": False, "error": type(exc).__name__}
    print(json.dumps(report))
    raise SystemExit(0 if report["passed"] else 1)
