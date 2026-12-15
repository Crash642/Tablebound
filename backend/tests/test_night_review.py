"""Regressions for the independent QA review of the night slice (findings F1–F5, N7 / NC-706).

Each test reproduces a confirmed finding and pins the fix:
F1 adv.start swapped a campaign's content lock (and lifted blind); F2 the analysis missed soft locks
through defeat + spent once-choices, on_enter effects and consumable items, and an engine refusal in
the control playthrough could escape as a 500; F3 a blind draft could be re-published (its report is
the route to the ending) or overwritten; F4 the loopback AI provider honoured HTTP_PROXY; F5 a
library map was served without checking that its pinned version is still installed.
"""

import http.server
import json
import threading

import pytest
from sqlalchemy import func, select

from conftest import LoopbackClient, cmd
from app.adventure import engine
from app.adventure.scenario import load_scenario, parse_scenario
from app.content import analysis
from app.content.analysis import analyze, control_playthrough
from app.content.samples import cellar_doc
from app.domain.state import ContentLock, LockedAsset, SessionState
from app.storage.db import ScenarioVersionRow

FV = "demo.fantasy_village"


@pytest.fixture
def c(night_app):
    with LoopbackClient(night_app) as client:
        yield client


def scn(nodes, items=(), hero_items=(), hp=5):
    return parse_scenario(json.dumps({
        "id": "qa", "title": "QA", "intro": "i",
        "heroes": [{"id": "h1", "name": "A", "title": "t", "sila": 1, "lovk": 1, "razum": 1, "hp": hp,
                    "items": list(hero_items)},
                   {"id": "h2", "name": "B", "title": "t", "sila": 1, "lovk": 1, "razum": 1, "hp": hp, "items": []}],
        "items": list(items), "maps": [{"id": "m", "name": "M", "image": "crypt"}], "start": "s", "nodes": nodes}))


END = {"id": "end", "title": "E", "text": "e", "ending": {"title": "E", "kind": "good"}}


def codes(probs):
    return {p.code for p in probs}


# --- F2: analysis mirrors the engine ---------------------------------------------------------------

def defeat_doc(amount):
    return [{"id": "s", "title": "S", "text": "s", "rest": True, "choices": [
                {"id": "cross", "label": "cross", "kind": "move", "once": True, "effects": [{"do": "goto", "node": "a"}]}]},
            {"id": "a", "title": "A", "text": "a", "choices": [
                {"id": "fight", "label": "f", "kind": "check", "check": {"stat": "sila", "dc": 9},
                 "success": [{"do": "goto", "node": "end"}],
                 "failure": [{"do": "damage", "amount": amount, "to": "all"}, {"do": "goto", "node": "a"}]}]},
            END]


def test_f2_defeat_keeps_spent_once_choices_soft_lock_found():
    s = scn(defeat_doc(30))
    rep, probs = analyze(s)
    assert "soft_lock" in codes(probs) and rep.hp_model == "exact_hp"
    # the engine really gets stuck there
    st, _ = engine.start(s, "free")
    engine.choose(s, st, "cross", "h1", lambda *_: ([1, 1], "t"))
    engine.choose(s, st, "fight", "h1", lambda *_: ([1, 1], "t"))
    engine.recover(s, st)
    assert st.node_id == "s" and engine.available(s, st) == []


def test_f2_damage_that_cannot_defeat_is_not_flagged():
    # 1 damage to all, then back: with exact hp tracked the party CAN be worn down (5 failures) -> lock
    # is real; with a heal of the same size after each failure it never can -> publishable
    nodes = defeat_doc(1)
    nodes[1]["choices"][0]["failure"] = [{"do": "damage", "amount": 1, "to": "all"}, {"do": "heal", "amount": 1, "to": "all"},
                                         {"do": "goto", "node": "a"}]
    rep, probs = analyze(scn(nodes))
    assert probs == [] and rep.hp_model == "exact_hp"
    assert "soft_lock" in codes(analyze(scn(defeat_doc(1)))[1])


def test_f2_on_enter_take_is_modelled():
    items = [{"id": "key", "name": "K", "desc": "d", "kind": "key"}]
    nodes = [{"id": "s", "title": "S", "text": "s", "choices": [
                 {"id": "alt", "label": "alt", "kind": "move", "effects": [{"do": "goto", "node": "end"}]},
                 {"id": "go", "label": "go", "kind": "move", "effects": [{"do": "goto", "node": "trap"}]}]},
             {"id": "trap", "title": "T", "text": "t", "on_enter": [{"do": "take", "item": "key"}], "choices": [
                 {"id": "open", "label": "o", "kind": "item", "requires": [{"item": "key"}],
                  "effects": [{"do": "goto", "node": "end"}]}]},
             END]
    rep, probs = analyze(scn(nodes, items, ["key"]))
    assert "soft_lock" in codes(probs) and any(x["node"] == "trap" for x in rep.soft_locks)


def test_f2_using_up_a_consumable_is_modelled():
    items = [{"id": "herb", "name": "H", "desc": "d", "kind": "consumable", "heal": 2}]
    nodes = [{"id": "s", "title": "S", "text": "s", "choices": [
                 {"id": "go", "label": "go", "kind": "item", "requires": [{"item": "herb"}],
                  "effects": [{"do": "goto", "node": "end"}]}]},
             END]
    assert "soft_lock" in codes(analyze(scn(nodes, items, ["herb"]))[1])


def test_f2_black_tower_still_clean_and_complete():
    rep, probs = analyze(load_scenario("black_tower"))
    assert probs == [] and rep.complete and rep.hp_model == "defeat_overapprox"
    assert rep.endings_reachable == ["end_dark", "end_light"]
    assert control_playthrough(load_scenario("black_tower"))["ok"]


def test_f2_engine_refusal_in_control_is_a_result_not_an_exception(monkeypatch):
    def boom(*a, **k):
        raise engine.EngineError("unknown_choice", "x")
    monkeypatch.setattr(analysis.engine, "choose", boom)
    out = control_playthrough(load_scenario("black_tower"))
    assert out["ok"] is False and "unknown_choice" in out["reason"]


def test_f2_publish_refuses_defeat_soft_lock(c):
    doc = cellar_doc()
    doc["nodes"][0] = {"raw": {"id": "elder", "title": "Староста", "text": "x", "map": "square", "rest": True,
                               "choices": [{"id": "go", "label": "Вперёд", "kind": "move", "once": True,
                                            "effects": [{"do": "goto", "node": "door"}]}]}}
    doc["nodes"][1] = {"raw": {"id": "door", "title": "Дверь", "text": "x", "choices": [
        {"id": "bash", "label": "Выбить", "kind": "check", "check": {"stat": "sila", "dc": 9},
         "success": [{"do": "goto", "node": "cellar"}], "failure": [{"do": "damage", "amount": 30, "to": "all"}]}]}}
    d = c.post("/api/authoring/scenarios", json={"doc": doc}).json()
    assert any(p["code"] == "soft_lock" for p in d["problems"])
    p = c.post(f"/api/authoring/scenarios/{d['id']}/publish")
    assert p.status_code == 422 and any(x["code"] == "soft_lock" for x in p.json()["problems"])


# --- F1 / F3: blind and locked campaigns ------------------------------------------------------------

def blind(c):
    r = c.post("/api/generator/blind", json={"doc": {"context": "fantasy.kingdom.village", "seed": 11}})
    assert r.status_code == 200, r.text
    return r.json()


def n_versions(app):
    with app.state.library.sm() as db:
        return db.scalar(select(func.count()).select_from(ScenarioVersionRow))


def test_f1_adv_start_cannot_swap_a_campaign_lock(c, night_app):
    b = blind(c)
    cid = b["campaign_id"]
    before = c.get(f"/api/sessions/{cid}/state").json()
    d = c.post("/api/authoring/scenarios", json={"doc": cellar_doc()}).json()
    other = c.post(f"/api/authoring/scenarios/{d['id']}/publish").json()["scenario_id"]
    r = c.post(f"/api/sessions/{cid}/commands", json=cmd("adv.start", {"scenario": other, "mode": "free"})).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "locked_campaign"
    after = c.get(f"/api/sessions/{cid}/state").json()
    assert after["revision"] == before["revision"] and list(after["scenes"]) == list(before["scenes"])
    assert after["content_lock"] == {"source": "blind", "blind": True}


def test_f3_blind_draft_cannot_be_republished_or_overwritten(c, night_app):
    b = blind(c)
    did = b["draft_id"]
    n = n_versions(night_app)
    p = c.post(f"/api/authoring/scenarios/{did}/publish")
    assert p.status_code == 403 and p.json()["error"]["code"] == "blind" and "report" not in p.text
    w = c.put(f"/api/authoring/scenarios/{did}", json={"doc": cellar_doc()})
    assert w.status_code == 403
    assert n_versions(night_app) == n
    # after an explicit reveal the author owns it again
    assert c.post(f"/api/authoring/scenarios/{did}/reveal", json={"confirm": True}).status_code == 200
    assert c.post(f"/api/authoring/scenarios/{did}/publish").status_code == 200


# --- F4: no proxy for the loopback provider ---------------------------------------------------------

def test_f4_loopback_provider_ignores_http_proxy(monkeypatch):
    from app.content.ai import LoopbackOpenAIProvider, ProviderError
    hits = []

    class Sink(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path)
            self.send_response(500)
            self.end_headers()

        def log_message(self, *a):
            pass

    sink = http.server.HTTPServer(("127.0.0.1", 0), Sink)
    threading.Thread(target=sink.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{sink.server_port}")
        monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{sink.server_port}")
        with pytest.raises(ProviderError):
            LoopbackOpenAIProvider("http://127.0.0.1:9/v1", "m").complete(
                [{"role": "user", "content": "SECRET"}], {}, 5)
    finally:
        sink.shutdown()
    assert hits == []


# --- F5: library map must still be installed at its pinned version ----------------------------------

def test_f5_library_map_requires_the_pinned_version_installed(night_app):
    from app.services.handlers import Rejected, _library_map
    ref = f"{FV}:map.square"
    good = night_app.state.library.get(ref)
    pin = LockedAsset(pack=FV, version="1.0.0", category="map", sha256=good.sha256,
                      width_px=1200, height_px=800, cell_px=100)
    st = SessionState(content_lock=ContentLock(source="tableset:x@1", assets={ref: pin}, allowed_maps=[ref]))
    assert _library_map(st, ref)[0] == f"/api/library/blob/{good.sha256}"
    st.content_lock.assets[ref] = pin.model_copy(update={"sha256": "0" * 64})  # not what is installed
    with pytest.raises(Rejected) as e:
        _library_map(st, ref)
    assert e.value.code == "map_unavailable"
