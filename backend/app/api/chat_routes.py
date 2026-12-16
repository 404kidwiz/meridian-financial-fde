import asyncio
import json
import logging
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from app.auth.jwt_guard import current_session
from app.platform_core import preview_limits
from app.platform_core.orchestrator import begin_turn, execute
from app.voice.session_controller import push_context_delta

router = APIRouter()


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: str
    workflow_id: str
    client_turn_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1, max_length=2000)


@router.post("/api/chat/turn")
async def chat(body: Input, s=Depends(current_session)):
    if body.session_id != s.session_id or body.workflow_id != s.workflow_id:
        raise HTTPException(403, "Select your active account")
    if not preview_limits.chat_turns.allow():
        raise HTTPException(429, "Preview message limit reached. Please try again later.")
    turn = await begin_turn(s)
    await push_context_delta(s.session_id, {"kind": "text_start"})

    async def run():
        try:
            for item in await execute(s, turn, body.message):
                turn.events.put_nowait(item)
        except Exception as exc:
            logging.getLogger("meridian").warning("Turn failed (%s)", type(exc).__name__)
            turn.events.put_nowait(
                turn.event(
                    "error",
                    scope="turn",
                    retryable=True,
                    message="Unable to complete this lookup. Please try again.",
                )
            )
        finally:
            turn.events.put_nowait(None)

    async def stream():
        task = asyncio.create_task(run())
        try:
            while s.current(turn):
                event = await turn.events.get()
                if event is None or not s.current(turn):
                    break
                yield "data: " + json.dumps(event, separators=(",", ":")) + "\n\n"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if s.current(turn):
                await push_context_delta(s.session_id, {"kind": "text_done"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"},
    )
