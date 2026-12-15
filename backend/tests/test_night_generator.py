"""Seeded generator and blind mode (N5: NC-501…NC-508). No model, no network."""

import json
import socket

import pytest
from sqlalchemy import func, select

from conftest import Api, LoopbackClient
from app.content.generator import GenerationError, canonical, generate, summary
from app.main import create_app
from app.storage.db import ScenarioDraftRow, SessionRow

FV = "demo.fantasy_village"
SS = "demo.scifi_station"
VILLAGE, STATION = "fantasy.kingdom.village", "scifi.orbit.station"
SEEDS = list(range(12))


@pytest.fixture
def app(night_app):
    return night_app


@pytest.fixture
def c(app):
    with LoopbackClient(app) as client:
        yield client


def counts(app):
    with app.state.library.sm() as db:
        return (db.scalar(select(func.count()).select_from(ScenarioDraftRow)),
                db.scalar(select(func.count()).select_from(SessionRow)))


# --- NC-501 / NC-502 / NC-503 ---------------------------------------------------------------------

def test_nc501_same_seed_same_canonical_scenario(c, app, data_dir, night_packs_template, tmp_path):
    a = generate(app.state.library, {"context": VILLAGE, "seed": 1234, "length": 6})
    b = generate(app.state.library, {"context": VILLAGE, "seed": 1234, "length": 6})
    assert canonical(a["doc"]) == canonical(b["doc"]) and a["scenario"]["nodes"] == b["scenario"]["nodes"]
    import shutil  # an independent installation of the same pack versions gives the same document
    other = tmp_path / "other"
    shutil.copytree(night_packs_template, other)
    app2 = create_app(other)
    with LoopbackClient(app2):
        c2 = generate(app2.state.library, {"context": VILLAGE, "seed": 1234, "length": 6})
    assert canonical(c2["doc"]) == canonical(a["doc"])


@pytest.mark.parametrize("context", [VILLAGE, STATION])
def test_nc502_nc503_twelve_fixed_seeds_valid_and_different(c, app, context):
    docs, results = {}, []
    for seed in SEEDS:
        g = generate(app.state.library, {"context": context, "seed": seed, "length": 5})
        results.append((seed, g["attempt"], g["report"]["control"]["ending"], g["report"]["analysis"]["complete"]))
        assert g["report"]["analysis"]["complete"] and not g["report"]["analysis"]["soft_locks"]
        assert g["report"]["analysis"]["unreachable"] == [] and g["report"]["control"]["ending"] in ("end_good", "end_bad")
        refs = set(g["doc"]["heroes"]) | set(g["doc"]["items"]) | {m["asset"] for m in g["doc"]["maps"]}
        world = FV if context == VILLAGE else SS
        assert all(r.startswith(world + ":") for r in refs), refs  # never mixes worlds
        docs[seed] = canonical(g["doc"])
    distinct = len(set(docs.values()))
    shapes = {json.dumps(summary(json.loads(d))["templates"]) for d in docs.values()}
    assert distinct == 12 and len(shapes) >= 6, (distinct, len(shapes))
    print(context, results)


def test_nc503_rich_request_with_fork_and_budget(c, app):
    ok = 0
    for seed in SEEDS:
        g = generate(app.state.library, {"context": VILLAGE, "seed": seed, "length": 8, "difficulty": "hard",
                                         "features": ["check", "key_gate", "fork", "find", "talk"], "max_damage": 12})
        assert sum(n["params"]["failure"].get("damage", 0) for n in g["doc"]["nodes"]
                   if n["template"] == "check_two_outcomes@1") <= 12
        ok += 1
    assert ok == 12


# --- NC-504 -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("req, code", [
    ({"context": "fantasy.desert.oasis"}, "no_maps"),
    ({"context": VILLAGE, "party": 3}, "party_size"),
    ({"context": VILLAGE, "features": ["combat"]}, "unsupported"),
    ({"context": VILLAGE, "features": ["check"], "difficulty": "hard", "length": 10, "max_damage": 3,
      "max_attempts": 4}, "attempts_exhausted"),
    ({"context": VILLAGE, "maps": [f"{SS}:map.dock"]}, "out_of_context"),
    ({"context": VILLAGE, "maps": ["C:/maps/x.png"]}, "bad_ref"),
    ({"context": VILLAGE, "length": 99}, "schema"),
    ({"context": VILLAGE, "spells": True}, "schema"),
    ({}, "schema"),
])
def test_nc504_impossible_requests_refused_with_diagnosis(c, app, req, code):
    before = counts(app)
    with pytest.raises(GenerationError) as e:
        generate(app.state.library, req)
    assert code in {p.code for p in e.value.problems}, e.value.problems
    if code == "attempts_exhausted":
        assert len(e.value.attempts) == 4 and all(a["problems"][0]["code"] == "budget_exceeded"
                                                  for a in e.value.attempts)
    r = c.post("/api/generator/blind", json={"doc": req})
    assert r.status_code == 422 and code in {p["code"] for p in r.json()["problems"]}
    assert counts(app) == before  # no draft, no campaign


def test_nc504_key_gate_without_key_in_set(c, app):
    doc = {"format": "tb.tableset@1", "title": "Без ключей", "context": VILLAGE,
           "maps": [f"{FV}:map.square"], "entities": [f"{FV}:hero.ranger", f"{FV}:hero.healer", f"{FV}:item.herb"]}
    sid = c.post("/api/tablesets", json={"doc": doc}).json()["id"]
    assert c.post(f"/api/tablesets/{sid}/publish").status_code == 200
    with pytest.raises(GenerationError) as e:
        generate(app.state.library, {"set_id": sid, "set_version": 1, "features": ["key_gate", "check"]})
    assert {p.code for p in e.value.problems} == {"no_key_item"}
    g = generate(app.state.library, {"set_id": sid, "set_version": 1, "features": ["check", "find"]})
    assert {m["asset"] for m in g["doc"]["maps"]} == {f"{FV}:map.square"}  # only the set's geography


# --- NC-505 -----------------------------------------------------------------------------------------

PRIORITY = ["talk", "search", "open", "try", "next", "go0"]


def play_to_end(a: Api, max_steps=200):
    for _ in range(max_steps):
        st = a.state()
        adv = st["adventure"]
        if adv["status"] == "ended":
            return adv
        if adv["status"] == "defeated":
            a.ok("adv.recover", {}, expected_revision=st["revision"])
            continue
        ids = [ch["id"] for ch in a.c.get(f"{a.base}/player-state").json()["adventure"]["choices"]]
        cid = next(p for p in PRIORITY if p in ids)
        hero = next(h for h, hs in adv["heroes"].items() if hs["hp"] > 0)
        r = a.post("adv.choose", {"node_id": adv["node_id"], "choice_id": cid, "hero_id": hero},
                   expected_revision=st["revision"])
        assert r["status"] == "committed", r
    raise AssertionError("no ending")


def test_nc505_generated_adventure_plays_to_an_ending_offline(c, app, monkeypatch):
    def no_net(*a, **k):
        raise OSError("network disabled in this test")
    monkeypatch.setattr(socket, "create_connection", no_net)
    monkeypatch.setattr(socket.socket, "connect", lambda self, addr: no_net())
    r = c.post("/api/generator/draft", json={"doc": {"context": STATION, "seed": 7, "length": 6,
                                                     "features": ["check", "key_gate", "talk", "find", "fork"]}})
    assert r.status_code == 200 and r.json()["problems"] == [], r.text
    d = r.json()["id"]
    pub = c.post(f"/api/authoring/scenarios/{d}/publish").json()
    camp = c.post("/api/campaigns", json={"name": "Сгенерировано", "template": "adventure",
                                          "scenario": pub["scenario_id"], "mode": "free", "show_table": True}).json()
    a = Api.__new__(Api)
    a.c, a.sid, a.base = c, camp["id"], f"/api/sessions/{camp['id']}"
    st = a.state()
    assert st["scenes"] and all(s["library_ref"].startswith(SS + ":") for s in st["scenes"].values())
    adv = play_to_end(a)
    assert adv["ending"] in ("end_good", "end_bad")
    st = a.state()
    assert st["published_scene_id"] in st["scenes"] and len(adv["log"]) > 5
    doc = c.get(f"/api/authoring/scenarios/{d}").json()["doc"]
    assert any(n["template"] == "key_gate@1" for n in doc["nodes"])  # the played one had a gate


# --- NC-506 / NC-507 / NC-508 -------------------------------------------------------------------------

def _texts(doc):
    out = {}
    for n in doc["nodes"]:
        p = n["params"]
        out[n["id"]] = {x for x in (p.get("title"), p.get("text"), p.get("line"), p.get("found"), p.get("open_text"))
                        if x} | {p[k]["text"] for k in ("success", "failure") if k in p}
    return out


def test_nc506_nc507_nc508_blind_is_spoiler_free_until_revealed(c, app, data_dir):
    req = {"context": VILLAGE, "length": 6, "seed": 99, "features": ["check", "key_gate", "talk", "find"]}
    r = c.post("/api/generator/blind", json={"doc": req})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"campaign_id", "draft_id", "public"} and set(body["public"]) == {"context", "length",
                                                                                          "difficulty"}
    camp, did = body["campaign_id"], body["draft_id"]
    assert c.get(f"/api/authoring/scenarios/{did}").status_code == 403  # author content withheld
    lst = c.get("/api/authoring/scenarios").json()["drafts"]
    assert next(x for x in lst if x["id"] == did)["title"] == "Приключение-сюрприз"
    a = Api.__new__(Api)
    a.c, a.sid, a.base = c, camp, f"/api/sessions/{camp}"
    seen_payloads = []

    def surfaces():
        st = a.state()
        msgs = []
        with c.websocket_connect(f"/ws/sessions/{camp}?role=gm") as ws:
            while not msgs or msgs[-1]["type"] != "state":
                msgs.append(ws.receive_json())
        assert msgs[-1]["state"] == st  # WS snapshot = filtered REST state
        pv = c.get(f"{a.base}/player-state").json()
        pub = c.get(f"{a.base}/public-state").json()
        saves = c.get(f"{a.base}/adventure/saves").json()
        conflict = c.post(f"{a.base}/commands", json={"command_id": __import__("uuid").uuid4().hex, "type": "adv.recover",
                                                      "payload": {}, "expected_revision": st["revision"] - 1})
        assert conflict.status_code == 409 and conflict.json()["state"] == st
        seen_payloads.append(json.dumps([st, pv, pub, saves, conflict.json(), msgs], ensure_ascii=False))
        return st
    st = surfaces()
    assert st["blind"] is True and set(st["scenes"]) <= {st["published_scene_id"]}
    assert st["content_lock"] == {"source": "blind", "blind": True}
    pv = c.get(f"{a.base}/player-state").json()
    assert pv["adventure"]["scenario_title"] == "Приключение-сюрприз"
    for sc_id in ("m2", "m3"):
        assert c.get(f"{a.base}/scenes/{sc_id}/fog.png").status_code == 404
    bad = a.post("adv.choose", {"node_id": st["adventure"]["node_id"], "choice_id": "open", "hero_id": "x"})
    seen_payloads.append(json.dumps(bad, ensure_ascii=False))
    visited = [st["adventure"]["node_id"]]
    for _ in range(4):  # play a few steps, checking every surface after each
        st = a.state()
        adv = st["adventure"]
        ids = [ch["id"] for ch in c.get(f"{a.base}/player-state").json()["adventure"]["choices"]]
        cid = next(p for p in PRIORITY if p in ids)
        hero = next(h for h, hs in adv["heroes"].items() if hs["hp"] > 0)
        a.ok("adv.choose", {"node_id": adv["node_id"], "choice_id": cid, "hero_id": hero},
             expected_revision=st["revision"])
        a.ok("adv.save", {"slot": 1})
        st = surfaces()
        visited.append(st["adventure"]["node_id"])
    # explicit reveal (author action), then compare what the surfaces carried with the real scenario
    assert c.post(f"/api/authoring/scenarios/{did}/reveal", json={"confirm": False}).status_code == 400
    doc = c.post(f"/api/authoring/scenarios/{did}/reveal", json={"confirm": True}).json()["doc"]
    texts = _texts(doc)
    shown = set().union(*(texts[n] for n in visited if n in texts))
    future = set().union(*(t for n, t in texts.items() if n not in visited)) - shown
    blob = "\n".join(seen_payloads)
    leaked = sorted(t for t in future if t in blob)
    assert not leaked, leaked
    assert doc["title"] not in blob
    for m in doc["maps"][1:]:  # later maps: neither their refs nor their pinned hashes were shown
        assert m["asset"] not in blob
    # restart: the draft stays revealed for the author, the campaign stays blind for players
    c.__exit__(None, None, None)
    app2 = create_app(data_dir)
    with LoopbackClient(app2) as c2:
        assert c2.get(f"/api/authoring/scenarios/{did}").status_code == 200
        st2 = c2.get(f"/api/sessions/{camp}/state").json()
        assert st2["blind"] is True and set(st2["scenes"]) <= {st2["published_scene_id"]}
