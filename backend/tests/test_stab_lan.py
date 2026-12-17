"""D20: the GM can turn the local network on from the app and sees what a phone needs — the real address and
port, whether the listener answers, and a short diagnosis — without editing config files. LAN stays off after
restart, is never GM, and a failed attempt says why."""

import socket

import httpx

from app.main import create_app
from app.services.lan import LanServer
from tests.conftest import LoopbackClient


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_status_reports_address_self_check_and_diagnosis(data_dir):
    port = _free_port()
    with LoopbackClient(create_app(data_dir, lan_host="127.0.0.1", lan_port=port)) as c:
        off = c.get("/api/lan").json()
        assert off["enabled"] is False and off["urls"] == [] and off["port"] == port
        assert off["addresses"] == ["127.0.0.1"] and "loopback_only" in off["diagnostics"]
        on = c.post("/api/lan", json={"enabled": True}).json()
        assert on["enabled"] is True and on["urls"] == [f"http://127.0.0.1:{port}"]
        assert on["checks"] == [{"address": "127.0.0.1", "ok": True}] and "self_check" not in on["diagnostics"]
        assert on["join_path"] == "/play/join" and on["error"] is None
        # the status never carries a pairing code or a token
        assert not ({"code", "token", "qr_svg"} & set(on))
        # the LAN listener cannot read or switch the LAN state
        lan = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{lan}/api/lan").status_code == 401
        assert httpx.post(f"{lan}/api/lan", json={"enabled": False}).status_code == 401
        assert c.post("/api/lan", json={"enabled": False}).json()["enabled"] is False
        with socket.socket() as busy:   # a busy port: readable reason kept in the status
            busy.bind(("127.0.0.1", port))
            busy.listen()
            assert c.post("/api/lan", json={"enabled": True}).status_code == 409
            st = c.get("/api/lan").json()
            assert st["enabled"] is False and "last_error" in st["diagnostics"] and str(port) in st["error"]


def test_lan_is_off_after_restart(data_dir):
    port = _free_port()
    with LoopbackClient(create_app(data_dir, lan_host="127.0.0.1", lan_port=port)) as c:
        assert c.post("/api/lan", json={"enabled": True}).json()["enabled"] is True
    with LoopbackClient(create_app(data_dir, lan_host="127.0.0.1", lan_port=port)) as c:
        assert c.get("/api/lan").json()["enabled"] is False


def test_no_private_address_is_diagnosed(monkeypatch):
    import app.services.lan as lan_mod
    monkeypatch.setattr(lan_mod, "local_ipv4", lambda: [])
    st = LanServer(app=None, host="0.0.0.0", port=1).status()
    assert st["addresses"] == [] and st["diagnostics"] == ["no_interface"]
