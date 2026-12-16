"""Opt-in macOS test. From backend run uv run python ../scripts/voice_advisory_smoke.py --live.

Billable Gemini Live audio with one synthetic shutdown warning during an active answer.
Compare the real provider PCM tail with the client stream in memory. No fault API,
microphone access, stored audio or provider credentials in the report.
"""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

import httpx
from google.genai.types import LiveServerMessage
import uvicorn
from websockets.asyncio.client import connect

from voice_trials import QUESTIONS, has_signal, synthesize, trial


class ObservedSocket:
    """Count framing events without retaining audio or transcripts."""

    def __init__(self, ws):
        self.ws = ws
        self.send = ws.send
        self.packets = []
        self.starts = []
        self.ends = []

    async def recv(self):
        raw = await self.ws.recv()
        if isinstance(raw, bytes):
            self.packets.append(hashlib.sha256(raw).digest())
        else:
            event = json.loads(raw)
            kind = event["type"]
            if kind == "audio_start":
                self.starts.append(event["generation"])
            if kind == "turn_complete":
                self.ends.append(event["generation"])
            if kind in ("interrupt_flush", "ready") or event.get("phase") == "reconnecting":
                raise RuntimeError("Unexpected interruption")
        return raw


async def smoke():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.config import settings
    from app.main import app
    from app.voice.session_controller import Call

    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY locally to run this test.")
    audio = {name: synthesize(prompt) for name, prompt, _ in QUESTIONS[:2]}
    original = Call.message
    generation = None
    expected_tail = []
    natural_warnings = 0
    completed = False

    async def observe(call, msg):
        nonlocal generation, completed, natural_warnings
        if msg.go_away:
            natural_warnings += 1
        content = msg.server_content
        parts = content.model_turn.parts if content and content.model_turn else []
        chunks = [
            p.inline_data.data
            for p in parts or []
            if p.inline_data
            and p.inline_data.data
            and (p.inline_data.mime_type or "").startswith("audio/pcm")
        ]
        if generation is not None and not completed and content:
            expected_tail.extend(hashlib.sha256(chunk).digest() for chunk in chunks)
            completed = bool(content.turn_complete)
        await original(call, msg)
        if generation is None and call.reply and call.reply.audio and any(map(has_signal, chunks)):
            generation = call.reply.turn.generation
            notice = LiveServerMessage(go_away={"time_left": "30s"})
            await original(call, notice)
            if call.rotate.is_set() or not call.ready or not call.reply or not call.reply.audio:
                raise RuntimeError("Advisory dropped the active reply")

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
        with patch.object(Call, "message", observe):
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(75):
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

                        client = ObservedSocket(ws)
                        rows = []
                        for name, _, kind in QUESTIONS[:2]:
                            row = await trial(client, name, kind, audio)
                            rows.append(row)
                            if not row["pass"]:
                                raise RuntimeError("Unverified answer")
                            if len(rows) == 1:
                                tail_matches = bool(
                                    completed
                                    and expected_tail
                                    and len(client.packets) > len(expected_tail)
                                    and client.packets[-len(expected_tail) :] == expected_tail
                                )
                                if not tail_matches:
                                    raise RuntimeError("Provider tail mismatch")
                        try:
                            await asyncio.wait_for(client.recv(), 1.0)
                        except TimeoutError:
                            pass
                        else:
                            raise RuntimeError("Unexpected late output")
            finally:
                server.should_exit = True
                await task

    generations = [r["generation"] for r in rows]
    return dict(
        passed=client.starts == client.ends == generations
        and generation == generations[0] < generations[1],
        provider="Gemini Live",
        warning="synthetic 30s GoAway during non-silent audio",
        actual_provider_warnings=natural_warnings,
        provider_tail_packets=len(expected_tail),
        exact_tail_match=tail_matches,
        audio_starts=client.starts,
        turn_completions=client.ends,
        turns=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.parse_args()
    try:
        report = asyncio.run(smoke())
    except Exception as exc:
        # SDK exceptions may contain upstream URLs or identifiers.
        report = {"passed": False, "error": type(exc).__name__}
    print(json.dumps(report))
    raise SystemExit(0 if report["passed"] else 1)
