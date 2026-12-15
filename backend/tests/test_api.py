import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

S = "/api/sessions/main"


def cmd(type_, payload=None, **kw):
    return {"command_id": uuid.uuid4().hex, "type": type_, "payload": payload or {}, **kw}


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path


@pytest.fixture
def client(data_dir):
    with TestClient(create_app(data_dir)) as c:
        yield c


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_retry_same_command_id_applies_once(client):  # AC-12
    c = cmd("blackout.set", {"on": False})
    r1 = client.post(f"{S}/commands", json=c).json()
    r2 = client.post(f"{S}/commands", json=c).json()
    assert r1 == r2 and r1["status"] == "committed"
    assert client.get(f"{S}/state").json()["revision"] == r1["revision"]


def test_revision_conflict_returns_snapshot(client):  # AC-12
    client.post(f"{S}/commands", json=cmd("test_pattern.set", {"on": True}))
    r = client.post(f"{S}/commands", json=cmd("blackout.set", {"on": False}, expected_revision=0))
    assert r.status_code == 409
    assert r.json()["state"]["test_pattern"] is True  # other change kept
    assert r.json()["state"]["blackout"] is True


def test_bad_quad_rejected_profile_untouched(client):  # AC-05
    before = client.get(f"{S}/state").json()["projection"]
    bad = dict(before, corners_px=[{"x": 100, "y": 50}, {"x": 1820, "y": 50}, {"x": 100, "y": 1030}, {"x": 1820, "y": 1030}])
    r = client.post(f"{S}/commands", json=cmd("projection.set", bad)).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "quad_self_intersecting"
    assert client.get(f"{S}/state").json()["projection"] == before


def test_unpublished_scene_never_public(client):  # AC-09 / AC-10
    client.post(f"{S}/commands", json=cmd("blackout.set", {"on": False}))
    assert client.get(f"{S}/public-state").json()["scene"] is None  # nothing published yet
    client.post(f"{S}/commands", json=cmd("scene.publish", {"scene_id": "demo-crypt"}))
    assert client.get(f"{S}/public-state").json()["scene"]["id"] == "demo-crypt"
    client.post(f"{S}/commands", json=cmd("blackout.set", {"on": True}))
    pub = client.get(f"{S}/public-state").json()
    assert pub["blackout"] is True and pub["scene"] is None


def test_publish_does_not_lift_blackout(client):
    client.post(f"{S}/commands", json=cmd("scene.publish", {"scene_id": "demo-crypt"}))
    assert client.get(f"{S}/public-state").json()["blackout"] is True


def test_invalid_payload_rejected_without_write(client):
    rev = client.get(f"{S}/state").json()["revision"]
    r = client.post(f"{S}/commands", json=cmd("scene.update", {"scene_id": "demo-crypt", "placement": {"cell_mm": -5}})).json()
    assert r["status"] == "rejected"
    assert client.get(f"{S}/state").json()["revision"] == rev


def test_state_survives_restart(data_dir):  # AC-11
    with TestClient(create_app(data_dir)) as c:
        c.post(f"{S}/commands", json=cmd("blackout.set", {"on": False}))
        c.post(f"{S}/commands", json=cmd("scene.publish", {"scene_id": "demo-crypt"}))
    with TestClient(create_app(data_dir)) as c:
        s = c.get(f"{S}/state").json()
        assert s["blackout"] is False and s["published_scene_id"] == "demo-crypt"


def test_display_ws_gets_public_dto_only(client):  # AC-02
    with client.websocket_connect("/ws/sessions/main?role=display") as ws:
        assert ws.receive_json()["type"] == "hello"
        msg = ws.receive_json()
        assert msg["role"] == "display"
        assert "scenes" not in msg["state"] and "working_scene_id" not in msg["state"]
        client.post(f"{S}/commands", json=cmd("test_pattern.set", {"on": True}))
        client.post(f"{S}/commands", json=cmd("blackout.set", {"on": False}))
        ws.receive_json()
        upd = ws.receive_json()
        assert upd["state"]["test_pattern"] is True and "scenes" not in upd["state"]
