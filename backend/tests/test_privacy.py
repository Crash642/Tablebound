"""§3.2 privacy & roles: nothing secret leaks via REST, WS, DTOs, history, files or dice;
LAN listener is never GM; pairing is explicit and revocable."""

import json

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import LoopbackClient, cmd


def _publish_crypt(api):
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("blackout.set", {"on": False})
    api.ok("scene.publish", {"scene_id": crypt})
    return crypt


def test_public_dto_hides_hidden_tokens_regions_and_story(api):
    crypt = _publish_crypt(api)
    pub = api.public()
    blob = json.dumps(pub, ensure_ascii=False)
    assert "Хранитель" not in blob  # hidden token
    assert "Зал хранителя" not in blob and "regions" not in pub["scene"]  # region names are GM notes
    assert "events" not in pub and "story" not in pub and "executed" not in pub
    assert "Странник" in blob
    tok = next(t for t in api.state()["scenes"][crypt]["tokens"].values() if t["label"] == "Странник")
    api.ok("token.update", {"scene_id": crypt, "token_id": tok["id"], "patch": {"hidden": True}})
    assert "Странник" not in json.dumps(api.public(), ensure_ascii=False)


def test_unpublished_scene_assets_not_in_public_dto(api):
    _publish_crypt(api)
    blob = json.dumps(api.public(), ensure_ascii=False)
    assert "ruins.png" not in blob and "Руины" not in blob


def test_secret_roll_never_reaches_display(api):
    _publish_crypt(api)
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as disp:
        disp.receive_json(), disp.receive_json()
        secret = api.ok("dice.roll", {"sides": 20, "count": 1, "visibility": "secret", "label": "Скрытность"})
        public = api.ok("dice.roll", {"sides": 6, "count": 2, "visibility": "public"})
        seen = [disp.receive_json() for _ in range(3)]  # 2 state updates + 1 public dice
        api.ok("test_pattern.set", {"on": True})
        marker = disp.receive_json()  # proves nothing else (e.g. the secret roll) was queued before it
        assert marker["type"] == "state" and marker["state"]["test_pattern"] is True
    types = [m["type"] for m in seen if m["type"] == "dice"]
    assert types == ["dice"]
    dice = next(m for m in seen if m["type"] == "dice")
    assert dice["roll"]["id"] == public["data"]["roll"]["id"]
    assert "Скрытность" not in json.dumps(seen, ensure_ascii=False)
    assert secret["data"]["roll"]["id"] not in json.dumps(seen)
    assert "Скрытность" not in json.dumps(api.public(), ensure_ascii=False)


def test_public_roll_not_shown_during_blackout(api):
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as disp:
        disp.receive_json(), disp.receive_json()
        api.ok("dice.roll", {"sides": 20, "count": 1})
        api.ok("test_pattern.set", {"on": True})
        assert disp.receive_json()["type"] == "state"  # roll's state change
        assert disp.receive_json()["type"] == "state"  # the next command — no dice in between


def test_lan_listener_is_never_gm(lan_client, api):
    base = f"/api/sessions/{api.sid}"
    for url in (f"{base}/state", "/api/campaigns", "/api/assets", "/api/projection-profiles", "/api/remote/devices"):
        assert lan_client.get(url).status_code == 401, url
    assert lan_client.post(f"{base}/commands", json=cmd("blackout.set", {"on": False})).status_code == 401
    # display-only resources are not served on the LAN at all
    for url in (f"{base}/public-state", "/api/active", f"{base}/scenes/x/fog.png", "/api/assets/" + "0" * 64):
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
    rv = lan_client.get(f"{base}/remote-state", headers=h).json()
    blob = json.dumps(rv, ensure_ascii=False)
    assert "tokens" not in blob and "Хранитель пробуждается" in blob  # event names yes, map internals no
    assert lan_client.get("/api/remote/me", headers=h).json()["role"] == "remote"
    def post(t, p):
        return lan_client.post(f"{base}/commands", json=cmd(t, p), headers=h).json()
    assert post("scene.publish", {"scene_id": api.scene_by_name("Склеп")["id"]})["error"]["code"] == "forbidden"
    assert post("blackout.set", {"on": True})["status"] == "committed"
    assert post("story.advance", {"from_beat_id": "b-enter", "to_beat_id": "b-escape", "force": True})["error"]["code"] == "forbidden"
    roll = post("dice.roll", {"sides": 20, "count": 1, "visibility": "secret"})
    assert roll["status"] == "committed" and roll["data"]["roll"]["initiator"].startswith("remote")


def test_non_remote_event_invisible_to_remote(lan_client, api, paired):
    h, _, _ = paired
    s = api.state()
    events = [dict(e, remote=False) if e["id"] == "ev-tower" else e for e in s["events"]]
    api.ok("story.configure", {"beats": s["story"]["beats"], "events": events})
    api.ok("scene.publish", {"scene_id": api.scene_by_name("Руины")["id"]})
    api.ok("event.trigger", {"event_id": "ev-tower"})  # GM runs it
    base = f"/api/sessions/{api.sid}"
    assert "ev-tower" not in json.dumps(lan_client.get(f"{base}/remote-state", headers=h).json())
    assert "ev-tower" not in json.dumps(lan_client.get(f"{base}/events/log", headers=h).json())
    r = lan_client.post(f"{base}/commands", json=cmd("event.reset", {}), headers=h).json()
    assert r["error"]["code"] == "forbidden"
    r = lan_client.post(f"{base}/commands", json=cmd("event.trigger", {"event_id": "ev-tower"}), headers=h).json()
    assert r["error"]["code"] == "unknown_event"  # same answer as a missing event
    assert "ev-tower" in json.dumps(api.c.get(f"{base}/events/log").json())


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


def test_remote_commands_only_reach_the_active_campaign(api, lan_client, paired):
    """G1-06: the global remote stays paired across campaigns, but a delayed command for a
    campaign that is no longer active is refused instead of changing it in the background."""
    headers, _, _ = paired
    old = api.sid
    new = api.c.post("/api/campaigns", json={"name": "B"}).json()["id"]
    api.c.post(f"/api/campaigns/{new}/activate")
    rev = api.state()["revision"]
    r = lan_client.post(f"/api/sessions/{old}/commands", headers=headers, json=cmd("dice.roll", {"sides": 6}))
    assert r.status_code == 409 and r.json()["error"]["code"] == "campaign_changed"
    assert api.state()["revision"] == rev  # api is still bound to the old campaign id
    r = lan_client.post(f"/api/sessions/{new}/commands", headers=headers, json=cmd("dice.roll", {"sides": 6}))
    assert r.json()["status"] == "committed"


def test_unknown_role_and_session_ws_rejected(api):
    # role=player was reserved in M1; since G1 it is accepted on loopback only (ADR-0008,
    # tests/test_adventure_api.py checks the LAN refusal).
    for url in (f"/ws/sessions/{api.sid}?role=admin", "/ws/sessions/nope?role=player", "/ws/sessions/nope?role=display"):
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
        assert inv["urls"][0].startswith(f"{lan}/remote#pair=") and inv["qr_svg"].startswith("<svg")
        code = inv["urls"][0].split("#pair=")[1]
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
    assert api.c.post(f"/api/campaigns/{api.sid}/activate", headers=evil).status_code == 403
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
