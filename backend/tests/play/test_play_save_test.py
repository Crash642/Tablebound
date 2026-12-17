"""Save-and-finish / resume / exit through the play API (U11, V6 core) and the isolated editor test (V6 debug)."""

from __future__ import annotations

import json

from app.store.campaigns import Campaigns
from app.store.library import Library
from app.store.maps import Maps

from .conftest import P, factory


def test_save_refused_in_pending_check_then_resume_same_state(env):
    pid, devs = env.group("no_gm", heroes=1, dice_mode="physical")
    env.start(pid)
    (h1, _, t1), = devs
    assert env.cmd(env.lan, pid, "move", headers=h1, hero="h1", x=5, y=2).json()["status"] == "committed"
    r = env.cmd(env.lan, pid, "interact", headers=h1, hero="h1", object="door", action="pick_lock")
    assert r.json()["status"] == "committed", r.text
    check = env.lan.get(f"{P}/{pid}/view", headers=h1).json()["view"]["my_pending"]
    assert check is not None
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "pending_check"
    assert env.lan.post(f"{P}/{pid}/save-and-finish", headers=h1, json={}).status_code == 403   # never from a phone
    assert env.pc.get("/api/v2/saves").json() == []                       # nothing resumable before the save
    r = env.cmd(env.lan, pid, "roll", headers=h1, hero="h1", check_id=check["check"], faces=[3] * check["dice_count"])
    assert r.json()["status"] == "committed", r.text
    saved = env.pc.post(f"{P}/{pid}/save-and-finish", json={"expected_revision": r.json()["revision"]})
    assert saved.status_code == 200, saved.text
    snapshot = env.svc.plays.get_save(pid)["state"]
    # finished: commands refused until resume
    late = env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1")
    assert late.json()["status"] == "rejected" and late.json()["error"]["code"] == "playthrough_finished"
    res = env.pc.post(f"{P}/{pid}/resume", json={})
    assert res.status_code == 200, res.text
    assert env.state(pid) == snapshot                                     # exactly the saved moment
    assert env.state(pid)["heroes"] == ["h1"]                             # same party, nobody re-created
    # the phone continues with the same token and the same hero
    v = env.lan.get(f"{P}/{pid}/view", headers=h1).json()
    assert v["view"]["viewer"] == "h1" and v["status"] == "active"
    moved = env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1")
    assert moved.json()["status"] == "committed", moved.text
    # exit without saving (product rule: one manual save, no autosave): the unsaved progress is dropped on the
    # server too — the live game stops, phones cannot keep playing, continuing starts exactly at the save
    ex = env.pc.post(f"{P}/{pid}/exit")
    assert ex.status_code == 200 and ex.json()["saved"] is False
    assert env.svc.plays.get_save(pid)["state"] == snapshot
    assert env.state(pid) == snapshot                                     # live row is back at the save
    after = env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1")
    assert after.json()["status"] == "rejected", after.text
    saves = env.pc.get("/api/v2/saves").json()
    assert len(saves) == 1 and saves[0]["unsaved_progress"] is False and saves[0]["status"] == "exited"
    assert "rng" not in json.dumps(saves)
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200 and env.state(pid) == snapshot
    # a second playthrough of the same campaign is independent
    other, _ = env.group("no_gm", heroes=1)
    env.start(other)
    assert env.svc.plays.get_save(other) is None and env.state(other)["id"] == other


def test_editor_test_playthrough_isolated(env):
    before = Campaigns(env.svc.store).get_version("camp.test", 1)
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1, "scene_id": "s1",
                                       "heroes": [{"class_id": "cls.fighter", "x": 4, "y": 4}, {}]})
    assert r.status_code == 201, r.text
    body = r.json()
    pid = body["id"]
    assert body["test"] is True and "state" in body["view"]               # the author sees the GM view
    st = env.state(pid)
    assert st["test"] and st["heroes"] == ["t1", "t2"]
    assert (st["characters"]["t1"]["pos"]["x"], st["characters"]["t1"]["pos"]["y"]) == (4, 4)
    for type_, payload in (("debug_set_hp", {"character": "t2", "hp": 1}),
                           ("debug_teleport", {"character": "t2", "x": 0, "y": 0})):
        res = env.cmd(env.pc, pid, type_, **payload)
        assert res.json()["status"] == "committed", res.text
    assert env.state(pid)["characters"]["t2"]["hp"] == 1
    # never listed / saved / in the catalog; never reachable from a device
    assert pid not in [p["id"] for p in env.pc.get("/api/v2/playthroughs").json()]
    assert all(not c["campaign_id"].startswith(("~", "__test__")) for c in env.pc.get("/api/v2/catalog").json())
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "test_not_saved"
    assert env.pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).status_code == 403
    lobby_pid = env.lobby("no_gm")
    h, _, _ = env.device(lobby_pid)
    assert env.lan.get(f"{P}/{pid}/view", headers=h).status_code == 403
    assert env.lan.post(f"{P}/test", headers=h, json={"campaign_id": "camp.test", "version": 1}).status_code == 403
    assert Campaigns(env.svc.store).get_version("camp.test", 1) == before   # the publication is untouched
    bad = env.pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1, "scene_id": "nowhere"})
    assert bad.status_code == 422
    assert env.pc.delete(f"{P}/test/{pid}").status_code == 200
    assert env.pc.get(f"{P}/{pid}/view").status_code == 404
    # Q21: one editor-test path — the hidden stored version leaves with the test (no in-memory version any more)
    assert _hidden_versions(env) == []


def _hidden_versions(env):
    from sqlalchemy import select

    from app.store.db import CampaignVersionRow
    with env.svc.store.sm() as db:
        return [(r.campaign_id, r.version) for r in db.scalars(select(CampaignVersionRow).where(
            CampaignVersionRow.campaign_id.startswith("__test__.")))]


def test_both_test_routes_are_one_mechanism(env):
    """Q21: the Workshop button (test-from-draft) and the debug launcher (/play/test) create the same kind of test:
    a hidden stored version readable by every route, started by the same engine, gone on exit from either API."""
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.test", "version": 1, "scene_id": "s1",
                                       "heroes": [{"class_id": "cls.fighter", "x": 4, "y": 4}]})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    info = env.pc.get(f"/api/v2/playthroughs/{pid}/state").json()         # the other API sees the same playthrough
    assert info["campaign_id"] == "__test__.camp.test" and info["test"] is True
    assert info["state"]["heroes"][0]["id"] == "t1"
    assert _hidden_versions(env) == [("__test__.camp.test", info["campaign_version"])]
    assert env.pc.delete(f"/api/v2/playthroughs/{pid}").status_code == 200    # leaving via the other API
    assert _hidden_versions(env) == []
    # a normal playthrough can never use a hidden version
    r = env.pc.post(f"{P}/lobbies", json={"campaign_id": "__test__.camp.test", "version": 1, "mode": "no_gm"})
    assert r.status_code in (404, 409, 422)


def test_editor_test_from_draft(env):
    cv = json.loads(factory.make_version([{"id": "chest", "ref": "obj.chest", "cell": {"x": 3, "y": 2},
                                           "contents": ["pot.heal"]}]).model_dump_json())
    store = env.svc.store
    Library(store).batch_import(list(cv["defs"].values()))
    Maps(store).create(cv["maps"]["map.hall@1"])
    party = dict(cv["campaign"]["party"], allowed_classes=["cls.fighter"])    # pins the class in the version
    Campaigns(store).create(dict(cv["campaign"], id="camp.draft", name="Черновик", kind="free_table", party=party,
                                 start_point="in"))
    r = env.pc.post(f"{P}/test", json={"campaign_id": "camp.draft"})
    assert r.status_code == 201, r.text
    assert Campaigns(store).versions("camp.draft") == []                   # nothing was published
    assert r.json()["view"]["state"]["started"] is True
    # the Workshop button with a class hero whose stats the author left untouched: legal stats are picked
    r = env.pc.post("/api/v2/playthroughs/test-from-draft",
                    json={"campaign_id": "camp.draft", "heroes": [{"id": "t1", "name": "Проба", "class_id": "cls.fighter"}]})
    assert r.status_code == 201 and r.json()["start"]["status"] == "committed", r.text
