"""GPT-04: turning the LAN off while phones hold open sockets is bounded — the listener asks them to close, gives them
a short grace period, then tears down by force. The status says «stopping» until the port is released, never «off»
over a half-stopped server, and the LAN can be turned on again on the same port right after."""

import asyncio
import base64
import os
import socket
import time

from app.services import lan as lan_mod
from app.services.lan import LanServer


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def _hanging_app(scope, receive, send):
    """A handler that never finishes: an accepted WebSocket that waits on nothing the server can end, and an HTTP
    request that never answers."""
    if scope["type"] == "websocket":
        await receive()                                   # websocket.connect
        await send({"type": "websocket.accept"})
        await asyncio.Event().wait()
    elif scope["type"] == "http":
        await asyncio.Event().wait()


def _open_ws(port: int) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    assert b"101" in s.recv(1024).split(b"\r\n", 1)[0]
    return s


def _open_http(port: int) -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(f"GET /hang HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
    return s


def test_stop_with_hanging_sockets_is_bounded_and_the_lan_turns_on_again(monkeypatch):
    monkeypatch.setattr(lan_mod, "GRACEFUL_S", 0.5)
    monkeypatch.setattr(lan_mod, "STOP_S", 3.0)
    port = _free_port()
    server = LanServer(app=_hanging_app, host="127.0.0.1", port=port)

    async def scenario():
        await server.start()
        assert server.status()["enabled"] is True
        loop = asyncio.get_running_loop()
        socks = [await loop.run_in_executor(None, _open_ws, port),
                 await loop.run_in_executor(None, _open_http, port)]
        await asyncio.sleep(0.2)

        stop = asyncio.create_task(server.stop())
        await asyncio.sleep(0.05)
        mid = server.status()
        assert mid["stopping"] is True and mid["enabled"] is False   # not «off» while the port is still held
        t0 = time.monotonic()
        await stop
        took = time.monotonic() - t0
        assert took < 3.5, took                                     # bounded, never the 120 s of the audit
        st = server.status()
        assert st["enabled"] is False and st["stopping"] is False and st["error"] is None
        for s in socks:
            s.close()

        with socket.socket() as probe:                             # the port is really released
            probe.bind(("127.0.0.1", port))

        await server.start()                                       # and the LAN turns on again on the same port
        assert server.status()["enabled"] is True
        await server.stop()
        assert server.status()["enabled"] is False

    asyncio.run(scenario())


def test_stop_twice_and_stop_when_off_are_harmless():
    server = LanServer(app=_hanging_app, host="127.0.0.1", port=_free_port())

    async def scenario():
        await server.stop()
        await server.start()
        await asyncio.gather(server.stop(), server.stop())
        assert server.status()["enabled"] is False and server.status()["stopping"] is False

    asyncio.run(scenario())
