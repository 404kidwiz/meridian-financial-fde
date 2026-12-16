"""Opt-in macOS smoke test. From backend run uv run python ../scripts/voice_disconnect_smoke.py --live.

Uses two billable Gemini Live connections and a synthetic question. Closes the first
SDK websocket after sending a verified answer. No shared server, fault API or stored audio.
"""

import argparse
import asyncio
import json
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

import httpx
import uvicorn
from websockets.asyncio.client import connect

from voice_trials import QUESTIONS, synthesize, trial


async def smoke():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.config import settings
    from app.main import app
    from app.platform_core import telemetry
    from app.voice.gemini_live import GeminiLive

    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY locally to run this live test.")
    name, prompt, expected = QUESTIONS[0]
    audio = {name: synthesize(prompt)}
    original = GeminiLive.send
    sent = []
    close = None

    async def disconnect_once(provider, command):
        nonlocal close
        await original(provider, command)
        if command.kind in ("readback", "result"):
            sent.append((provider, command.generation))
            if close is None:
                # Return to the writer so it records the send before the socket closes.
                close = asyncio.create_task(provider.live.close())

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
        with patch.object(GeminiLive, "send", disconnect_once):
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(55):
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
                        row = await trial(ws, name, expected, audio)
            finally:
                server.should_exit = True
                await task
                if close is not None:
                    await close
    observed = any(r["metrics"].get("recovery_reason") == "disconnect" for r in telemetry.records)
    fresh = len(sent) == 2 and sent[0][0] is not sent[1][0]
    preserved = all(generation == row.get("generation") for _, generation in sent)
    passed = bool(observed and fresh and preserved and row.get("recovered") and row["pass"])
    return dict(
        passed=passed,
        disconnect_observed=observed,
        sends=len(sent),
        fresh_stream=fresh,
        generation_preserved=preserved,
        trial=row,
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
