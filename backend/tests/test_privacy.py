"""§3.2 privacy & roles of the projection table session: nothing secret leaks via REST, WS or DTOs; the LAN
listener is never GM and serves none of the table session (phones pair through /api/v2/play, tests/play)."""


import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import LoopbackClient, cmd


def test_public_view_is_minimal(api):
    """The table session carries no GM data at all: the display gets the public DTO (calibration + flags)."""
    api.ok("projection.save_profile", {"name": "Секретная гостиная"})
    pub = api.public()
    assert set(pub) == {"revision", "blackout", "test_pattern", "projection"}


def test_lan_listener_is_never_gm(lan_client, api):
    base = f"/api/sessions/{api.sid}"
    for url in (f"{base}/state", "/api/assets", "/api/projection-profiles", "/api/settings",
                "/api/assets/" + "0" * 64):        # a map picture: only a paired device (tests/qa, audit C-SRV-04)
        assert lan_client.get(url).status_code == 401, url
    assert lan_client.post(f"{base}/commands", json=cmd("blackout.set", {"on": False})).status_code == 401
    # display-only resources are not served on the LAN at all
    for url in (f"{base}/public-state", "/api/active"):
        assert lan_client.get(url).status_code == 403, url
    assert lan_client.get("/api/lan").status_code == 401


def test_lan_ws_never_joins_the_table_session(lan_client, api):
    for role in ("gm", "display", "remote"):
        with pytest.raises(WebSocketDisconnect) as e:
            with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role={role}") as ws:
                ws.receive_json()
        assert e.value.code == 4403, role


def test_unknown_role_and_session_ws_rejected(api):
    # the G1 role=player is gone with the node engine (players use /ws/v2/play...)
    # the projection remote (role=remote) is gone too: phones pair through /api/v2/play
    for url in (f"/ws/sessions/{api.sid}?role=admin", f"/ws/sessions/{api.sid}?role=player",
                f"/ws/sessions/{api.sid}?role=remote", "/ws/sessions/nope?role=display"):
        with pytest.raises(WebSocketDisconnect):
            with api.c.websocket_connect(url) as ws:
                ws.receive_json()


def test_real_lan_listener_start_stop(data_dir):
    """Starts the actual second uvicorn listener (on 127.0.0.1 so the test needs no network)."""
    import socket

    import httpx

    from app.main import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with LoopbackClient(create_app(data_dir, lan_host="127.0.0.1", lan_port=port)) as c:
        sid = c.get("/api/active").json()["session_id"]
        st = c.post("/api/lan", json={"enabled": True}).json()
        assert st["enabled"] is True and st["urls"] == [f"http://127.0.0.1:{port}"]
        lan = f"http://127.0.0.1:{port}"
        assert httpx.get(f"{lan}/api/health").status_code == 200
        assert httpx.get(f"{lan}/api/sessions/{sid}/state").status_code == 401  # loopback, but LAN listener
        assert httpx.get(f"{lan}/api/sessions/{sid}/public-state").status_code == 403
        assert c.post("/api/lan", json={"enabled": False}).json()["enabled"] is False
        with socket.socket() as s:  # the listener is really gone: its port can be bound again
            s.bind(("127.0.0.1", port))
        # M1-11: a port taken by another program is a readable 409; the PC keeps working
        with socket.socket() as busy:
            busy.bind(("127.0.0.1", port))
            busy.listen()
            r = c.post("/api/lan", json={"enabled": True})
            assert r.status_code == 409 and r.json()["error"]["code"] == "lan_failed"
            assert c.get("/api/health").status_code == 200 and c.get("/api/lan").json()["enabled"] is False


# --- browser-borne attacks on the loopback GM (LocalGuard) ---------------------------------

def test_cross_site_post_and_upload_refused(api):
    evil = {"Origin": "http://evil.example"}
    r = api.c.post(f"{api.base}/commands", json=cmd("blackout.set", {"on": False}), headers=evil)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"
    r = api.c.post("/api/assets", files={"file": ("a.png", b"x", "image/png")}, headers=evil)
    assert r.status_code == 403
    assert api.c.put("/api/settings", json={}, headers=evil).status_code == 403
    assert api.state()["blackout"] is True
    # same-origin browser requests and Origin-less tools are fine
    same = {"Origin": "http://127.0.0.1"}
    assert api.c.post(f"{api.base}/commands", json=cmd("blackout.set", {"on": False}), headers=same).json()["status"] == "committed"


def test_cross_site_websocket_refused(api):
    with pytest.raises(WebSocketDisconnect) as e:
        with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm", headers={"Origin": "http://evil.example"}) as ws:
            ws.receive_json()
    assert e.value.code == 4403
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=gm", headers={"Origin": "http://127.0.0.1"}) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_dns_rebinding_host_refused(api):
    for host in ("evil.example", "evil.example:8000", "192.168.1.5:8000"):
        r = api.c.get(f"{api.base}/state", headers={"Host": host})
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_host", host
    for host in ("127.0.0.1:8000", "localhost:8000", "[::1]:8000"):
        assert api.c.get("/api/health", headers={"Host": host}).status_code == 200, host


def test_lan_listener_accepts_its_own_host_but_not_foreign_origin(lan_client):
    lan = {"Host": "192.168.1.5:8001"}
    assert lan_client.get("/api/health", headers=lan).status_code == 200
    r = lan_client.post("/api/v2/play/pair", json={"code": "x" * 20}, headers=lan | {"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"
