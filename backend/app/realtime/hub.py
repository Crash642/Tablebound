"""WebSocket fan-out. The role is decided by the server at connect time, never by message content.

Ordering: broadcasts are enqueued while the command lock is held, and each connection
has one FIFO queue drained by one sender task, so every client sees revisions in
commit order. A client that cannot keep up (queue full) is disconnected; on reconnect
it receives a full snapshot.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

from app.domain.state import SessionState, gm_view, public_view

QUEUE_MAX = 200


@dataclass(eq=False)
class Conn:
    ws: WebSocket
    role: str  # gm | display
    session_id: str
    display_info: dict[str, Any] | None = None
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(QUEUE_MAX))
    sender: asyncio.Task | None = None


def view_for(role: str, state: SessionState) -> dict[str, Any]:
    if role == "gm":
        return gm_view(state)
    return public_view(state).model_dump(mode="json")


@dataclass
class Hub:
    conns: set[Conn] = field(default_factory=set)
    loop: asyncio.AbstractEventLoop | None = None  # the loop that owns the queues

    async def attach(self, c: Conn) -> None:
        self.loop = asyncio.get_running_loop()
        self.conns.add(c)
        c.sender = asyncio.create_task(self._drain(c))

    async def detach(self, c: Conn) -> None:
        self.conns.discard(c)
        if c.sender:
            c.sender.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await c.sender

    async def _drain(self, c: Conn) -> None:
        try:
            while True:
                msg = await c.queue.get()
                if msg is None:
                    await c.ws.close(code=4401)
                    return
                await c.ws.send_json(msg)
        except Exception:
            self.conns.discard(c)

    def send(self, c: Conn, msg: dict[str, Any] | None) -> None:
        try:
            c.queue.put_nowait(msg)
        except asyncio.QueueFull:
            self.conns.discard(c)
            with contextlib.suppress(Exception):
                c.sender and c.sender.cancel()
            asyncio.create_task(self._close(c))

    @staticmethod
    async def _close(c: Conn) -> None:
        with contextlib.suppress(Exception):
            await c.ws.close(code=1013)

    def state_message(self, role: str, state: SessionState) -> dict[str, Any]:
        return {"type": "state", "role": role, "state": view_for(role, state)}

    def broadcast_state(self, session_id: str, state: SessionState) -> None:
        for c in list(self.conns):
            if c.session_id == session_id:
                self.send(c, self.state_message(c.role, state))

    def broadcast_displays(self, session_id: str) -> None:
        infos = [c.display_info for c in self.conns
                 if c.session_id == session_id and c.role == "display" and c.display_info]
        for c in list(self.conns):
            if c.session_id == session_id and c.role == "gm":
                self.send(c, {"type": "displays", "displays": infos})
