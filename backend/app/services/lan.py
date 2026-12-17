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
        self.last_error: str | None = None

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
            try:
                sock = self._bind()
            except OSError as e:
                self.last_error = str(e)
                raise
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
                self.last_error = f"Не удалось открыть порт {self.port} для локальной сети"
                raise OSError(self.last_error)
            self._server, self.last_error = server, None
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

    def status(self) -> dict:
        """D20: what the GM needs to connect a phone — state, addresses and a short diagnosis.

        Diagnostic codes (never secrets, never the pairing code):
          no_interface   no private IPv4 address: the computer is not on a local network (Wi-Fi/cable)
          loopback_only  the listener is bound to 127.x (TABLETOP_LAN_HOST): other devices cannot reach it
          self_check     the listener does not answer on an address of this computer
          last_error     the last enable attempt failed (busy port...): see `error`
        A firewall cannot be checked from inside: the hint is always given while LAN is on."""
        all_ifaces = self.host in ("0.0.0.0", "")
        addrs = local_ipv4() if all_ifaces else [self.host]
        diag: list[str] = []
        if all_ifaces and not addrs:
            diag.append("no_interface")
        if self.host.startswith("127."):
            diag.append("loopback_only")
        checks = []
        if self.running:
            for a in addrs:
                ok = _answers(a, self.port)
                checks.append({"address": a, "ok": ok})
                if not ok and "self_check" not in diag:
                    diag.append("self_check")
        if self.last_error and not self.running:
            diag.append("last_error")
        return {"enabled": self.running, "port": self.port, "addresses": addrs,
                "urls": [f"http://{a}:{self.port}" for a in addrs] if self.running else [],
                "join_path": "/play/join", "diagnostics": diag, "checks": checks,
                "error": self.last_error if not self.running else None}


def _answers(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False
