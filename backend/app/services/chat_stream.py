"""Transport für Status und Ergebnis eines einzelnen Chat-Aufrufs."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from threading import Event
from typing import Literal

from pydantic import BaseModel
from starlette.responses import StreamingResponse
from starlette.types import Send

from app.schemas.chat import MessageExchangeResponse
from app.services.chat_progress import ChatProgress, ProgressCallback


class ChatStreamError(BaseModel):
    code: Literal["generation_unavailable", "chat_not_found", "storage_error", "internal_error"]
    message: str


class StatusEvent(BaseModel):
    event: Literal["status"] = "status"
    data: ChatProgress


class ResultEvent(BaseModel):
    event: Literal["result"] = "result"
    data: MessageExchangeResponse


class ErrorEvent(BaseModel):
    event: Literal["error"] = "error"
    data: ChatStreamError


StreamEvent = StatusEvent | ResultEvent | ErrorEvent
StreamWork = Callable[[ProgressCallback], ResultEvent | ErrorEvent]
HEARTBEAT_SECONDS = 15


def _encode(event: StreamEvent) -> str:
    return f"event: {event.event}\ndata: {event.data.model_dump_json(exclude_none=event.event == 'status')}\n\n"


class ChatStreamingResponse(StreamingResponse):
    media_type = "text/event-stream"

    def __init__(self, events: AsyncGenerator[str, None], status_code: int = 200) -> None:
        self.events = events
        super().__init__(events, status_code=status_code, headers={
            "Cache-Control": "no-cache, no-store, no-transform",
            "X-Accel-Buffering": "no",
        })

    async def stream_response(self, send: Send) -> None:
        # Schließt den Generator auch dann, wenn das Schreiben eines Chunks
        # nach einem Disconnect fehlschlägt.
        async with aclosing(self.events):
            await super().stream_response(send)


async def stream_events(work: StreamWork) -> AsyncGenerator[str, None]:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[StreamEvent] = asyncio.Queue()
    disconnected = Event()

    def enqueue(event: StreamEvent) -> None:
        if not disconnected.is_set():
            queue.put_nowait(event)

    def publish(event: StreamEvent) -> None:
        if not disconnected.is_set():
            try:
                loop.call_soon_threadsafe(enqueue, event)
            except RuntimeError:
                # Der Server kann den Event-Loop während des Beendens schließen.
                # Die Datenbankarbeit läuft davon unabhängig zu Ende.
                disconnected.set()

    def run() -> None:
        publish(work(lambda event: publish(StatusEvent(data=event))))

    # Der Worker wird einmal eingereiht. Ein Disconnect beendet nur die
    # Übertragung. Der Worker beendet seine Transaktion und schließt die Session.
    loop.run_in_executor(None, run)
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            yield _encode(event)
            if event.event != "status":
                return
    finally:
        disconnected.set()
        while not queue.empty():
            queue.get_nowait()
