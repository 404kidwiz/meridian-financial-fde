"""First-frame authentication keeps bearer credentials out of access logs."""

import asyncio
import json
import time
from contextlib import suppress
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.auth.jwt_guard import authenticate
from app.config import settings
from app.platform_core import preview_limits
from app.voice.session_controller import Call, active_calls
from app.voice.transport import Browser

router = APIRouter()


def decode(frame):
    text = frame.get("text")
    if not text or len(text) > 4096:
        raise ValueError("Invalid control frame")
    message = json.loads(text)
    if not isinstance(message, dict):
        raise TypeError("Invalid control")
    return message


async def read(ws, call):
    while not call.stop.is_set():
        frame = await ws.receive()
        if frame["type"] == "websocket.disconnect":
            return
        if call.session.retired:
            return
        data = frame.get("bytes")
        if data is None:
            await call.control(decode(frame))
        elif len(data) == 640:
            await call.receive_audio(data)
        else:
            raise ValueError("Expected a 20ms frame")


@router.websocket("/ws/voice/{session_id}")
async def voice(ws: WebSocket, session_id: str):
    origin = ws.headers.get("origin")
    if (
        origin not in settings.origins
        or ws.query_params
        or (
            ws.url.scheme != "wss" and urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1")
        )
    ):
        await ws.close(code=4403)
        return
    await ws.accept()
    try:
        message = decode(await asyncio.wait_for(ws.receive(), 5))
        if message.get("type") != "authenticate" or not isinstance(message.get("token"), str):
            raise ValueError("Authenticate before sending audio")
        session = authenticate(message["token"])
        if session.session_id != session_id:
            raise ValueError("Wrong session")
    except (TypeError, ValueError, HTTPException, TimeoutError, WebSocketDisconnect):
        await ws.close(code=4401)
        return
    if not settings.gemini_api_key:
        await ws.send_json(
            {
                "type": "error",
                "scope": "connection",
                "message": "Voice is not configured. Keep typing.",
                "retryable": False,
            }
        )
        await ws.close(code=4403)
        return
    with preview_limits.voice_slot() as admitted:
        if not admitted:
            await preview_error(ws, "All preview voice lines are busy. Continue in text or retry later.")
            return
        await serve(ws, session, message.get("paused") is True)


async def preview_error(ws, message):
    await ws.send_json({"type": "error", "scope": "connection", "message": message, "retryable": False})
    await ws.close(code=4429)


async def serve(ws, session, paused):
    session_id = session.session_id
    if old := active_calls.get(session_id):
        old.stop.set()
    browser = Browser(ws, session)
    call = active_calls[session_id] = Call(session, browser, paused=paused)
    tasks = [
        asyncio.create_task(coro)
        for coro in (read(ws, call), browser.write(), call.run(), call.stop.wait())
    ]
    code = 1000
    lifetime = max(0, session.expires_at - time.time())
    capped = settings.preview_limits and lifetime > preview_limits.MAX_CALL_SECONDS
    try:
        done, _ = await asyncio.wait(
            tasks,
            timeout=preview_limits.MAX_CALL_SECONDS if capped else lifetime,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if not done:
            code = 4429 if capped else 4401
        for task in done:
            task.result()
    except (
        TypeError,
        ValueError,
        asyncio.QueueFull,
        TimeoutError,
        WebSocketDisconnect,
        RuntimeError,
        OSError,
    ):
        code = 4400
    finally:
        if active_calls.get(session_id) is call:
            del active_calls[session_id]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        with suppress(asyncio.QueueFull):
            await call.close()
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            if code == 4429:
                await preview_error(ws, "The preview call time limit was reached. Continue in text.")
            else:
                await ws.close(code=code)
