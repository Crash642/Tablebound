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
import time
from typing import Any

import segno
import uvicorn


# What a device on the LAN may send in one request: commands, pairing, answers — small JSON. Uploads and imports are
# computer-only, so a bigger body is refused before anything reads it (audit C-SRV-02: an unpaired client could make
# the computer buffer hundreds of MiB before the 401).
LAN_MAX_BODY = 2 * 1024 * 1024


LAN_HIDDEN = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})


async def _not_found(send: Any) -> None:
    body = b'{"detail":"Not Found"}'
    await send({"type": "http.response.start", "status": 404,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


async def _too_large(send: Any) -> None:
    body = b'{"detail":"Request body too large"}'
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def mark_lan(app: Any, on_request: Any = None, max_body: int = LAN_MAX_BODY):
    async def lan_app(scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = dict(scope)
            scope["tabletop_lan"] = True
            if on_request is not None:
                on_request(scope)
        if scope["type"] == "http" and scope.get("path") in LAN_HIDDEN:
            await _not_found(send)                # the API description is for this computer only (audit C-SRV-06)
            return
        if scope["type"] == "http":
            declared = next((v for k, v in scope.get("headers", []) if k == b"content-length"), None)
            if declared is not None and (not declared.isdigit() or int(declared) > max_body):
                await _too_large(send)
                return
            seen = 0

            async def limited():                  # a chunked body without a length is counted as it comes
                nonlocal seen
                msg = await receive()
                if msg["type"] == "http.request":
                    seen += len(msg.get("body", b""))
                    if seen > max_body:
                        return {"type": "http.disconnect"}
                return msg

            await app(scope, limited, send)
            return
        await app(scope, receive, send)

    return lan_app


def is_lan(scope: dict) -> bool:
    return bool(scope.get("tabletop_lan"))


# P7: which address goes into the QR. A computer often has VPN and virtual adapters (OpenVPN, VMware, Hyper-V,
# WSL...) beside its Wi-Fi; a phone on the home network reaches only the real Wi-Fi/Ethernet address, so the
# addresses are ranked by adapter kind (Windows: GetAdaptersAddresses — type, description, default gateway).
_VIRTUAL = ("vmware", "virtualbox", "hyper-v", "vethernet", "wsl", "docker", "virtual", "loopback", "bluetooth",
            "npcap", "kvm", "parallels")
_VPN = ("vpn", "openvpn", "wireguard", "wintun", "tap-", "tap ", "tun", "tailscale", "zerotier", "hamachi",
        "radmin", "fortinet", "anyconnect", "pangp", "nordlynx", "dco")
_KIND_ORDER = {"wifi": 0, "ethernet": 1, "other": 2, "vpn": 3, "virtual": 4}


def _private_rank(ip: str) -> int:
    if ip.startswith("192.168."):
        return 0
    if ip.startswith("10."):
        return 1
    if ip.startswith("172."):
        return 2
    return 3


def classify_adapter(name: str, description: str, if_type: int) -> str:
    text = f"{name} {description}".lower()
    if any(k in text for k in _VIRTUAL):
        return "virtual"
    if if_type in (23, 131) or any(k in text for k in _VPN):      # PPP, tunnel
        return "vpn"
    if if_type == 71:
        return "wifi"
    if if_type == 6:
        return "ethernet"
    return "other"


def _windows_adapters() -> list[dict] | None:
    """IPv4 addresses of the adapters that are up, with name/kind/gateway (None when unavailable)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class SOCKADDR(ctypes.Structure):
            _fields_ = [("sa_family", ctypes.c_ushort), ("sa_data", ctypes.c_ubyte * 14)]

        class SOCKET_ADDRESS(ctypes.Structure):
            _fields_ = [("lpSockaddr", ctypes.POINTER(SOCKADDR)), ("iSockaddrLength", ctypes.c_int)]

        class UNICAST(ctypes.Structure):
            pass
        UNICAST._fields_ = [("Length", ctypes.c_ulong), ("Flags", ctypes.c_ulong),
                            ("Next", ctypes.POINTER(UNICAST)), ("Address", SOCKET_ADDRESS)]

        class ADAPTER(ctypes.Structure):
            pass
        ADAPTER._fields_ = [
            ("Alignment", ctypes.c_ulonglong), ("Next", ctypes.POINTER(ADAPTER)), ("AdapterName", ctypes.c_char_p),
            ("FirstUnicastAddress", ctypes.POINTER(UNICAST)), ("FirstAnycastAddress", ctypes.c_void_p),
            ("FirstMulticastAddress", ctypes.c_void_p), ("FirstDnsServerAddress", ctypes.c_void_p),
            ("DnsSuffix", ctypes.c_wchar_p), ("Description", ctypes.c_wchar_p), ("FriendlyName", ctypes.c_wchar_p),
            ("PhysicalAddress", ctypes.c_ubyte * 8), ("PhysicalAddressLength", ctypes.c_ulong),
            ("Flags", ctypes.c_ulong), ("Mtu", ctypes.c_ulong), ("IfType", ctypes.c_ulong),
            ("OperStatus", ctypes.c_int), ("Ipv6IfIndex", ctypes.c_ulong), ("ZoneIndices", ctypes.c_ulong * 16),
            ("FirstPrefix", ctypes.c_void_p), ("TransmitLinkSpeed", ctypes.c_ulonglong),
            ("ReceiveLinkSpeed", ctypes.c_ulonglong), ("FirstWinsServerAddress", ctypes.c_void_p),
            ("FirstGatewayAddress", ctypes.c_void_p)]

        fn = ctypes.windll.iphlpapi.GetAdaptersAddresses
        fn.argtypes = [wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG)]
        flags = 0x2 | 0x4 | 0x8 | 0x80          # skip anycast/multicast/dns, include gateways
        size = wintypes.ULONG(16384)
        for _ in range(4):
            buf = ctypes.create_string_buffer(size.value)
            rc = fn(2, flags, None, buf, ctypes.byref(size))
            if rc == 0:
                break
            if rc != 111:            # ERROR_BUFFER_OVERFLOW: retry with the size asked for
                return None
        else:
            return None
        out: list[dict] = []
        p = ctypes.cast(buf, ctypes.POINTER(ADAPTER))
        while p:
            a = p.contents
            if a.OperStatus == 1 and a.IfType != 24:
                kind = classify_adapter(a.FriendlyName or "", a.Description or "", a.IfType)
                u = a.FirstUnicastAddress
                while u:
                    sa = u.contents.Address.lpSockaddr
                    if sa and sa.contents.sa_family == 2:
                        ip = ".".join(str(b) for b in bytes(sa.contents.sa_data)[2:6])
                        out.append({"address": ip, "name": a.FriendlyName or "", "kind": kind,
                                    "gateway": bool(a.FirstGatewayAddress)})
                    u = u.contents.Next
            p = a.Next
        return out
    except Exception:  # noqa: BLE001 - a diagnostic aid only: fall back to the portable guess
        return None


def local_interfaces() -> list[dict]:
    """Private IPv4 addresses of this machine, best first: {address, name, kind, gateway}. No packets are sent."""
    found = _windows_adapters()
    if found is None:
        found = [{"address": ip, "name": "", "kind": "other", "gateway": False} for ip in _socket_ipv4()]
    seen: dict[str, dict] = {}
    for f in found:
        ip = f["address"]
        if ip.startswith("127.") or ip.startswith("169.254.") or ip in seen:
            continue
        seen[ip] = f
    return sorted(seen.values(), key=lambda f: (_KIND_ORDER.get(f["kind"], 2), not f["gateway"],
                                                _private_rank(f["address"]), f["address"]))


def local_ipv4() -> list[str]:
    """Best-effort private addresses of this machine, the one a phone most likely reaches first."""
    return [f["address"] for f in local_interfaces()]


def _socket_ipv4() -> list[str]:
    """Portable fallback (no adapter details); no packets are sent."""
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
    """P7: black on white with the standard 4-module quiet zone, whole-pixel modules, crisp edges (no
    anti-aliased module borders when the browser scales it) — the client shows it at an integer scale."""
    qr = segno.make(url, error="m")
    side = qr.symbol_size(scale=1, border=4)[0]
    svg = qr.svg_inline(scale=8, border=4, dark="#000", light="#fff")
    # viewBox in pixel units of the scaled drawing so the large view can stretch it without cropping
    return svg.replace("<svg ", f'<svg shape-rendering="crispEdges" viewBox="0 0 {side * 8} {side * 8}" ', 1)


# GPT-04: stopping the LAN listener is bounded. Open phone sockets are told to close and get GRACEFUL_S to finish;
# past STOP_S the listener is torn down by force. The state says «stopping» until the port is really released, so a
# new «enable» never meets a half-stopped server on the same port.
GRACEFUL_S = 2.0
STOP_S = 6.0


class LanServer:
    def __init__(self, app: Any, host: str, port: int, firewall: Any = None):
        self.app, self.host, self.port = app, host, port
        self.firewall = firewall              # P0-LAN: services.firewall.Firewall (None: not checked)
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task | None = None
        self._switch = asyncio.Lock()  # enable/disable never interleave
        self.last_error: str | None = None
        self.last_contact: dict | None = None   # P7: proof that another device reached the listener
        self._own: set[str] = set()
        self._own_at = float("-inf")
        self.stopping = False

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
            config = uvicorn.Config(mark_lan(self.app, self._seen), host=self.host, port=self.port, lifespan="off",
                                    log_level="warning", ws="websockets-sansio",
                                    timeout_graceful_shutdown=GRACEFUL_S)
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
            if server is None:
                return
            self.stopping = True
            server.should_exit = True
            try:
                await asyncio.wait_for(self._finish(server, task), timeout=STOP_S)
            except (TimeoutError, asyncio.TimeoutError):
                server.force_exit = True
                if task is not None and not task.done():
                    task.cancel()
                for srv in server.servers:   # the port is released whatever the open sockets do
                    srv.close()
                for t in list(server.server_state.tasks):
                    t.cancel()
                self.last_error = None
            finally:
                self._server = self._task = None
                self.stopping = False

    @staticmethod
    async def _finish(server: uvicorn.Server, task: asyncio.Task | None) -> None:
        if task is not None:
            await task
        await server.shutdown()

    def _seen(self, scope: dict) -> None:
        """Remember the last request that came over the LAN: from which device address and to which of our
        addresses (Host header). Never the path or a token."""
        client = (scope.get("client") or ("", 0))[0]
        host = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
        now = time.monotonic()
        if now - self._own_at > 30:           # the adapters are listed at most every 30 s, not on every request
            self._own, self._own_at = set(local_ipv4()) | {"127.0.0.1"}, now     # (audit C-SRV-07)
        own = self._own
        if client and client not in own:
            self.last_contact = {"from": client, "via": host.split(":")[0], "at": time.time()}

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
          firewall_blocked  P0-LAN: Windows Firewall has no rule letting other devices reach this program on
                         the active network (or a Block rule for it) — phones time out although the
                         self-check (from this computer, never filtered) answers
          network_public the active network is marked "Public" in Windows (informational)
        `checks` are made FROM this computer: they prove the listener runs, not that a phone can reach it;
        `last_contact` is the real proof."""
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
        # a loopback-only bind is already diagnosed above; the firewall matters only for a reachable bind
        fw = self.firewall.status() if (self.firewall is not None and self.running and not self.host.startswith("127.")) else None
        if fw and fw["state"] in ("blocked", "no_rule"):
            diag.append("firewall_blocked")
        if fw and fw.get("network") == "public":
            diag.append("network_public")
        import time
        contact = None
        if self.running and self.last_contact:
            contact = dict(self.last_contact, seconds_ago=int(time.time() - self.last_contact["at"]))
            contact.pop("at", None)
        ifaces = {f["address"]: f for f in (local_interfaces() if all_ifaces else [])}
        return {"enabled": self.running and not self.stopping, "stopping": self.stopping, "port": self.port, "addresses": addrs,
                "interfaces": [{"address": a, "name": ifaces.get(a, {}).get("name", ""),
                                "kind": ifaces.get(a, {}).get("kind", "other"),
                                "recommended": i == 0} for i, a in enumerate(addrs)],
                "last_contact": contact,
                "urls": [f"http://{a}:{self.port}" for a in addrs] if self.running else [],
                "join_path": "/play/join", "diagnostics": diag, "checks": checks, "firewall": fw,
                "error": self.last_error if not self.running else None}


def _answers(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False
