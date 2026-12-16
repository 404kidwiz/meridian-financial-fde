"""From backend on macOS: uv run python ../scripts/voice_capacity_smoke.py --live.

Uses real, billable Gemini Live connections. Four simultaneous synthetic callers
rotate through four questions on the same sockets. The fifth must be rejected,
then admitted after one caller leaves. Only the local disposable gateway is used.
"""

import argparse
import asyncio
from contextlib import AsyncExitStack
import json
from pathlib import Path
import socket
import statistics
import sys
import tempfile
import time

import httpx
import uvicorn
from websockets.asyncio.client import connect

from voice_trials import QUESTIONS, synthesize, trial, verified_turn

CASES = [QUESTIONS[i] for i in (0, 1, 3, 4)]


async def login(base):
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=15) as client:
        response = await client.post("/api/auth/session", json={"operator": False})
        user = response.raise_for_status().json()
        if (
            user["capabilities"]["voice"] != "Live"
            or user["operator"]
            or user["scopes"] != ["servicing"]
        ):
            raise RuntimeError("Unexpected session")
        return user


async def dial(stack, base, user):
    ws = await stack.enter_async_context(
        connect(
            f"{base.replace('http', 'ws', 1)}/ws/voice/{user['session_id']}", origin=base, proxy=None
        )
    )
    await ws.send(json.dumps({"type": "authenticate", "token": user["token"]}))
    return ws, json.loads(await asyncio.wait_for(ws.recv(), 25))


async def ready(stack, base, user):
    ws, event = await dial(stack, base, user)
    if event["type"] != "ready":
        raise RuntimeError("No ready event")
    return ws


async def ask(ws, case, audio, target):
    name, _, expected = case
    duration = len(audio[name]) / 32000
    await asyncio.sleep(max(0, target - duration - time.monotonic()))
    scheduled = time.monotonic() + duration
    try:
        row = await asyncio.wait_for(trial(ws, name, expected, audio, hosted=True), 45)
        return scheduled, dict(
            trial=name,
            verified=verified_turn(row, expected),
            first_pcm_ms=row.get("first_pcm_ms"),
            evidence_ms=row.get("evidence_ms"),
            route=row.get("voice_route"),
            generation=row.get("generation"),
        )
    except Exception as exc:
        # Never expose a provider URL, transcript, token, or session identifier.
        return scheduled, dict(trial=name, verified=False, error=type(exc).__name__)


async def exercise(base, audio, report):
    from app.platform_core import preview_limits
    from app.platform_core.state_store import sessions

    users = [await login(base) for _ in range(5)]
    report["distinct_sessions"] = len({u["session_id"] for u in users})
    report["distinct_tenants"] = len({sessions[u["session_id"]].tenant_id for u in users})
    if report["distinct_sessions"] != 5 or report["distinct_tenants"] != 5:
        return
    async with AsyncExitStack() as stack:
        calls = [await ready(stack, base, u) for u in users[:4]]
        started = time.monotonic()
        before = len(preview_limits.voice.starts)
        overflow, event = await dial(stack, base, users[4])
        if event.get("type") != "error":
            return
        await asyncio.wait_for(overflow.wait_closed(), 5)
        report["overflow_close"] = overflow.close_code
        report["overflow_no_provider_charge"] = before == len(preview_limits.voice.starts)
        report["overflow_rejected"] = (
            overflow.close_code == 4429
            and event.get("scope") == "connection"
            and event.get("retryable") is False
            and "All preview voice lines are busy" in event.get("message", "")
            and report["overflow_no_provider_charge"]
        )
        if not report["overflow_rejected"]:
            return
        longest = max(map(len, audio.values())) / 32000
        rounds = report["rounds"] = []
        for i in range(4):
            target = time.monotonic() + longest + 0.25
            burst = await asyncio.gather(
                *(ask(ws, CASES[(j + i) % 4], audio, target) for j, ws in enumerate(calls))
            )
            times, rows = zip(*burst)
            rounds.append(
                dict(scheduled_end_spread_ms=round((max(times) - min(times)) * 1000, 2), rows=rows)
            )
        report["four_session_window_s"] = round(time.monotonic() - started, 2)
        rows = [row for burst in rounds for row in burst["rows"]]
        timings = [row["first_pcm_ms"] for row in rows if row["verified"]]
        report["verified_turns"] = len(timings)
        if timings:
            report["median_ms"] = statistics.median(timings)
            report["max_ms"] = max(timings)
            report["within_1200_ms"] = sum(ms <= 1200 for ms in timings)
        if len(timings) != 16:
            return
        await calls[0].send(json.dumps({"type": "stop"}))
        await asyncio.wait_for(calls[0].wait_closed(), 10)
        if calls[0].close_code != 1000:
            return
        replacement = await ready(stack, base, users[4])
        _, report["replacement"] = await ask(replacement, CASES[0], audio, 0)
        report["passed"] = report["replacement"]["verified"]


async def smoke(report):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.config import settings
    from app.main import app

    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY locally to run this test.")
    audio = {name: synthesize(prompt) for name, prompt, _ in CASES}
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
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(330):
                while not server.started:
                    if task.done():
                        raise RuntimeError("Startup failed")
                    await asyncio.sleep(0.05)
                await exercise(base, audio, report)
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", required=True, action="store_true")
    parser.parse_args()
    report = {"passed": False, "planned_turns": 16}
    try:
        asyncio.run(smoke(report))
    except Exception as exc:
        report.update(passed=False, error=type(exc).__name__)
    print(json.dumps(report))
    raise SystemExit(0 if report["passed"] else 1)
