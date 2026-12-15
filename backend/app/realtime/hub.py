"""WebSocket fan-out. The role is decided by the server at connect time, never by message content."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket

from app.domain.state import SessionState, public_view

Role = Literal["gm", "display"]


@dataclass(eq=False)
class Conn:
    ws: WebSocket
    role: Role
    session_id: str
    display_info: dict[str, Any] | None = None


@dataclass
class Hub:
    conns: set[Conn] = field(default_factory=set)

    def message_for(self, role: Role, state: SessionState) -> dict[str, Any]:
        body = state.model_dump(mode="json") if role == "gm" else public_view(state).model_dump(mode="json")
        return {"type": "state", "role": role, "state": body}

    async def _send(self, c: Conn, msg: dict[str, Any]) -> None:
        try:
            await c.ws.send_json(msg)
        except Exception:
            self.conns.discard(c)

    async def broadcast_state(self, session_id: str, state: SessionState) -> None:
        targets = [c for c in self.conns if c.session_id == session_id]
        await asyncio.gather(*(self._send(c, self.message_for(c.role, state)) for c in targets))

    async def broadcast_displays(self, session_id: str) -> None:
        infos = [c.display_info for c in self.conns
                 if c.session_id == session_id and c.role == "display" and c.display_info]
        gms = [c for c in self.conns if c.session_id == session_id and c.role == "gm"]
        await asyncio.gather(*(self._send(c, {"type": "displays", "displays": infos}) for c in gms))
