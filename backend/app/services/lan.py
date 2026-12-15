"""Explicitly enabled LAN listener for the GM remote (ADR-0005).

The main listener stays on 127.0.0.1 (trusted GM + display). When the GM turns LAN
on, a second uvicorn server is started IN THE SAME event loop and process, serving
the same app wrapped so every request is marked `tabletop_lan`: such requests are
never GM — they need a paired device token. Turning LAN off stops the listener.
LAN is off after every restart; paired devices stay valid until revoked.
"""

from __future__ import annotations

import asyncio
import os
import socket
from typing import Any

import segno
import uvicorn


def mark_lan(app: Any):
    async def lan_app(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = dict(scope)
            scope["tabletop_lan"] = True
        await app(scope, receive, send)

    return lan_app


def is_lan(scope: dict) -> bool:
    return bool(scope.get("tabletop_lan"))


def local_ipv4() -> list[str]:
    """Best-effort private addresses of this machine; no packets are sent."""
    ips: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # UDP "connect" only selects a route; nothing is transmitted
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127.") and not ip.startswith("169.254."))


def qr_svg(url: str) -> str:
    return segno.make(url, error="m").svg_inline(scale=6, dark="#000", light="#fff")


class LanServer:
    def __init__(self, app: Any, host: str, port: int):
        self.app, self.host, self.port = app, host, port
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task | None = None
        self._switch = asyncio.Lock()  # enable/disable never interleave

    @property
    def running(self) -> bool:
        return self._server is not None

    def _bind(self) -> socket.socket:
        """Bind ourselves: uvicorn exits the process (SystemExit) on a busy port (audit M1-11)."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name == "nt":  # nobody may share or steal the port while we listen
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host or "0.0.0.0", self.port))
        except OSError as e:
            sock.close()
            raise OSError(f"Порт {self.port} для локальной сети занят другой программой. "
                          f"Закройте её или задайте другой порт (TABLETOP_LAN_PORT).") from e
        return sock

    async def start(self) -> None:
        async with self._switch:
            if self.running:
                return
            sock = self._bind()
            config = uvicorn.Config(mark_lan(self.app), host=self.host, port=self.port, lifespan="off",
                                    log_level="warning", ws="websockets")
            config.load()
            server = uvicorn.Server(config)
            server.lifespan = config.lifespan_class(config)
            try:
                await server.startup(sockets=[sock])  # no signal handlers: the main server owns Ctrl+C
            except SystemExit:
                server.should_exit = True
            if server.should_exit:
                sock.close()
                raise OSError(f"Не удалось открыть порт {self.port} для локальной сети")
            self._server = server
            self._task = asyncio.create_task(server.main_loop())

    async def stop(self) -> None:
        async with self._switch:
            server, task = self._server, self._task
            self._server = self._task = None
            if server is None:
                return
            server.should_exit = True
            if task is not None:
                await task
            await server.shutdown()

    def urls(self) -> list[str]:
        hosts = local_ipv4() if self.host in ("0.0.0.0", "") else [self.host]
        return [f"http://{h}:{self.port}" for h in hosts]
