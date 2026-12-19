"""/api/v2 router: payloads, error shape, roles (GM loopback vs paired devices vs LAN), privacy of views."""

import io
import json
import uuid

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.v2 import build_router
from app.services.lan import mark_lan
from app.store.playthroughs import Actor, Playthroughs

from .helpers import a_campaign, a_map, door, enemy, fake_init, fake_reducer, group, item


class P:
    def __init__(self, role, device_id=None):
        self.role, self.device_id = role, device_id


def resolver(request: Request):
    """Test principal: X-Role header (the real app uses main.principal_http)."""
    role = request.headers.get("x-role", "gm")
    if role == "none":
        return None
    return P(role, request.headers.get("x-device"))


def fake_viewer(state, version, aud):
    if aud.kind == "gm":
        return state
    out = {"counter": state["counter"], "audience": aud.kind}
    if aud.kind == "heroes":
        out["mine"] = list(aud.heroes)
    return out


@pytest.fixture
def app(published):
    a = FastAPI()
    a.include_router(build_router(published, resolver, playthroughs=Playthroughs(
        published, reducer=fake_reducer, initializer=fake_init, viewer=fake_viewer)))
    return a


@pytest.fixture
def c(app):
    return TestClient(app)


def test_library_endpoints(c):
    r = c.post("/api/v2/library/definitions", json={"definition": enemy("enemy.sa", "Скелет-лучник")})
    assert r.status_code == 201 and r.json()["version"] == 1
    r = c.post("/api/v2/library/definitions", json={"definition": enemy("enemy.sb", "скелет – лучник")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_taken"
    assert r.json()["error"]["params"]["existing"]["id"] == "enemy.sa"
    r = c.post("/api/v2/library/definitions", json={"definition": {"id": "x", "kind": "item"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_definition"
    r = c.post("/api/v2/library/suggest-name", json={"kind": "enemy", "subtype": "skeleton", "role": "archer"})
    assert r.json() == {"name": "Скелет-лучник северный", "free": True}
    r = c.post("/api/v2/library/definitions/enemy.sa/clone", json={})
    assert r.status_code == 201 and r.json()["name"] == "Скелет-лучник северный"
    r = c.post("/api/v2/library/definitions/enemy.sa/rename", json={"name": "Костяной стрелок"})
    assert r.json()["version"] == 2
    assert c.get("/api/v2/library/definitions/enemy.sa", params={"version": 1}).json()["name"] == "Скелет-лучник"
    assert len(c.get("/api/v2/library/definitions/enemy.sa/versions").json()) == 2
    r = c.get("/api/v2/library/definitions", params={"kind": "enemy", "q": "стрел"})
    assert [i["id"] for i in r.json()["items"]] == ["enemy.sa"]
    r = c.get("/api/v2/library/definitions", params={"kind": "npc,enemy", "q": "стрел"})     # a catalogue category
    assert [i["id"] for i in r.json()["items"]] == ["enemy.sa"]
    r = c.get("/api/v2/library/definitions", params=[("tag", "nope")])
    assert r.json()["total"] == 0
    used = c.get("/api/v2/library/definitions/item.key/where-used").json()
    assert used["in_use"] and used["definitions"][0]["id"] == "group.keys"
    r = c.delete("/api/v2/library/definitions/item.key")
    assert r.status_code == 409 and r.json()["error"]["code"] == "in_use"
    r = c.post("/api/v2/library/import", json={"definitions": [item("item.a", "Факел"), item("item.b", "ФАКЕЛ")]})
    assert r.status_code == 409 and c.get("/api/v2/library/definitions", params={"q": "факел"}).json()["total"] == 0
    assert c.get("/api/v2/library/definitions/none").status_code == 404


def test_maps_campaigns_publish_catalog(c):
    r = c.post("/api/v2/maps", json={"map": a_map("map.two", "Пещера")})
    assert r.status_code == 201
    r = c.put("/api/v2/maps/map.two", json={"map": dict(a_map("map.two", "Пещера"), description="x"),
                                             "expected_version": 1})
    assert r.json()["version"] == 2
    assert c.delete("/api/v2/maps/map.hall").status_code == 409
    r = c.post("/api/v2/campaigns", json={"campaign": a_campaign("camp.two", "Пещеры", "map.two", 2)})
    assert r.status_code == 201
    r = c.post("/api/v2/campaigns/camp.two/publish")
    assert r.status_code == 201 and r.json()["version"] == 1
    cards = c.get("/api/v2/catalog").json()
    assert {x["name"] for x in cards} == {"Башня", "Пещеры"}
    assert "СЕКРЕТ" not in json.dumps(cards, ensure_ascii=False)


def test_playthrough_flow_and_errors(c):
    r = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.one", "version": 1, "mode": "gm"})
    assert r.status_code == 201
    pid = r.json()["id"]
    body = {"command_id": uuid.uuid4().hex, "type": "inc", "expected_revision": 0, "payload": {"by": 2}}
    r1 = c.post(f"/api/v2/playthroughs/{pid}/commands", json=body).json()
    r2 = c.post(f"/api/v2/playthroughs/{pid}/commands", json=body).json()
    assert r1["status"] == "committed" and r2["replayed"] and r1["revision"] == 1
    assert [x["kind"] for x in r1["log"]] == ["inc", "secret"]          # GM of a GM-mode playthrough
    stale = c.post(f"/api/v2/playthroughs/{pid}/commands", json=dict(body, command_id=uuid.uuid4().hex))
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_revision"
    assert stale.json()["error"]["params"]["state"]["counter"] == 2
    r = c.post(f"/api/v2/playthroughs/{pid}/commands",
               json={"command_id": "short", "type": "inc", "expected_revision": 1})
    assert r.status_code == 422
    r = c.post(f"/api/v2/playthroughs/{pid}/commands",
               json={"command_id": uuid.uuid4().hex, "type": "inc", "payload": {}})   # revision required
    assert r.status_code == 422
    c.post(f"/api/v2/playthroughs/{pid}/commands",
           json={"command_id": uuid.uuid4().hex, "type": "check", "expected_revision": 1})
    r = c.post(f"/api/v2/playthroughs/{pid}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "pending_check"
    c.post(f"/api/v2/playthroughs/{pid}/commands",
           json={"command_id": uuid.uuid4().hex, "type": "resolve", "expected_revision": 2})
    r = c.post(f"/api/v2/playthroughs/{pid}/save-and-finish", json={"expected_revision": 3})
    assert r.status_code == 200
    saves = c.get("/api/v2/saves").json()
    assert saves[0]["campaign_name"] == "Башня" and saves[0]["heroes"][0]["name"] == "Аня"
    assert "secret" not in json.dumps(saves)
    r = c.post(f"/api/v2/playthroughs/{pid}/resume", json={})
    assert r.status_code == 200 and r.json()["status"] == "active"


def test_player_roles_never_get_gm_view(c):
    pid = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.one", "version": 1, "mode": "gm"}).json()["id"]
    assert "gm-only" in c.get(f"/api/v2/playthroughs/{pid}/state").text      # the GM of a GM-mode game
    pl = {"x-role": "player", "x-device": "d1"}
    r = c.get(f"/api/v2/playthroughs/{pid}/state", headers=pl)
    assert r.status_code == 200 and r.json()["state"]["audience"] == "public" and "gm-only" not in r.text
    nogm = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.one", "version": 1, "mode": "no_gm"}).json()
    assert "gm-only" not in json.dumps(nogm)                                 # the host of a no-GM game is not a GM
    assert c.get(f"/api/v2/playthroughs/{nogm['id']}/state").json()["state"]["audience"] == "public"
    solo = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.one", "version": 1, "mode": "solo"}).json()
    assert solo["state"] == {"counter": 0, "audience": "heroes", "mine": ["h0"]}
    assert c.get(f"/api/v2/playthroughs/{pid}/state", headers={"x-role": "none"}).status_code == 401
    # player commands: their results never carry gm-audience log entries
    r = c.post(f"/api/v2/playthroughs/{pid}/commands", headers=pl,
               json={"command_id": uuid.uuid4().hex, "type": "inc", "expected_revision": 0})
    assert [x["kind"] for x in r.json()["log"]] == ["inc"]
    # authoring / saves / lifecycle are GM-only
    for method, url in [("get", "/api/v2/library/definitions"), ("get", "/api/v2/saves"),
                        ("post", f"/api/v2/playthroughs/{pid}/save-and-finish"), ("get", "/api/v2/catalog"),
                        ("get", "/api/v2/legacy")]:
        r = getattr(c, method)(url, headers=pl, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 403, url


def test_device_sees_only_the_heroes_it_controls():
    from app.store.playthroughs import Audience, audience_for

    st = {"heroes": ["a", "b"], "characters": {"a": {"controller": "device:d1"}, "b": {"controller": "d2"}}}
    assert audience_for(Actor("player", "d1"), True, "gm", False, st) == Audience("heroes", ("a",))
    assert audience_for(Actor("remote", "d2"), True, "gm", False, st) == Audience("heroes", ("b",))
    assert audience_for(Actor("player", "d9"), True, "gm", False, st) == Audience("public")
    assert audience_for(Actor("gm"), True, "gm", False, st) == Audience("public")       # GM role over LAN
    assert audience_for(Actor("gm"), False, "gm", False, st) == Audience("gm")
    assert audience_for(Actor("gm"), False, "no_gm", False, st) == Audience("public")
    assert audience_for(Actor("gm"), False, "solo", False, st) == Audience("heroes", ("a", "b"))
    assert audience_for(Actor("gm"), False, "no_gm", True, st) == Audience("gm")        # editor test author




def test_test_playthrough_hidden_from_players_and_lists(c):
    pid = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.one", "version": 1, "mode": "gm",
                                                "test": True}).json()["id"]
    assert c.get(f"/api/v2/playthroughs/{pid}/state", headers={"x-role": "player"}).status_code == 403
    assert pid not in [p["id"] for p in c.get("/api/v2/playthroughs").json()]
    r = c.post(f"/api/v2/playthroughs/{pid}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "test_not_saved"
    assert c.delete(f"/api/v2/playthroughs/{pid}").status_code == 200


def test_lan_requests_cannot_author(app):
    lan = TestClient(mark_lan(app))
    r = lan.get("/api/v2/library/definitions")
    assert r.status_code == 403 and r.json()["error"]["code"] == "lan_forbidden"


def test_export_import_endpoints(c, published, tmp_path):
    from app.store.db import open_store

    r = c.get("/api/v2/campaigns/camp.one/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    other = open_store(tmp_path / "other", seed=False)
    try:
        a = FastAPI()
        a.include_router(build_router(other, resolver))
        oc = TestClient(a)
        files = {"file": ("p.zip", io.BytesIO(r.content), "application/zip")}
        dry = oc.post("/api/v2/import", files=files, data={"dry_run": "true"})
        assert dry.status_code == 200 and dry.json()["dry_run"] is True
        files = {"file": ("p.zip", io.BytesIO(r.content), "application/zip")}
        res = oc.post("/api/v2/import", files=files)
        assert res.status_code == 200 and res.json()["campaign"] == "camp.one"
        files = {"file": ("p.zip", io.BytesIO(b"junk"), "application/zip")}
        assert oc.post("/api/v2/import", files=files).json()["error"]["code"] == "bad_archive"
    finally:
        other.close()


def test_store_and_legacy_endpoints(c, published):
    (published.data_dir / "tabletop.db").write_bytes(b"SQLite format 3\0old")
    st = c.get("/api/v2/store").json()
    assert st["format"] == 2 and st["schema"] == 1 and st["legacy"]["present"]
    assert str(published.data_dir) not in json.dumps(st)
    r = c.post("/api/v2/legacy/archive", json={"name": "tabletop.db"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "confirm_required"
    r = c.post("/api/v2/legacy/archive", json={"name": "tabletop.db", "confirm": True})
    assert r.status_code == 200 and not (published.data_dir / "tabletop.db").exists()


def test_mounted_in_main_app(tmp_path):
    """create_app builds the format-2 store next to the prototype file and mounts /api/v2; the prototype
    file is reported, never opened (its bytes and mtime stay the same, no -wal/-shm appears) and can be
    archived while the app runs."""
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    from conftest import LoopbackClient

    from app.main import create_app

    import sqlite3
    from contextlib import closing

    proto = tmp_path / "tabletop.db"
    with closing(sqlite3.connect(proto)) as c0:  # a prototype database left in the data folder
        c0.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, revision INTEGER, state_json TEXT)")
        c0.execute("INSERT INTO sessions VALUES ('old', 3, '{}')")
        c0.commit()
    before = (proto.read_bytes(), proto.stat().st_mtime_ns)
    app = create_app(tmp_path)
    with LoopbackClient(app) as cl:
        st = cl.get("/api/v2/store").json()
        assert st["format"] == 2 and st["legacy"]["files"][0]["name"] == "tabletop.db"
        assert st["legacy"]["files"][0]["companions"] == []
        assert (proto.read_bytes(), proto.stat().st_mtime_ns) == before   # never opened by the app
        assert cl.get("/api/active").status_code == 200                  # infra runs on tablebound2.db
        assert (proto.read_bytes(), proto.stat().st_mtime_ns) == before
        assert not (tmp_path / "tabletop.db-wal").exists() and not (tmp_path / "tabletop.db-shm").exists()
        r = cl.post("/api/v2/legacy/archive", json={"name": "tabletop.db", "confirm": True})
        assert r.status_code == 200, r.text
        assert not proto.exists() and (tmp_path / "tablebound2.db").exists()
        assert cl.get("/api/v2/store").json()["legacy"]["present"] is False
        r = cl.post("/api/v2/library/definitions", json={"definition": item("item.z", "Свеча")})
        assert r.status_code == 201
    lan = TestClient(mark_lan(create_app(tmp_path / "b")))
    assert lan.get("/api/v2/library/definitions").status_code == 403
    assert Actor("gm").name == "gm"
    assert door and group  # builders used by sibling tests


def test_map_random_fill_is_seeded_keeps_pinned_and_explains_refusals(c):
    m = dict(a_map("map.big", "Склад"), grid={"cols": 16, "rows": 12, "cell_px": 64}, blocked=["." * 16] * 12,
             points=[{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}],
             regions=[{"id": "nook", "purpose": "placement", "rects": [{"x": 15, "y": 11, "w": 1, "h": 1}]}],
             objects=[{"id": "gen-old", "ref": "item.key", "cell": {"x": 5, "y": 5}, "pinned": True},
                      {"id": "gen-loose", "ref": "item.key", "cell": {"x": 4, "y": 4}}])
    body = {"map": m, "seed": 7, "requests": [{"group": "group.keys", "count": 2}]}
    a = c.post("/api/v2/maps/fill", json=body).json()
    b = c.post("/api/v2/maps/fill", json=body).json()
    assert a == b and len(a["placed"]) == 2 and not a["problems"], a["problems"]              # the same seed, the same map
    ids = [o["id"] for o in a["map"]["objects"]]
    assert "gen-old" in ids and "gen-loose" not in ids                              # pinned stays, unpinned rerolled
    other = c.post("/api/v2/maps/fill", json=dict(body, seed=8)).json()
    assert other["map"]["objects"] != a["map"]["objects"]
    full = c.post("/api/v2/maps/fill", json=dict(body, requests=[{"group": "group.keys", "count": 3, "region": "nook"}])).json()
    assert not full["ok"] and full["placed"] == [] and full["map"] == m               # refused: the draft is kept as is
    assert (full["requested"], full["placeable"], full["reroll_seed"]) == (3, 1, None)
    assert full["problems"][0]["code"] == "region_full" and full["problems"][-1]["code"] == "not_applied"
    assert "nook" in full["problems"][0]["message"] and "ещё 2" in full["problems"][0]["message"]
    part = c.post("/api/v2/maps/fill", json=dict(body, allow_partial=True,
                                                  requests=[{"group": "group.keys", "count": 3, "region": "nook"}])).json()
    assert not part["ok"] and len(part["placed"]) == 1 and part["problems"][0]["code"] == "region_full"
    bad = c.post("/api/v2/maps/fill", json=dict(body, requests=[{"group": "obj.door"}])).json()
    assert bad["problems"][0]["code"] == "empty_pool"
    cleared = c.post("/api/v2/maps/fill", json={"map": m, "clear_only": True}).json()
    assert [o["id"] for o in cleared["map"]["objects"]] == ["gen-old"]


def test_scene_fill_returns_a_draft_without_storing_it(c):
    before = c.get("/api/v2/campaigns/camp.one").json()
    r = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill", json={"seed": 3, "requests": [{"group": "group.keys"}]})
    assert r.status_code == 200
    out = r.json()
    # the tiny hall has no reward budget: the fill is refused and the stored draft comes back as it was
    assert not out["ok"] and out["campaign"]["id"] == "camp.one" and out["changed"] == []
    assert (out["requested"], out["placeable"], out["reroll_seed"]) == (1, 0, None)
    assert {"capacity_refused", "fill_not_applied"} <= {i["code"] for i in out["issues"]}
    part = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
                  json={"seed": 3, "allow_partial": True, "requests": [{"group": "group.keys"}]}).json()
    assert "s1" in part["changed"] and not part["ok"] and part["placed"] == []
    assert c.get("/api/v2/campaigns/camp.one").json() == before                     # nothing stored
    assert c.post("/api/v2/campaigns/camp.one/scenes/nope/fill", json={}).status_code == 422
