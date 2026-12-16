"""End to end with the REAL engine (app.game.engine / views): store + API + reducer + role views + save (U11)."""

import json
import uuid

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.v2 import build_router
from app.store.campaigns import Campaigns

engine = pytest.importorskip("app.game.engine")
factory = pytest.importorskip("game.factory")          # tests/game/factory.py (hand-built campaign versions)

ROOM = [
    {"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2}, "contents": ["pot.heal", "pot.might"]},
    {"id": "door", "ref": "obj.door", "cell": {"x": 6, "y": 2}},
]


class P:
    def __init__(self, role, device_id=None):
        self.role, self.device_id = role, device_id


def resolver(request: Request):
    return P(request.headers.get("x-role", "gm"), request.headers.get("x-device"))


@pytest.fixture
def c(store):
    cv = json.loads(factory.make_version(ROOM).model_dump_json())
    with store.sm() as db:
        Campaigns(store).store_version(db, cv)
        db.commit()
    a = FastAPI()
    a.include_router(build_router(store, resolver))
    return TestClient(a)


def send(c, pid, rev, type_, headers=None, **payload):
    r = c.post(f"/api/v2/playthroughs/{pid}/commands", headers=headers or {},
               json={"command_id": uuid.uuid4().hex, "type": type_, "expected_revision": rev, "payload": payload})
    assert r.status_code == 200, r.text
    return r.json()


D1 = {"x-role": "player", "x-device": "d1"}
D2 = {"x-role": "player", "x-device": "d2"}


def test_real_engine_flow(c):
    r = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.test", "version": 1, "mode": "gm"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert "rng_seed" not in json.dumps(r.json())                          # the GM view hides the seed
    heroes = [factory.hero("ann", controller="device:d1"), factory.hero("bob", cls="cls.rogue", controller="device:d2")]
    out = send(c, pid, 0, "start", heroes=heroes, dice_mode="physical")
    assert out["status"] == "committed", out
    # a device sees its own hero's private block only
    v1 = c.get(f"/api/v2/playthroughs/{pid}/state", headers=D1).json()["state"]
    assert v1["viewer"] == "ann" and "state" not in v1
    v3 = c.get(f"/api/v2/playthroughs/{pid}/state", headers={"x-role": "player", "x-device": "d3"}).json()["state"]
    assert "viewer" not in v3 and "me" not in v3                          # controls nobody -> table view
    rev = out["revision"]
    out = send(c, pid, rev, "move", D1, hero="ann", x=5, y=2)
    assert out["status"] == "committed", out
    out = send(c, pid, out["revision"], "interact", D1, hero="ann", object="door", action="pick_lock")
    assert out["status"] == "committed", out
    check_id = c.get(f"/api/v2/playthroughs/{pid}/state", headers=D1).json()["state"]["my_pending"]["check"]
    r = c.post(f"/api/v2/playthroughs/{pid}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "pending_check"
    bad = send(c, pid, out["revision"], "roll", D2, hero="ann", check_id=check_id, faces=[6, 6])
    assert bad["status"] == "rejected" and bad["error"]["code"] == "forbidden"
    rolled = send(c, pid, out["revision"], "roll", D1, hero="ann", check_id=check_id, faces=[4, 4])
    assert rolled["status"] == "committed", rolled
    assert all(e["audience"] in ("all", "hero:ann") for e in rolled["log"])
    r = c.post(f"/api/v2/playthroughs/{pid}/save-and-finish", json={"expected_revision": rolled["revision"]})
    assert r.status_code == 200, r.text
    saves = c.get("/api/v2/saves").json()
    assert [h["name"] for h in saves[0]["heroes"]] == ["Ann", "Bob"] and "rng" not in json.dumps(saves)
    before = c.get(f"/api/v2/playthroughs/{pid}/state").json()["state"]["state"]
    r = c.post(f"/api/v2/playthroughs/{pid}/resume", json={})
    assert r.status_code == 200
    after = r.json()["state"]["state"]
    assert after == before and after["heroes"] == ["ann", "bob"]          # the same party, nothing re-created
    late = c.post(f"/api/v2/playthroughs/{pid}/commands", headers=D1, json={
        "command_id": uuid.uuid4().hex, "type": "end_turn", "expected_revision": rolled["revision"],
        "payload": {"hero": "bob"}})
    assert late.status_code == 409 and late.json()["error"]["code"] == "stale_revision"
    assert "viewer" in late.json()["error"]["params"]["state"] or "heroes" in late.json()["error"]["params"]["state"]


def test_real_engine_no_gm_host_and_test_mode(c):
    host = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.test", "version": 1, "mode": "no_gm"}).json()
    out = send(c, host["id"], 0, "start", heroes=[factory.hero("ann", controller="device:d1")])
    assert out["status"] == "committed", out
    st = c.get(f"/api/v2/playthroughs/{host['id']}/state").json()["state"]
    assert "state" not in st and "me" not in st                            # the no-GM host never gets the GM dump
    dbg = send(c, host["id"], out["revision"], "debug_set_hp", character="ann", hp=1)
    assert dbg["status"] == "rejected" and dbg["error"]["code"] == "forbidden"   # debug only in an editor test
    t = c.post("/api/v2/playthroughs", json={"campaign_id": "camp.test", "version": 1, "mode": "solo",
                                             "test": True}).json()
    out = send(c, t["id"], 0, "start", heroes=[factory.hero("ann")])
    assert out["status"] == "committed", out
    dbg = send(c, t["id"], out["revision"], "debug_set_hp", character="ann", hp=1)
    assert dbg["status"] == "committed", dbg
    r = c.post(f"/api/v2/playthroughs/{t['id']}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "test_not_saved"


def test_real_publish_pins_and_refuses(store):
    pytest.importorskip("app.game.publish")
    from app.store.errors import Invalid
    from app.store.library import Library
    from app.store.maps import Maps

    cv = json.loads(factory.make_version([{"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2},
                                           "contents": ["pot.heal"]}]).model_dump_json())
    lib, camps = Library(store), Campaigns(store)
    lib.batch_import(list(cv["defs"].values()))
    Maps(store).create(cv["maps"]["map.hall@1"])
    camps.create(dict(cv["campaign"], kind="free_table"))          # no start point yet
    with pytest.raises(Invalid) as e:
        camps.publish("camp.test")
    assert any(i["code"] == "start_point_missing" for i in e.value.params["issues"])
    assert camps.versions("camp.test") == []
    assert camps.validate("camp.test")["ok"] is False
    camps.update("camp.test", dict(cv["campaign"], kind="free_table", start_point="in"))
    assert camps.validate("camp.test")["ok"] is True
    res = camps.publish("camp.test")
    v1 = camps.get_version("camp.test", 1)
    # referenced content + the party classes/templates the lobby may offer (empty allowed_classes = all
    # supported classes, pinned transitively with their abilities/items) — nothing unrelated
    assert res["version"] == 1 and {"obj.chest", "pot.heal"} <= set(v1["defs"])
    extra_kinds = {v1["defs"][k]["kind"] for k in set(v1["defs"]) - {"obj.chest", "pot.heal"}}
    assert "class" in extra_kinds
    assert extra_kinds <= {"class", "hero_template", "ability", "effect", "weapon", "gear", "consumable",
                           "tool", "item"}
    lib.update("pot.heal", dict(cv["defs"]["pot.heal"], ops=[{"op": "heal", "amount": 9}]))
    assert camps.get_version("camp.test", 1) == v1                 # library edit: the publication is pinned
    assert v1["defs"]["pot.heal"]["ops"][0]["amount"] == 4
