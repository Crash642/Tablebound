"""Browser-borne attacks on a loopback service (ADR-0003, ADR-0005).

"GM = loopback client" is only safe if a web page open in the GM's own browser cannot act
as that client. Two checks, applied to every HTTP request and WebSocket:

1. Main listener: the Host header must be a loopback name. A DNS-rebinding page
   (evil.example resolving to 127.0.0.1) arrives with Host: evil.example and is refused,
   so it can neither read GM state nor send commands.
2. Any state-changing request (non-GET/HEAD/OPTIONS) and any WebSocket that carries an
   Origin header must come from the same origin as the Host. Browsers always send Origin
   for cross-site POSTs and WebSockets, so "simple" cross-site requests (form posts,
   multipart uploads, WS role=gm) are refused. Non-browser clients send no Origin.

The LAN listener skips check 1 (its Host is the LAN address) but keeps check 2; its
requests additionally need a device token anyway.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.responses import JSONResponse
from starlette.websockets import WebSocketClose

from app.services.lan import is_lan

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _hostname(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("["):
        return host.split("]", 1)[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


class LocalGuard:
    def __init__(self, app, allowed_hosts: frozenset[str] = LOOPBACK_HOSTS):
        self.app = app
        self.allowed = frozenset(h.lower() for h in allowed_hosts)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = {k.lower(): v for k, v in scope.get("headers", [])}
            host = headers.get(b"host", b"").decode("latin-1")
            origin = headers.get(b"origin")
            reason = None
            if not is_lan(scope) and _hostname(host) not in self.allowed:
                reason = "host"
            elif origin is not None and (scope["type"] == "websocket" or scope.get("method") not in SAFE_METHODS):
                if urlsplit(origin.decode("latin-1")).netloc.lower() != host.lower():
                    reason = "origin"
            if reason:
                if scope["type"] == "websocket":
                    await WebSocketClose(code=4403)(scope, receive, send)
                else:
                    await JSONResponse(status_code=403, content={"error": {
                        "code": f"forbidden_{reason}",
                        "message": "Запрос с чужого сайта или адреса отклонён"}})(scope, receive, send)
                return
        await self.app(scope, receive, send)
