"""Core API behaviour (M0 acceptance carried over to the campaign model)."""


from app.main import create_app
from tests.conftest import LoopbackClient, Api, cmd


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_first_start_creates_demo_campaign(api):
    s = api.state()
    assert {sc["name"] for sc in s["scenes"].values()} == {"Склеп под часовней", "Руины на поверхности"}
    assert s["blackout"] is True and s["published_scene_id"] is None
    assert s["story"]["current_beat_id"] == "b-enter"


def test_retry_same_command_id_applies_once(api):  # AC-12
    c = cmd("blackout.set", {"on": False})
    r1 = api.c.post(f"{api.base}/commands", json=c).json()
    r2 = api.c.post(f"{api.base}/commands", json=c).json()
    assert r1 == r2 and r1["status"] == "committed"
    assert api.state()["revision"] == r1["revision"]


def test_revision_conflict_returns_snapshot(api):  # AC-12
    rev = api.state()["revision"]
    api.ok("test_pattern.set", {"on": True})
    r = api.c.post(f"{api.base}/commands", json=cmd("blackout.set", {"on": False}, expected_revision=rev))
    assert r.status_code == 409
    assert r.json()["state"]["test_pattern"] is True and r.json()["state"]["blackout"] is True


def test_bad_quad_rejected_profile_untouched(api):  # AC-05
    before = api.state()["projection"]
    bad = dict(before, corners_px=[{"x": 100, "y": 50}, {"x": 1820, "y": 50}, {"x": 100, "y": 1030}, {"x": 1820, "y": 1030}])
    bad.pop("physically_verified", None)
    r = api.post("projection.set", bad)
    assert r["status"] == "rejected" and r["error"]["code"] == "quad_self_intersecting"
    assert api.state()["projection"] == before


def test_unpublished_scene_never_public(api):  # AC-09 / AC-10
    crypt = api.scene_by_name("Склеп")["id"]
    api.ok("blackout.set", {"on": False})
    assert api.public()["scene"] is None
    api.ok("scene.publish", {"scene_id": crypt})
    assert api.public()["scene"]["id"] == crypt
    api.ok("blackout.set", {"on": True})
    pub = api.public()
    assert pub["blackout"] is True and pub["scene"] is None


def test_publish_does_not_lift_blackout(api):
    api.ok("scene.publish", {"scene_id": api.scene_by_name("Склеп")["id"]})
    assert api.public()["blackout"] is True


def test_invalid_payload_rejected_without_write(api):
    rev = api.state()["revision"]
    sid = api.scene_by_name("Склеп")["id"]
    r = api.post("scene.update", {"scene_id": sid, "placement": {"cell_mm": -5}})
    assert r["status"] == "rejected" and r["error"]["code"] == "invalid_payload"
    assert api.state()["revision"] == rev


def test_unknown_command_and_session(api):
    assert api.post("nope.nothing")["error"]["code"] == "unknown_command"
    r = api.c.post("/api/sessions/missing/commands", json=cmd("blackout.set", {"on": True}))
    assert r.status_code == 404


def test_state_survives_restart(data_dir):  # AC-11, AC-21
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        crypt = a.scene_by_name("Склеп")["id"]
        a.ok("blackout.set", {"on": False})
        a.ok("scene.publish", {"scene_id": crypt})
        a.ok("fog.paint", {"scene_id": crypt, "mode": "reveal", "radius_map_px": 50, "points": [{"x": 1400, "y": 1200}]})
        tid = a.ok("token.create", {"scene_id": crypt, "token": {"label": "Гоблин", "pos_map_px": {"x": 300, "y": 300}}})["data"]["token_id"]
        a.ok("scene.update", {"scene_id": crypt, "grid": dict(a.state()["scenes"][crypt]["grid"], color="#336699")})
        a.ok("projection.mark_verified", {"verified": True})
        a.ok("story.advance", {"from_beat_id": "b-enter", "to_beat_id": "b-keeper"})
        before = a.state()
        fog_before = c.get(f"{a.base}/scenes/{crypt}/fog.png").content
    with LoopbackClient(create_app(data_dir)) as c:
        a = Api(c)
        s = a.state()
        assert s == before  # whole snapshot: blackout, published scene, grid, tokens, profile, stage, executed
        assert s["blackout"] is False and s["published_scene_id"] == crypt and tid in s["scenes"][crypt]["tokens"]
        assert s["story"]["current_beat_id"] == "b-keeper" and "ev-keeper" in s["executed"]
        assert c.get(f"{a.base}/scenes/{crypt}/fog.png").content == fog_before
        # the one-shot stage event does not run again after the restart
        assert a.post("event.trigger", {"event_id": "ev-keeper"})["error"]["code"] == "already_executed"


def test_display_ws_gets_public_dto_only(api):  # AC-02
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as ws:
        assert ws.receive_json()["type"] == "hello"
        msg = ws.receive_json()
        assert msg["role"] == "display"
        assert "scenes" not in msg["state"] and "working_scene_id" not in msg["state"] and "events" not in msg["state"]
        api.ok("test_pattern.set", {"on": True})
        api.ok("blackout.set", {"on": False})
        ws.receive_json()
        upd = ws.receive_json()
        assert upd["state"]["test_pattern"] is True and "scenes" not in upd["state"]


def test_campaigns_create_and_activate(api):
    r = api.c.post("/api/campaigns", json={"name": "Пустая", "template": "empty"}).json()
    lst = api.c.get("/api/campaigns").json()
    assert {c["name"] for c in lst["campaigns"]} >= {"Пустая"} and lst["active"] == api.sid
    with api.c.websocket_connect(f"/ws/sessions/{api.sid}?role=display") as ws:
        ws.receive_json(), ws.receive_json()
        assert api.c.post(f"/api/campaigns/{r['id']}/activate").json()["active"] == r["id"]
        assert ws.receive_json() == {"type": "active_changed", "session_id": r["id"]}
    assert api.c.get("/api/active").json()["session_id"] == r["id"]
    empty = api.c.get(f"/api/sessions/{r['id']}/state").json()
    assert empty["scenes"] == {} and empty["blackout"] is True
    assert api.c.post("/api/campaigns/nope/activate").status_code == 404


def test_projection_profiles_and_verified_flag(api):
    """Calibration lives in hardware profiles (G0.3, ADR-0010 clarification 1): an edit changes the
    active profile itself, "save" makes a named copy active, "load" switches the active profile."""
    api.ok("projection.mark_verified", {"verified": True})  # the built-in default becomes a stored row
    assert api.state()["projection"]["physically_verified"] is True
    pid = api.ok("projection.save_profile", {"name": "Гостиная"})["data"]["profile_id"]
    p = api.state()["projection"]
    assert p["id"] == pid and p["physically_verified"] is True
    p.pop("physically_verified")
    p["corners_px"][0]["x"] += 10
    api.ok("projection.set", p)
    assert api.state()["projection"]["physically_verified"] is False  # geometry changed -> needs re-check
    body = api.c.get("/api/projection-profiles").json()
    by = {x["id"]: x for x in body["profiles"]}
    assert body["active"] == pid and set(by) == {"default", pid}
    assert by[pid]["corners_px"][0]["x"] == p["corners_px"][0]["x"] and by[pid]["physically_verified"] is False
    api.ok("projection.load_profile", {"profile_id": "default"})
    s = api.state()["projection"]
    assert s["id"] == "default" and s["corners_px"][0]["x"] == p["corners_px"][0]["x"] - 10 and s["physically_verified"]


def test_grid_settings_saved_per_scene(api):  # M1-04
    crypt, ruins = api.scene_by_name("Склеп")["id"], api.scene_by_name("Руины")["id"]
    g = dict(api.state()["scenes"][crypt]["grid"], kind="none", opacity=0.3, color="#ff0000", snap=False, map_cell_px=64)
    api.ok("scene.update", {"scene_id": crypt, "grid": g})
    s = api.state()["scenes"]
    assert s[crypt]["grid"]["kind"] == "none" and s[crypt]["grid"]["color"] == "#ff0000"
    assert s[ruins]["grid"]["kind"] == "square" and s[ruins]["grid"]["map_cell_px"] == 70
    for bad in ({"color": "red"}, {"opacity": 2}, {"map_cell_px": 0}, {"kind": "hex"}):
        assert api.post("scene.update", {"scene_id": crypt, "grid": g | bad})["status"] == "rejected", bad
