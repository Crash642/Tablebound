"""§3.2 privacy & roles: nothing secret leaks via REST, WS, DTOs, history, files or dice;
LAN listener is never GM; pairing is explicit and revocable."""

import json

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import LoopbackClient, cmd


def test_public_and_remote_views_are_minimal(api, lan_client, paired):
    """The table session carries no GM data at all: the display gets the public DTO (no scene ever),
    a paired remote only revision / name / blackout (no calibration geometry)."""
    api.ok("projection.save_profile", {"name": "Секретная гостиная"})
    pub = api.public()
    assert set(pub) == {"revision", "blackout", "test_pattern", "projection", "scene", "dice"} and pub["scene"] is None
    h, _, _ = paired
    rv = lan_client.get(f"/api/sessions/{api.sid}/remote-state", headers=h).json()
    assert set(rv) == {"revision", "campaign", "blackout"}
    assert "Секретная" not in json.dumps(rv, ensure_ascii=False)


def test_lan_listener_is_never_gm(lan_client, api):
    base = f"/api/sessions/{api.sid}"
    for url in (f"{base}/state", "/api/assets", "/api/projection-profiles", "/api/remote/devices", "/api/settings"):
        assert lan_client.get(url).status_code == 401, url
    assert lan_client.post(f"{base}/commands", json=cmd("blackout.set", {"on": False})).status_code == 401
    # display-only resources are not served on the LAN at all
    for url in (f"{base}/public-state", "/api/active", "/api/assets/" + "0" * 64):
        assert lan_client.get(url).status_code == 403, url
    assert lan_client.get("/api/lan").status_code == 401


def test_lan_ws_only_remote_with_token(lan_client, api, paired):
    for role in ("gm", "display"):
        with pytest.raises(WebSocketDisconnect):
            with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role={role}") as ws:
                ws.receive_json()
    with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role=remote") as ws:
        ws.send_json({"type": "auth", "token": "wrong"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401
    _, _, token = paired
    with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role=remote") as ws:
        ws.send_json({"type": "auth", "token": token})
        assert ws.receive_json()["type"] == "hello"
        st = ws.receive_json()
        assert st["role"] == "remote" and "scenes" not in st["state"] and "projection" not in st["state"]


def test_remote_view_and_permissions(lan_client, api, paired):
    h, _, _ = paired
    base = f"/api/sessions/{api.sid}"
    assert lan_client.get(f"{base}/state", headers=h).status_code == 403
    assert lan_client.get("/api/remote/me", headers=h).json()["role"] == "remote"

    def post(t, p):
        return lan_client.post(f"{base}/commands", json=cmd(t, p), headers=h).json()
    assert post("blackout.set", {"on": True})["status"] == "committed"
    for t, p in (("test_pattern.set", {"on": True}), ("projection.load_profile", {"profile_id": "default"}),
                 ("projection.mark_verified", {"verified": True})):
        assert post(t, p)["error"]["code"] == "forbidden", t


def test_pairing_code_one_time_and_tokens_hashed(app, api, lan_client):
    code, _ = app.state.auth.create_pairing("remote")
    assert lan_client.post("/api/remote/pair", json={"code": code}).status_code == 200
    assert lan_client.post("/api/remote/pair", json={"code": code}).status_code == 403
    assert lan_client.post("/api/remote/pair", json={"code": "x" * 20}).status_code == 403
    db_bytes = (app.state.service._sm.kw["bind"].url.database)
    raw = open(db_bytes, "rb").read()
    assert code.encode() not in raw  # only hashes are stored


def test_expired_pairing_code(app, lan_client, monkeypatch):
    import app.services.auth as auth_mod
    monkeypatch.setattr(auth_mod, "PAIR_TTL", -1)
    code, _ = app.state.auth.create_pairing("remote")
    assert lan_client.post("/api/remote/pair", json={"code": code}).status_code == 403


def test_revocation_cuts_rest_and_open_ws(api, lan_client, paired):
    h, device_id, token = paired
    devs = api.c.get("/api/remote/devices").json()["devices"]
    assert [d["id"] for d in devs] == [device_id] and "token" not in json.dumps(devs)
    with lan_client.websocket_connect(f"/ws/sessions/{api.sid}?role=remote") as ws:
        ws.send_json({"type": "auth", "token": token})
        ws.receive_json(), ws.receive_json()
        assert lan_client.delete(f"/api/remote/devices/{device_id}", headers=h).status_code == 403  # paired, but not GM
        assert api.c.delete(f"/api/remote/devices/{device_id}").status_code == 200
        with pytest.raises(WebSocketDisconnect) as e:
            while True:
                ws.receive_json()
        assert e.value.code == 4401
    assert lan_client.get("/api/remote/me", headers=h).status_code == 401
    assert api.c.delete(f"/api/remote/devices/{device_id}").status_code == 200  # repeat revoke is harmless
    assert api.c.delete("/api/remote/devices/unknown").status_code == 404
    assert api.c.get("/api/remote/devices").json()["devices"][0]["revoked"] is True


def test_invitation_requires_lan_enabled(api):
    r = api.c.post("/api/remote/invitations")
    assert r.status_code == 409 and r.json()["error"]["code"] == "lan_off"


def test_unknown_role_and_session_ws_rejected(api):
    # the G1 role=player is gone with the node engine (players use /ws/v2/play...)
    for url in (f"/ws/sessions/{api.sid}?role=admin", f"/ws/sessions/{api.sid}?role=player",
                "/ws/sessions/nope?role=display"):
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
        inv = c.post("/api/remote/invitations").json()
        assert inv["urls"] == [lan] and inv["qr_svg"].startswith("<svg") and len(inv["code"]) >= 8
        code = inv["code"]
        tok = httpx.post(f"{lan}/api/remote/pair", json={"code": code, "name": "Тест"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        assert httpx.get(f"{lan}/api/sessions/{sid}/remote-state", headers=h).status_code == 200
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


def test_lan_listener_accepts_its_own_host_but_not_foreign_origin(lan_client, paired):
    h, _, _ = paired
    lan = {"Host": "192.168.1.5:8001"}
    assert lan_client.get("/api/remote/me", headers=h | lan).status_code == 200
    r = lan_client.post("/api/remote/pair", json={"code": "x" * 20}, headers=lan | {"Origin": "http://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"
