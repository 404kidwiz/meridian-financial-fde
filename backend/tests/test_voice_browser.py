"""Optional integration check after 'pnpm build' in frontend.

From backend: MERIDIAN_BROWSER_TEST=1 uv run pytest -q tests/test_voice_browser.py
Requires Chrome. The physical mic, speakers and hosted providers are not used.
Only Gemini's remote WebSocket is replaced. The browser uses Chromium fake capture.
"""

import asyncio
import base64
import json
import os
import socket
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
    args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--mute-audio']})
  try {
    const page = await browser.newPage({permissions:['microphone']})
    const errors = []
    page.on('pageerror', error => errors.push(error.name))
    page.setDefaultTimeout(7000)
    await page.goto(process.argv[1])
    const button = name => page.getByRole('button',{name,exact:true})
    const phase = state => expect(page.locator('.call')).toHaveAttribute('data-state',state)
    await button('Start call').click()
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
                                "data": base64.b64encode(bytes(48000)).decode(),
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
                return
            if "activityEnd" in media:
                self.ended = True
                return
            audio = media["audio"]
            assert len(base64.urlsafe_b64decode(audio["data"])) == 640
            self.frames += 1
            if self.frames == 20:
                for sid in active_calls:
                    mock_enterprise.set_chaos(sid, "slow_payments")
                self.question("Show failed payments.", "failed_payments")
                self.speak("Checking payments.", False)
            if self.frames == 55:
                self.emit(serverContent={"interrupted": True})
                self.emit(toolCallCancellation={"ids": ["failed_payments"]})
                self.question("Am I eligible for early payoff?", "early_payoff")
        elif "tool_response" in message:
            response = message["tool_response"]["functionResponses"][0]
            self.results.append(response["id"])
            assert response["response"]["calculations"][0]["kind"] == "eligibility"
            self.speak("Your payoff review is ready.", True)

    async def recv(self, **_):
        return await self.incoming.get()


@pytest.mark.skipif(os.environ.get("MERIDIAN_BROWSER_TEST") != "1", reason="Opt-in headless Chrome test")
async def test_browser_websocket(monkeypatch):
    assert (FRONTEND / "dist" / "index.html").exists(), "Build frontend first"
    remote = Remote()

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
            process = await asyncio.create_subprocess_exec("node", "-e", BROWSER, base, cwd=FRONTEND)
            assert await asyncio.wait_for(process.wait(), 30) == 0
            assert remote.frames >= 55 and remote.results == ["early_payoff"]
        finally:
            server.should_exit = True
            await asyncio.wait_for(serving, 5)
