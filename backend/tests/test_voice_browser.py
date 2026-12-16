"""Optional integration check after 'pnpm build' in frontend.

From backend: MERIDIAN_BROWSER_TEST=1 uv run pytest -q tests/test_voice_browser.py
Requires Chrome. The physical mic, speakers and hosted providers are not used.
Only Gemini's remote WebSocket is replaced. The browser uses Chromium fake capture.
"""

import asyncio
import base64
import json
import math
import os
import socket
import struct
import wave
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn
from google.genai import live

from app import mock_enterprise
from app.config import settings
from app.main import app
from app.voice.session_controller import active_calls

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
BROWSER = """
const { chromium, expect } = require('@playwright/test')
;(async () => {
  const browser = await chromium.launch({channel:'chrome', headless:true,
    args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio',
      '--use-file-for-fake-audio-capture='+process.argv[2]]})
  try {
    const page = await browser.newPage({permissions:['microphone']})
    const errors = []
    page.on('pageerror', error => errors.push(error.name))
    page.setDefaultTimeout(7000)
    await page.goto(process.argv[1])
    const button = name => page.getByRole('button',{name,exact:true})
    // A one-second spoken reply can fit between Playwright's backoff polls.
    // Observe the visible state on animation frames, including short answers.
    const phase = state => page.waitForFunction(
      value => document.querySelector('.call')?.dataset.state === value, state,
      {polling:'raf',timeout:7000})
    await button('Start call').click()
    await phase('greeting')
    await button('Interrupt by voice: Off').click()
    await phase('listening')
    await phase('speaking')
    await expect(page.getByText('Stopped',{exact:true})).toBeVisible()
    await expect(page.getByText('Am I eligible for early payoff?',{exact:true})).toBeVisible()
    await expect(page.getByText('Your payoff review is ready.',{exact:false})).toBeVisible()
    await phase('listening')
    await button('Mute').click()
    await phase('muted')
    await button('Unmute').click()
    await button('Push-to-talk: Off').click()
    await button('Hold to talk').focus()
    await page.keyboard.down('Space')
    await phase('listening')
    await page.keyboard.up('Space')
    await button('End').click()
    await phase('idle')
    expect(errors).toEqual([])
    console.log('Chrome '+browser.version()+' fake capture, stop, new intent, mute, PTT, end passed')
  } finally {
    await browser.close()
  }
})().catch(error=>{console.error(error);process.exitCode=1})
"""


class Remote:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.frames = 0
        self.replaced = False
        self.results = []
        self.ended = False

    def emit(self, **data):
        self.incoming.put_nowait(json.dumps(data).encode())

    def speak(self, text, complete):
        self.emit(
            serverContent={
                "outputTranscription": {"text": text},
                "modelTurn": {
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": "audio/pcm;rate=24000",
                                "data": base64.b64encode(b"\x00\x04\x00\xfc" * 12000).decode(),
                            }
                        }
                    ]
                },
                "turnComplete": complete,
            }
        )

    def question(self, text, name):
        self.emit(serverContent={"inputTranscription": {"text": text, "finished": True}})
        self.emit(toolCall={"functionCalls": [{"id": name, "name": name, "args": {}}]})

    async def send(self, payload):
        message = json.loads(payload)
        if "setup" in message:
            assert message["setup"]["tools"]
            self.emit(setupComplete={"sessionId": "fake"})
        elif "realtime_input" in message:
            media = message["realtime_input"]
            if "activityStart" in media:
                if self.frames >= 20 and not self.replaced:
                    self.replaced = True
                    self.emit(serverContent={"interrupted": True})
                    self.emit(toolCallCancellation={"ids": ["failed_payments"]})
                    self.question("Am I eligible for early payoff?", "early_payoff")
                return
            if "activityEnd" in media:
                self.ended = True
                return
            audio = media["audio"]
            pcm = base64.urlsafe_b64decode(audio["data"])
            if len(pcm) == 6400:
                # The adapter adds a silent decoder tail only on manual release.
                assert self.results == ["early_payoff"] and not any(pcm)
                return
            assert len(pcm) == 640
            self.frames += 1
            if self.frames == 20:
                for sid in active_calls:
                    mock_enterprise.set_chaos(sid, "slow_payments")
                self.question("Show failed payments.", "failed_payments")
                self.speak("Checking payments.", False)
        elif "tool_response" in message:
            response = message["tool_response"]["functionResponses"][0]
            self.results.append(response["id"])
            assert response["response"]["calculations"][0]["kind"] == "eligibility"
            self.speak("Your payoff review is ready.", True)

    async def recv(self, **_):
        return await self.incoming.get()


def two_utterances(path):
    # Chrome's default repeating beeps can start a *third* activity and
    # legitimately cancel the replacement lookup. Two sweeps exercise the
    # real capture worklet and VAD, then leave time for uninterrupted playout.
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        # Allow the bundled welcome and speaker tail to finish before talking.
        out.writeframes(bytes(16000 * 2 * 4))
        for _ in range(2):
            samples = (
                int(12000 * math.sin(2 * math.pi * (180 * t + 200 * t * t)))
                for t in (i / 16000 for i in range(12000))
            )
            out.writeframes(struct.pack("<12000h", *samples))
            out.writeframes(bytes(22400))
        out.writeframes(bytes(16000 * 2 * 12))


@pytest.mark.skipif(os.environ.get("MERIDIAN_BROWSER_TEST") != "1", reason="Opt-in headless Chrome test")
async def test_browser_websocket(monkeypatch, tmp_path):
    assert (FRONTEND / "dist" / "index.html").exists(), "Build frontend first"
    remote = Remote()
    audio = tmp_path / "two-utterances.wav"
    two_utterances(audio)

    @asynccontextmanager
    async def connect(uri, **kwargs):
        assert ".v1beta.GenerativeService.BidiGenerateContent" in uri
        assert "offline-test" not in uri
        yield remote

    monkeypatch.setattr(live, "ws_connect", connect)
    monkeypatch.setattr(settings, "gemini_api_key", "offline-test")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        monkeypatch.setattr(settings, "origins", [base])
        monkeypatch.setattr(settings, "internal_base_url", base)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    await asyncio.sleep(0.02)
            process = await asyncio.create_subprocess_exec(
                "node", "-e", BROWSER, base, str(audio), cwd=FRONTEND
            )
            assert await asyncio.wait_for(process.wait(), 30) == 0
            assert remote.frames >= 55 and remote.replaced and remote.results == ["early_payoff"]
        finally:
            server.should_exit = True
            await asyncio.wait_for(serving, 5)


def test_greeting_integrity_matches_packaged_audio():
    import hashlib

    lib = FRONTEND / "src/lib"
    digest = hashlib.sha256((lib / "welcome.pcm").read_bytes()).digest()
    integrity = "sha256-" + base64.b64encode(digest).decode("ascii")
    assert f"integrity: '{integrity}'" in (lib / "voiceClient.ts").read_text()
