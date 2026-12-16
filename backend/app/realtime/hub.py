"""WebSocket fan-out. The role is decided by the server at connect time, never by message content.

Ordering: broadcasts are enqueued while the command lock is held, and each connection
has one FIFO queue drained by one sender task, so every client sees revisions in
commit order. A client that cannot keep up (queue full) is disconnected; on reconnect
it receives a full snapshot (no replay of ephemeral messages such as dice animations).
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi import WebSocket

from app.domain.state import SessionState, public_view, remote_view

QUEUE_MAX = 200


@dataclass(eq=False)
class Conn:
    ws: WebSocket
    role: str  # gm | display | remote | player
    session_id: str
    device_id: str | None = None
    hero_id: str | None = None  # role "hero": the seat's hero (follow-up E3)
    display_info: dict[str, Any] | None = None
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(QUEUE_MAX))
    sender: asyncio.Task | None = None


def view_for(role: str, state: SessionState, hero_id: str | None = None) -> dict[str, Any]:
    if role == "hero":
        from app.adventure.views import hero_view
        return hero_view(state, hero_id or "")
    if role == "gm":
        from app.domain.state import gm_view
        return gm_view(state)  # identical to the full state except for blind campaigns (N5)
    if role == "remote":
        return remote_view(state).model_dump(mode="json")
    if role == "player":
        from app.adventure.views import player_view
        return player_view(state)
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

    def state_message(self, role: str, state: SessionState, hero_id: str | None = None) -> dict[str, Any]:
        return {"type": "state", "role": role, "state": view_for(role, state, hero_id)}

    def broadcast_state(self, session_id: str, state: SessionState) -> None:
        for c in list(self.conns):
            if c.session_id == session_id:
                self.send(c, self.state_message(c.role, state, c.hero_id))

    def broadcast_live(self, session_id: str, audience: frozenset[str], msg: dict[str, Any]) -> None:
        for c in list(self.conns):
            if c.session_id == session_id and c.role in audience:
                self.send(c, msg)

    def broadcast_all(self, msg: dict[str, Any], where: Callable[[Conn], bool] = lambda c: True) -> None:
        for c in list(self.conns):
            if where(c):
                self.send(c, msg)

    def broadcast_displays(self, session_id: str) -> None:
        infos = [c.display_info for c in self.conns
                 if c.session_id == session_id and c.role == "display" and c.display_info]
        for c in list(self.conns):
            if c.session_id == session_id and c.role == "gm":
                self.send(c, {"type": "displays", "displays": infos})

    def revoke_device(self, device_id: str) -> None:
        """Drops what is still queued for the device (it may be private) and closes the
        socket; the connection gets no further broadcasts. Safe to call from any thread:
        off the owning loop the work is handed over with call_soon_threadsafe (audit А-03)."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if self.loop is not None and running is not self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self._revoke_now, device_id)
            return
        self._revoke_now(device_id)

    def _revoke_now(self, device_id: str) -> None:
        for c in list(self.conns):
            if c.device_id == device_id:
                self.conns.discard(c)
                while not c.queue.empty():
                    c.queue.get_nowait()
                c.queue.put_nowait(None)  # sentinel: close with 4401
