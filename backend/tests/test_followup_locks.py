"""Follow-up T2: bound-set / bound-scenario bypass attempts with real data, and EV-05.

- a REAL uploaded map (not a fake id) cannot be put into a set- or scenario-bound campaign;
- campaign copy, save.write/save.load and adv.save/adv.load keep the content lock;
- EV-05: adv.start of a published user scenario no longer silently rebinds an ordinary campaign
  that already has content; a new campaign for the scenario works as before, and the built-in
  Black Tower still starts in an ordinary campaign.
"""

import io

import pytest
from PIL import Image

from conftest import Api, LoopbackClient, cmd
from app.content.samples import cellar_doc

FV = "demo.fantasy_village"
FANTASY = {"format": "tb.tableset@1", "title": "Деревня", "context": "fantasy.kingdom.village",
           "maps": [f"{FV}:map.square", f"{FV}:map.cellar"], "entities": [f"{FV}:npc.elder"]}


@pytest.fixture
def c(night_app):
    with LoopbackClient(night_app) as client:
        yield client


def api(c, sid) -> Api:
    a = Api.__new__(Api)
    a.c, a.sid, a.base = c, sid, f"/api/sessions/{sid}"
    return a


def upload(c) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 120, 30)).save(buf, "PNG")
    r = c.post("/api/assets", files={"file": ("mine.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def set_campaign(c) -> str:
    s = c.post("/api/tablesets", json={"doc": FANTASY}).json()
    assert c.post(f"/api/tablesets/{s['id']}/publish").status_code == 200
    r = c.post(f"/api/tablesets/{s['id']}/start", json={"name": "Партия", "version": 1})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def scenario_campaign(c) -> tuple[str, str]:
    d = c.post("/api/authoring/scenarios", json={"doc": cellar_doc()}).json()
    scn = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    r = c.post("/api/campaigns", json={"name": "Погреб", "template": "adventure", "scenario": scn, "mode": "free"})
    assert r.status_code == 200, r.text
    return r.json()["id"], scn


def send(c, sid, type_, payload, **kw):
    r = c.post(f"/api/sessions/{sid}/commands", json=cmd(type_, payload, **kw))
    assert r.status_code == 200, r.text
    return r.json()


def test_t2_real_uploaded_map_refused_in_bound_campaigns(c):
    aid = upload(c)
    plain = c.get("/api/active").json()["session_id"]
    assert send(c, plain, "scene.create", {"name": "Моя", "asset_id": aid})["status"] == "committed"  # control
    for sid in (set_campaign(c), scenario_campaign(c)[0]):
        before = c.get(f"/api/sessions/{sid}/state").json()
        r = send(c, sid, "scene.create", {"name": "Моя", "asset_id": aid})
        assert r["status"] == "rejected" and r["error"]["code"] == "not_in_set", r
        after = c.get(f"/api/sessions/{sid}/state").json()
        assert after["revision"] == before["revision"] and after["scenes"] == before["scenes"]


def test_t2_copy_keeps_the_lock(c):
    sid = set_campaign(c)
    lock = c.get(f"/api/sessions/{sid}/state").json()["content_lock"]
    new = c.post(f"/api/campaigns/{sid}/copy", json={"name": "Копия"}).json()["id"]
    assert c.get(f"/api/sessions/{new}/state").json()["content_lock"] == lock
    r = send(c, new, "scene.create", {"name": "x", "asset_id": upload(c)})
    assert r["error"]["code"] == "not_in_set"


def test_t2_save_and_load_keep_the_lock(c):
    sid, scn = scenario_campaign(c)
    st = c.get(f"/api/sessions/{sid}/state").json()
    lock = st["content_lock"]
    assert lock and lock["source"] == f"scenario:{scn}"
    assert send(c, sid, "adv.save", {"slot": 1})["status"] == "committed"
    w = send(c, sid, "save.write", {"kind": "quick", "label": "до"})
    assert w["status"] == "committed", w
    st = c.get(f"/api/sessions/{sid}/state").json()
    r = send(c, sid, "adv.load", {"slot": 1}, expected_revision=st["revision"])
    assert r["status"] == "committed", r
    assert c.get(f"/api/sessions/{sid}/state").json()["content_lock"] == lock
    st = c.get(f"/api/sessions/{sid}/state").json()
    r = send(c, sid, "save.load", {"save_id": w["data"]["save"]["id"]}, expected_revision=st["revision"])
    assert r["status"] == "committed", r
    assert c.get(f"/api/sessions/{sid}/state").json()["content_lock"] == lock
    assert send(c, sid, "scene.create", {"name": "x", "asset_id": upload(c)})["error"]["code"] == "not_in_set"


def test_ev05_user_scenario_does_not_silently_rebind_an_ordinary_campaign(c):
    _, scn = scenario_campaign(c)
    plain = c.get("/api/active").json()["session_id"]  # the demo campaign: GM scenes already there
    before = c.get(f"/api/sessions/{plain}/state").json()
    assert before["content_lock"] is None and before["scenes"]
    r = send(c, plain, "adv.start", {"scenario": scn, "mode": "free"})
    assert r["status"] == "rejected" and r["error"]["code"] == "needs_new_campaign", r
    after = c.get(f"/api/sessions/{plain}/state").json()
    assert after["revision"] == before["revision"] and after["content_lock"] is None
    # the GM keeps uploading own maps there
    assert send(c, plain, "scene.create", {"name": "Моя", "asset_id": upload(c)})["status"] == "committed"


def test_ev05_controls_new_campaign_and_black_tower_unchanged(c):
    sid, scn = scenario_campaign(c)  # a new campaign for the scenario: works, bound
    st = c.get(f"/api/sessions/{sid}/state").json()
    assert st["adventure"]["scenario_id"] == scn and st["content_lock"]["source"] == f"scenario:{scn}"
    # restart inside its own campaign stays allowed
    assert send(c, sid, "adv.start", {"scenario": scn, "mode": "free"})["status"] == "committed"
    plain = c.get("/api/active").json()["session_id"]
    r = send(c, plain, "adv.start", {"scenario": "black_tower", "mode": "free"})
    assert r["status"] == "committed"  # the built-in adventure needs no lock: old G1 behaviour
    assert c.get(f"/api/sessions/{plain}/state").json()["content_lock"] is None
