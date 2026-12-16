"""Replay the hosted card prompts locally with Mac speech, real ASR and an isolated ledger.

From backend, run 'uv run --frozen python ../scripts/replay_card_reads.py'.
Requires say, ffmpeg and the installed English model. No provider connection or
remote reply audio. Playback deliberately follows the actual 20 ms capture clock.
"""

import asyncio
import os
import sys
import tempfile
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx

import preview_trials as trials


async def replay():
    from app.main import app
    from app.platform_core import connector_runtime, orchestrator
    from app.platform_core.state_store import sessions
    from app.voice import gemini_live, quick_read, read_model

    decoder = read_model.load()
    if not decoder:
        raise SystemExit("Install the English recognizer with make voice-model first.")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(base_url="http://localhost", transport=httpx.ASGITransport(app=app)) as client,
    ):
        connector_runtime.client = client
        response = await client.post("/api/auth/session", json={"workflow_id": "credit_cards"})
        session = sessions[response.raise_for_status().json()["session_id"]]
        results = []

        def select(text):
            selection = quick_read.select(session, text)
            if selection:
                results.append((text, selection))
            return bool(selection)

        sink = AsyncMock()
        provider = gemini_live.GeminiLive(sink, recognize=partial(quick_read.recognize_card, decoder))
        provider.route_read = select
        for index, (case, (prompt, merchant)) in enumerate(trials.CARDS.items()):
            results.clear()
            pcm = trials.voice.synthesize(prompt)
            frames = bytes(65 * 640 if index else 0) + pcm + bytes(30 * 640)
            loop = asyncio.get_running_loop()
            start = loop.time()
            for offset in range(0, len(frames), 640):
                await provider.audio(frames[offset : offset + 640])
                await asyncio.sleep(max(0, start + (offset + 640) / 32000 - loop.time()))
            if len(results) != 1 or sink.send_realtime_input.called:
                raise SystemExit(f"{case} did not produce exactly one local read.")
            [(text, (tool, args))] = results
            if tool != "review_charge":
                raise SystemExit(f"Unexpected tool on {case}.")
            events = await orchestrator.execute(
                session, await orchestrator.begin_turn(session), text,
                channel="voice", tool_name=tool, arguments=args,
            )
            cards = [e for e in events if e["type"] == "calculation"]
            expected = trials.CardSocket(sink, merchant).expected
            if len(cards) != 1 or not trials.matches(cards[0], expected) or session.pending_action_id:
                raise SystemExit(f"Unexpected evidence or proposal on {case}.")
            print(case, "verified locally", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(
            GEMINI_API_KEY="", OPENROUTER_API_KEY="", DB_PATH=str(Path(tmp) / "cards.sqlite"),
            ALLOW_OPERATOR="false", PREVIEW_LIMITS="true",
        )
        asyncio.run(replay())
