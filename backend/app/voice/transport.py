"""The controller owns ordering. Only the two socket writers perform I/O."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from fastapi import WebSocket
from google.genai.types import LiveServerMessage

from app.platform_core.state_store import SessionState


@dataclass(frozen=True)
class Command:
    kind: str
    data: dict | bytes | list
    generation: int | None = None


class Provider(Protocol):
    def messages(self) -> AsyncIterator[LiveServerMessage]: ...
    async def send(self, command: Command) -> None: ...


class Browser:
    def __init__(self, ws: WebSocket, session: SessionState):
        self.ws = ws
        self.session = session
        self.queue: asyncio.Queue[tuple[int | None, bytes | dict]] = asyncio.Queue(128)

    def emit(self, event: dict | bytes, generation: int | None = None):
        # Control events without a generation (notably flush) survive an
        # invalidation. PCM and turn events queued before it do not.
        self.queue.put_nowait((generation, event))

    async def write(self):
        while True:
            generation, event = await self.queue.get()
            try:
                if generation is not None and generation != self.session.generation:
                    continue
                async with asyncio.timeout(3):
                    if isinstance(event, bytes):
                        await self.ws.send_bytes(event)
                    else:
                        await self.ws.send_json(event)
            finally:
                self.queue.task_done()
