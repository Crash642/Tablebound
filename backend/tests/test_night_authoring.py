"""User drafts -> verified published versions -> real G1 play (N4: NC-401…NC-408)."""

import copy
import json

import pytest
from sqlalchemy import func, select

from conftest import Api, LoopbackClient
from app.adventure.scenario import load_scenario
from app.content.analysis import analyze, control_playthrough
from app.domain.dice import seeded_rng
from app.main import create_app
from app.storage.db import ScenarioVersionRow

FV = "demo.fantasy_village"
H1, H2 = "hero_ranger", "hero_healer"
KEY, AMULET = "item_key_iron", "item_amulet"


def cellar_doc():
    return {
        "format": "tb.scenario@1", "title": "Погреб старосты", "intro": "Староста просит заглянуть в погреб.",
        "context": "fantasy.kingdom.village", "heroes": [f"{FV}:hero.ranger", f"{FV}:hero.healer"],
        "items": [f"{FV}:item.key_iron", f"{FV}:item.amulet"],
        "maps": [{"id": "square", "asset": f"{FV}:map.square", "regions": {"well": [0, 0, 4, 4], "door": [8, 4, 12, 8]},
                  "spawn": {H1: [1, 1], H2: [2, 1]}, "reveal": ["well"]},
                 {"id": "cellar", "asset": f"{FV}:map.cellar", "regions": {"all": [0, 0, 8, 6]}}],
        "start": "elder",
        "nodes": [
            {"template": "talk@1", "id": "elder", "params": {
                "title": "Староста", "text": "У колодца ждёт староста.", "map": "square", "npc": "Староста",
                "label": "Расспросить", "line": "Вот ключ от погреба.", "give": KEY, "flag": "asked",
                "next": {"label": "К двери погреба", "to": "door"}}},
            {"template": "key_gate@1", "id": "door", "params": {
                "title": "Дверь погреба", "text": "Дубовая дверь.", "reveal": [["square", "door"]], "key": KEY,
                "open_label": "Отпереть", "open_text": "Ключ поворачивается.", "to": "cellar",
                "other": [{"label": "Вернуться к старосте", "to": "elder"}]}},
            {"template": "check_two_outcomes@1", "id": "cellar", "params": {
                "title": "Погреб", "text": "Темно и сыро.", "map": "cellar", "reveal": [["cellar", "all"]],
                "label": "Обыскать полки", "stat": "lovk", "dc": 8,
                "success": {"text": "На полке оберег.", "to": "exit", "give": AMULET},
                "failure": {"text": "Полка рушится.", "to": "exit", "damage": 2}}},
            {"template": "goto@1", "id": "exit", "params": {
                "title": "Выход", "text": "Лестница наверх.", "exits": [{"label": "Подняться", "to": "end"}]}},
            {"template": "ending@1", "id": "end", "params": {"title": "Погреб проверен", "text": "Староста доволен.",
                                                             "kind": "good"}},
        ]}


@pytest.fixture
def c(night_app):
    with LoopbackClient(night_app) as client:
        yield client


def draft(c, doc):
    r = c.post("/api/authoring/scenarios", json={"doc": doc})
    assert r.status_code == 200, r.text
    return r.json()


def campaign(c, scenario):
    return c.post("/api/campaigns", json={"name": "Проверка", "template": "adventure", "scenario": scenario,
                                          "mode": "free", "show_table": True})


class Play(Api):
    OBS = {"adv.choose", "adv.use", "adv.give", "adv.recover", "adv.load"}

    def __init__(self, c, sid):
        self.c, self.sid, self.base = c, sid, f"/api/sessions/{sid}"

    def post(self, type_, payload=None, **kw):
        if type_ in self.OBS and "expected_revision" not in kw:
            kw["expected_revision"] = self.state()["revision"]
        return super().post(type_, payload, **kw)

    def go(self, choice, hero=H1):
        r = self.post("adv.choose", {"node_id": self.state()["adventure"]["node_id"], "choice_id": choice,
                                     "hero_id": hero})
        assert r["status"] == "committed", r
        return r

    def view(self):
        return self.c.get(f"{self.base}/player-state").json()


def n_versions(app):
    with app.state.library.sm() as db:
        return db.scalar(select(func.count()).select_from(ScenarioVersionRow))


# --- NC-401 ---------------------------------------------------------------------------------------

def test_nc401_incomplete_draft_is_saved_but_cannot_publish_or_start(c, night_app):
    doc = cellar_doc()
    doc["heroes"] = doc["heroes"][:1]
    doc["nodes"][1]["params"]["to"] = "basement"  # dangling link
    del doc["nodes"][4]  # no ending
    d = draft(c, doc)
    codes = {(p["path"], p["code"]) for p in d["problems"]}
    assert ("heroes", "heroes_count") in codes
    got = c.get(f"/api/authoring/scenarios/{d['id']}").json()
    assert got["doc"]["heroes"] == doc["heroes"] and got["problems"] == d["problems"]  # stored as is
    before = {x["id"] for x in c.get("/api/campaigns").json()["campaigns"]}
    r = c.post(f"/api/authoring/scenarios/{d['id']}/publish")
    assert r.status_code == 422 and r.json()["problems"]
    for sid in (d["id"], f"u_{d['id'][3:]}_v1"):  # a draft is never startable
        assert campaign(c, sid).status_code == 422
    assert {x["id"] for x in c.get("/api/campaigns").json()["campaigns"]} == before
    assert n_versions(night_app) == 0
    doc["heroes"] = cellar_doc()["heroes"]  # second problem set: graph errors with paths
    d2 = c.put(f"/api/authoring/scenarios/{d['id']}", json={"doc": doc}).json()
    msgs = " ".join(p["path"] + ":" + p["message"] for p in d2["problems"])
    assert "basement" in msgs and "концовк" in msgs


# --- NC-402 / NC-405 ------------------------------------------------------------------------------

def test_nc402_nc405_fix_publish_play_to_ending_save_restart_restore(c, night_app, data_dir):
    d = draft(c, cellar_doc())
    assert d["problems"] == []
    pub = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()
    sid_scn = pub["scenario_id"]
    assert sid_scn == f"u_{d['id'][3:]}_v1"
    rep = pub["report"]
    assert rep["analysis"]["complete"] and rep["analysis"]["endings_reachable"] == ["end"]
    assert rep["analysis"]["unreachable"] == [] and rep["analysis"]["soft_locks"] == []
    assert rep["control"]["ending"] == "end" and "hp/defeat" in rep["analysis"]["limits"]
    r = campaign(c, sid_scn)
    assert r.status_code == 200, r.text
    camp = r.json()["id"]
    a = Play(c, camp)
    st = a.state()
    assert st["adventure"]["scenario_id"] == sid_scn and st["content_lock"]["source"] == f"scenario:{sid_scn}"
    assert st["scenes"]["square"]["library_ref"] == f"{FV}:map.square" and st["published_scene_id"] == "square"
    assert st["blackout"] is False  # the user allowed showing the table at creation
    assert {ch["id"] for ch in a.view()["adventure"]["choices"]} == {"talk", "next"}
    a.go("talk")
    adv = a.state()["adventure"]
    assert KEY in adv["heroes"][H1]["items"] and adv["flags"] == {"asked": True}
    fog = a.state()["scenes"]["square"]["fog"]["rev"]
    a.go("next")
    assert a.state()["scenes"]["square"]["fog"]["rev"] > fog  # door region revealed on entry
    a.go("open", H2)  # any hero may use the party's key
    assert a.state()["adventure"]["node_id"] == "cellar" and a.state()["published_scene_id"] == "cellar"
    a.ok("adv.save", {"slot": 1})
    c.__exit__(None, None, None)
    app2 = create_app(data_dir, rng=seeded_rng(3))  # restart: same data dir, new process state
    with LoopbackClient(app2) as c2:
        b = Play(c2, camp)
        assert b.state()["adventure"]["node_id"] == "cellar"
        b.go("try", H2)  # real server roll (seeded): either outcome must lead on
        adv = b.state()["adventure"]
        roll = next(e for e in reversed(adv["log"]) if e["kind"] == "check")["roll"]
        if roll["success"]:
            assert AMULET in adv["heroes"][H2]["items"]
        else:
            assert adv["heroes"][H2]["hp"] == 8 - 2
        b.go("go0", H1)
        adv = b.state()["adventure"]
        assert adv["status"] == "ended" and adv["ending"] == "end"
        assert b.view()["adventure"]["ending"]["title"] == "Погреб проверен"
        b.ok("adv.load", {"slot": 1})  # restore the save made before the restart
        adv = b.state()["adventure"]
        assert adv["status"] == "playing" and adv["node_id"] == "cellar" and adv["flags"] == {"asked": True}
        assert KEY in adv["heroes"][H1]["items"] and AMULET not in adv["heroes"][H2]["items"]


# --- NC-403 ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("mut, code, path_part", [
    (lambda d: d["nodes"][1]["params"].update(key="item_ghost"), "scenario", "door"),
    (lambda d: d["nodes"].append({"raw": {"id": "x", "title": "x", "text": "x", "choices": [
        {"id": "c", "label": "c", "kind": "move", "requires": [{"flag": "never_set"}],
         "effects": [{"do": "goto", "node": "end"}]}]}}), "scenario", "never_set"),
    (lambda d: d["nodes"].append({"raw": {"id": "x", "title": "x", "text": "x", "choices": [
        {"id": "c", "label": "c", "kind": "move", "effects": [{"do": "summon", "what": "dragon"}]}]}}),
     "scenario", "nodes"),
    (lambda d: d["heroes"].append(f"{FV}:hero.ranger"), "schema", "heroes"),
    (lambda d: d["maps"][0].update(asset=f"{FV}:map.atlantis"), "unknown_asset", "maps[0]"),
    (lambda d: d["nodes"][2]["params"].update(stat="charisma"), "bad_params", "nodes[2].params.stat"),
])
def test_nc403_broken_documents_refused_atomically(c, night_app, mut, code, path_part):
    doc = cellar_doc()
    mut(doc)
    d = draft(c, doc)
    assert any(p["code"] == code and path_part in p["path"] + p["message"] for p in d["problems"]), d["problems"]
    r = c.post(f"/api/authoring/scenarios/{d['id']}/publish")
    assert r.status_code == 422
    assert n_versions(night_app) == 0


# --- NC-404 ---------------------------------------------------------------------------------------

def test_nc404_key_behind_its_own_door_and_soft_lock(c, night_app):
    doc = cellar_doc()  # the key is moved behind the door it opens
    doc["nodes"][0]["params"].pop("give")
    doc["nodes"][2] = {"template": "find@1", "id": "cellar", "params": {
        "title": "Погреб", "text": "Темно.", "label": "Искать", "found": "Ключ!", "give": KEY,
        "next": {"label": "Наверх", "to": "exit"}}}
    d = draft(c, doc)
    codes = {(p["code"], p["path"]) for p in d["problems"]}
    assert ("no_ending", "nodes") in codes
    assert {("unreachable_node", f"nodes[{n}]") for n in ("cellar", "exit", "end")} <= codes
    doc = cellar_doc()  # soft lock: a failed check breaks the only key, the elder speaks once
    doc["nodes"][1] = {"raw": {"id": "door", "title": "Дверь", "text": "Ржавый замок.", "choices": [
        {"id": "pick", "label": "Повернуть ключ", "kind": "check", "requires": [{"item": KEY}],
         "check": {"stat": "sila", "dc": 9},
         "success": [{"do": "text", "text": "Открыто."}, {"do": "goto", "node": "cellar"}],
         "failure": [{"do": "text", "text": "Ключ сломан."}, {"do": "take", "item": KEY}, {"do": "goto", "node": "door"}]},
        {"id": "back", "label": "Назад", "kind": "move", "effects": [{"do": "goto", "node": "elder"}]}]}}
    d = draft(c, doc)
    assert {p["code"] for p in d["problems"]} == {"soft_lock"}
    assert {p["path"] for p in d["problems"]} >= {"nodes[door]"}
    assert c.post(f"/api/authoring/scenarios/{d['id']}/publish").status_code == 422
    rep, probs = analyze(load_scenario("black_tower"))  # the built-in adventure passes the same check
    assert rep.complete and not probs and set(rep.endings_reachable) == {"end_dark", "end_light"}


# --- NC-406 ---------------------------------------------------------------------------------------

def test_nc406_editing_creates_a_new_version_old_play_keeps_its_own(c, night_app):
    d = draft(c, cellar_doc())
    v1 = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    a = Play(c, campaign(c, v1).json()["id"])
    a.go("talk")
    a.ok("adv.save", {"slot": 2})
    doc = cellar_doc()
    doc["nodes"][0]["params"]["text"] = "Староста теперь у мельницы."
    doc["nodes"][4]["params"]["title"] = "Новая концовка"
    assert c.put(f"/api/authoring/scenarios/{d['id']}", json={"doc": doc}).json()["problems"] == []
    v2 = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    assert v2.endswith("_v2") and v2 != v1
    assert a.state()["adventure"]["scenario_id"] == v1
    a.ok("adv.load", {"slot": 2})
    a.go("next")
    a.go("open")
    assert a.state()["adventure"]["scenario_id"] == v1
    with night_app.state.library.sm() as db:
        old = json.loads(db.get(ScenarioVersionRow, v1).compiled_json)
    assert old["nodes"][0]["text"] == "У колодца ждёт староста."  # the published v1 never changed
    b = Play(c, campaign(c, v2).json()["id"])
    assert b.view()["adventure"]["node_text"] == "Староста теперь у мельницы."
    lst = c.get("/api/authoring/scenarios").json()["drafts"]
    assert next(x for x in lst if x["id"] == d["id"])["published"] == sorted([v1, v2])


# --- NC-407 ---------------------------------------------------------------------------------------

def test_nc407_author_api_closed_to_lan_and_players_see_one_node(c, night_app, lan_client_for):
    d = draft(c, cellar_doc())
    v1 = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    lan, headers = lan_client_for(night_app)
    urls = [("get", "/api/authoring/scenarios"), ("get", f"/api/authoring/scenarios/{d['id']}"),
            ("post", "/api/authoring/scenarios"), ("post", f"/api/authoring/scenarios/{d['id']}/publish"),
            ("get", "/api/tablesets"), ("post", "/api/tablesets")]
    for h in ({}, headers):
        for m, u in urls:
            r = getattr(lan, m)(u, headers=h, **({"json": {"doc": cellar_doc()}} if m == "post" else {}))
            assert r.status_code in (401, 403), (m, u, r.status_code)
            assert "Погреб" not in r.text and "elder" not in r.text
    a = Play(c, campaign(c, v1).json()["id"])
    pv = json.dumps(a.view(), ensure_ascii=False)
    assert "Староста" in pv and "Лестница наверх" not in pv and "Полка рушится" not in pv  # only the current node
    assert "adventure" not in json.dumps(c.get(f"{a.base}/public-state").json())


# --- NC-408 + GM example --------------------------------------------------------------------------

def test_nc408_black_tower_and_m1_unchanged_gm_event_in_user_campaign(c, night_app):
    r = c.post("/api/campaigns", json={"name": "Сигнал", "template": "adventure", "mode": "free"})
    bt = Play(c, r.json()["id"])
    assert bt.state()["adventure"]["scenario_id"] == "black_tower" and bt.state()["content_lock"] is None
    assert control_playthrough(load_scenario("black_tower"))["ok"]
    demo = Play(c, c.get("/api/active").json()["session_id"])
    assert demo.ok("scene.create", {"name": "Склеп", "demo": "crypt"})["status"] == "committed"
    d = draft(c, cellar_doc())
    v1 = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    a = Play(c, campaign(c, v1).json()["id"])
    a.ok("story.configure", {"beats": [], "events": [
        {"id": "rats", "name": "Крысы в погребе", "scene_id": "cellar",
         "actions": [{"type": "fog.reveal_region", "scene_id": "cellar", "region_id": "all"},
                     {"type": "flag.set", "name": "rats", "value": True}]}]})
    a.go("talk")
    a.go("next")
    a.go("open")
    rev = a.state()["scenes"]["cellar"]["fog"]["rev"]
    a.ok("event.trigger", {"event_id": "rats"})
    st = a.state()
    assert st["story"]["flags"]["rats"] is True and st["scenes"]["cellar"]["fog"]["rev"] > rev
    assert st["adventure"]["flags"] == {"asked": True}  # GM story flags and adventure flags stay separate
