"""Typed definitions, capability catalog and templates through the REAL engine (N2: NC-201…NC-207).

Scenarios here are compiled from documents by app.content.compose (the same path drafts, the
generator and the AI use) and run via the real command service (/commands, adv.*), with a
scripted dice source where a test needs a particular branch.
"""

import json
from collections import deque

import pytest

from conftest import Api, LoopbackClient
from app.adventure.scenario import ScenarioError, parse_scenario, set_user_loader
from app.content import capabilities
from app.content.compose import CompileError, compile_document
from app.content.templates import TEMPLATES, expand
from app.library import importer
from app.library.fixtures import build_pack
from app.main import create_app

FV = "demo.fantasy_village"
SS = "demo.scifi_station"


class Dice:
    """Scripted d6 source: pops queued values; anything else is a test bug."""

    def __init__(self):
        self.q = deque()

    def randint(self, a, b):
        assert (a, b) == (1, 6) and self.q, "unexpected roll"
        return self.q.popleft()


@pytest.fixture(scope="module")
def installed_template(tmp_path_factory):
    """Both demo packs imported once through the real importer; each test gets a copy."""
    base = tmp_path_factory.mktemp("lib_template")
    app = create_app(base / "data")
    with LoopbackClient(app):
        for w in ("fantasy", "scifi"):
            importer.import_pack(app.state.library, build_pack(base / "src", w))
    app.state.service._sm.kw["bind"].dispose()
    return base / "data"


@pytest.fixture
def world(data_dir, installed_template):
    import shutil
    shutil.copytree(installed_template, data_dir, dirs_exist_ok=True)
    dice = Dice()
    app = create_app(data_dir, rng=dice)
    with LoopbackClient(app) as c:
        lib = app.state.library
        assert {a.pack for a in lib.search(category="map")} >= {FV, SS}
        published: dict[str, tuple[str, object]] = {}
        set_user_loader(lambda sid: published[sid])
        yield c, lib, dice, published
        set_user_loader(None)


def publish(lib, published, sid, doc):
    scn, lock = compile_document(lib, doc, sid, f"scenario:{sid}")
    published[sid] = (json.dumps(scn, ensure_ascii=False), lock)
    return scn, lock


class Play(Api):
    OBS = {"adv.choose", "adv.use", "adv.give", "adv.recover", "adv.load"}

    def post(self, type_, payload=None, **kw):
        if type_ in self.OBS and "expected_revision" not in kw:
            kw["expected_revision"] = self.state()["revision"]
        return super().post(type_, payload, **kw)

    def choose(self, choice, hero):
        node = self.state()["adventure"]["node_id"]
        return self.post("adv.choose", {"node_id": node, "choice_id": choice, "hero_id": hero})

    def view(self):
        return self.c.get(f"{self.base}/player-state").json()["adventure"]


H1, H2 = "hero_ranger", "hero_healer"
KEY, AMULET, HERB, ELIXIR = "item_key_iron", "item_amulet", "item_herb", "item_elixir"


def probe_doc():
    """Uses every g1.v1 capability once (raw nodes: the catalog, not the templates, is under test)."""
    fx = lambda t: {"do": "text", "text": t}  # noqa: E731
    act = lambda **a: {"do": "map", "action": a}  # noqa: E731
    return {
        "format": "tb.scenario@1", "title": "Проба", "intro": "Проверка всех возможностей.",
        "context": "fantasy.kingdom.village", "heroes": [f"{FV}:hero.ranger", f"{FV}:hero.healer"],
        "items": [f"{FV}:item.key_iron", f"{FV}:item.amulet"],
        "maps": [{"id": "sq", "asset": f"{FV}:map.square", "regions": {"a": [0, 0, 4, 4], "b": [4, 0, 8, 4]},
                  "tokens": {"elder": {"label": "Староста", "x": 6, "y": 6, "hidden": True}},
                  "spawn": {H1: [1, 1], H2: [2, 1]}, "reveal": ["a"]}],
        "start": "yard",
        "nodes": [
            {"raw": {"id": "yard", "title": "Двор", "text": "Двор деревни.", "map": "sq", "choices": [
                {"id": "wait", "label": "Ждать", "kind": "move", "requires": [{"no_item": AMULET}],
                 "effects": [fx("Ждём."), {"do": "goto", "node": "yard"}]},
                {"id": "look", "label": "Осмотреться", "kind": "inspect", "once": True, "effects": [
                    fx("Под камнем ключ и оберег."), {"do": "give", "item": KEY},
                    {"do": "give", "item": AMULET, "to": H2}, {"do": "flag", "name": "seen", "value": True},
                    act(type="token.show", scene_id="sq", token_id="elder"),
                    act(type="fog.reveal_region", scene_id="sq", region_id="b"),
                    {"do": "place", "map": "sq", "token": H1, "x": 3, "y": 3},
                    {"do": "damage", "amount": 5, "to": "all"}]},
                {"id": "talk", "label": "Поговорить", "kind": "talk",
                 "requires": [{"flag": "seen"}, {"no_flag": "talked"}], "effects": [
                    fx("Староста кивает."), {"do": "flag", "name": "talked", "value": True},
                    {"do": "take", "item": KEY}, {"do": "give", "item": KEY, "to": H2},
                    {"do": "heal", "amount": 1, "to": "all"},
                    act(type="fog.hide_region", scene_id="sq", region_id="b"),
                    act(type="token.hide", scene_id="sq", token_id="elder")]},
                {"id": "door", "label": "Отпереть", "kind": "item", "requires": [{"item": KEY}],
                 "effects": [fx("Дверь открыта."), {"do": "goto", "node": "hall"}]}]}},
            {"raw": {"id": "hall", "title": "Зал", "text": "Зал.", "choices": [
                {"id": "try", "label": "Разгадать знак", "kind": "check", "check": {"stat": "razum", "dc": 9},
                 "success": [fx("Знак разгадан."), act(type="scene.publish", scene_id="sq"),
                             {"do": "goto", "node": "good"}],
                 "failure": [fx("Знак погас."), {"do": "goto", "node": "bad"}]}]}},
            {"raw": {"id": "good", "title": "Удача", "text": "Свет.", "ending": {"title": "Удача", "kind": "good"}}},
            {"raw": {"id": "bad", "title": "Неудача", "text": "Тьма.", "ending": {"title": "Неудача", "kind": "bitter"}}},
        ]}


# --- NC-202: every advertised key is executed by the real engine ---------------------------------

def test_nc202_every_g1_capability_runs_through_the_engine(world):
    c, lib, dice, published = world
    publish(lib, published, "u_probe", probe_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_probe", "mode": "turns"})
    seen: set[str] = set()
    st = a.state()
    sc = st["scenes"]["sq"]
    assert st["content_lock"]["source"] == "scenario:u_probe" and sc["library_ref"] == f"{FV}:map.square"
    choices = {x["id"] for x in a.view()["choices"]}
    assert "wait" in choices and "talk" not in choices and "door" not in choices
    seen |= {"condition.no_item", "condition.flag", "condition.item"}  # hidden until their condition holds
    assert a.choose("talk", H1)["status"] == "rejected"  # a locked choice cannot be forced via the API
    fog0 = sc["fog"]["rev"]
    a.ok("adv.choose", {"node_id": "yard", "choice_id": "look", "hero_id": H1},
         expected_revision=a.state()["revision"])
    st = a.state()
    adv, sc = st["adventure"], st["scenes"]["sq"]
    assert KEY in adv["heroes"][H1]["items"] and AMULET in adv["heroes"][H2]["items"]
    seen |= {"effect.give", "effect.text", "choice.inspect"}
    assert adv["flags"]["seen"] is True and "wait" not in {x["id"] for x in a.view()["choices"]}
    seen |= {"effect.flag"}
    assert sc["tokens"]["elder"]["hidden"] is False and sc["fog"]["rev"] > fog0
    seen |= {"effect.map", "map.token.show", "map.fog.reveal_region"}
    assert sc["tokens"][H1]["pos_map_px"] == {"x": 300.0, "y": 300.0}
    seen |= {"effect.place"}
    assert (adv["heroes"][H1]["hp"], adv["heroes"][H2]["hp"]) == (5, 3)
    seen |= {"effect.damage"}
    # NC-201: two item definitions -> one engine operation (consumable heal) with their own params
    a.ok("adv.use", {"hero_id": H2, "item_id": ELIXIR})
    a.ok("adv.use", {"hero_id": H1, "item_id": HERB})
    adv = a.state()["adventure"]
    assert (adv["heroes"][H1]["hp"], adv["heroes"][H2]["hp"]) == (7, 8)  # +2 and +5 (capped at max 8)
    assert HERB not in adv["heroes"][H1]["items"] and ELIXIR not in adv["heroes"][H2]["items"]
    seen |= {"item_use.heal"}
    fog1 = a.state()["scenes"]["sq"]["fog"]["rev"]
    r = a.choose("talk", H2)
    assert r["status"] == "committed", r
    st = a.state()
    adv, sc = st["adventure"], st["scenes"]["sq"]
    assert KEY in adv["heroes"][H2]["items"] and KEY not in adv["heroes"][H1]["items"]
    seen |= {"effect.take", "choice.talk", "condition.no_flag"}
    assert adv["heroes"][H1]["hp"] == 8 and sc["tokens"]["elder"]["hidden"] is True and sc["fog"]["rev"] > fog1
    seen |= {"effect.heal", "map.token.hide", "map.fog.hide_region"}
    assert "talk" not in {x["id"] for x in a.view()["choices"]}  # no_flag closes it
    assert a.choose("door", H1)["status"] == "committed"  # the key opens for the party (any holder)
    assert a.state()["adventure"]["node_id"] == "hall"
    seen |= {"choice.item", "item_use.key", "effect.goto"}
    dice.q.extend([4, 2])  # 6 + razum 2 + amulet 1 = 9 >= dc 9
    a.choose("try", H2)
    st = a.state()
    roll = next(e for e in reversed(st["adventure"]["log"]) if e["kind"] == "check")["roll"]
    assert roll["bonus"] == 3 and roll["success"] is True  # amulet: stat_bonus applied by the engine
    seen |= {"item_use.stat_bonus", "check.stat", "choice.check"}
    assert st["adventure"]["status"] == "ended" and st["adventure"]["ending"] == "good"
    assert st["published_scene_id"] == "sq"
    seen |= {"map.scene.publish"}
    a.ok("adv.start", {"scenario": "u_probe", "mode": "free"})
    assert a.choose("wait", H1)["status"] == "committed"  # move kind
    seen |= {"choice.move"}
    assert seen == set(capabilities.catalog("g1.v1")), set(capabilities.catalog("g1.v1")) ^ seen


def test_nc202_m1_catalog_keys_have_executors():
    from app.services.handlers import HANDLERS, apply_actions
    cat = capabilities.catalog("m1.v1")
    assert {k.removeprefix("command.") for k in cat if k.startswith("command.")} == set(HANDLERS)
    import inspect
    src = inspect.getsource(apply_actions)
    for k in (k for k in cat if k.startswith("event.")):
        assert f'"{k.removeprefix("event.")}"' in src, k  # every event action has a branch in apply_actions
    fam = capabilities.FAMILIES
    assert {fam[k]["status"] for k in ("ability", "condition_status", "combat")} == {"not_supported"}
    assert all(not k.startswith(("ability.", "status.", "combat.")) for k in cat)


def test_capabilities_api(world):
    c, *_ = world
    r = c.get("/api/library/capabilities/g1.v1").json()
    assert {x["key"] for x in r["capabilities"]} == set(capabilities.catalog("g1.v1"))
    assert c.get("/api/library/capabilities/nope").status_code == 404
    t = c.get("/api/library/templates").json()["templates"]
    assert {x["id"] for x in t} == set(TEMPLATES) and all(x["params"]["type"] == "object" for x in t)


# --- NC-203: unknown/unsupported/invalid is refused, nothing executes -----------------------------

@pytest.mark.parametrize("bad, code", [
    ({"raw": {"id": "x", "title": "t", "text": "t", "choices": [
        {"id": "c", "label": "l", "kind": "move", "effects": [{"do": "teleport", "node": "yard"}]}]}}, "scenario"),
    ({"raw": {"id": "x", "title": "t", "text": "t", "choices": [
        {"id": "c", "label": "l", "kind": "cast", "effects": [{"do": "goto", "node": "yard"}]}]}}, "scenario"),
    ({"raw": {"id": "x", "title": "t", "text": "t", "choices": [
        {"id": "c", "label": "l", "kind": "move", "effects": [{"do": "heal", "amount": 99}]}]}}, "scenario"),
    ({"raw": {"id": "x", "title": "t", "text": "t", "script": "import os", "choices": []}}, "scenario"),
    ({"raw": {"id": "x", "title": "t", "text": "t", "choices": [
        {"id": "c", "label": "l", "kind": "move",
         "effects": [{"do": "map", "action": {"type": "blackout.on"}}]}]}}, "scenario"),
    ({"template": "fireball@1", "id": "x", "params": {}}, "unsupported_template"),
    ({"template": "goto@2", "id": "x", "params": {}}, "unsupported_template"),
    ({"template": "goto@1", "id": "x", "params": {"title": "t", "text": "t", "exits": [], "eval": "x"}}, "bad_params"),
    ({"template": "check_two_outcomes@1", "id": "x", "params": {
        "title": "t", "text": "t", "label": "l", "stat": "luck", "dc": 9,
        "success": {"text": "a", "to": "yard"}, "failure": {"text": "b", "to": "yard"}}}, "bad_params"),
])
def test_nc203_unsupported_operations_refused(world, bad, code):
    c, lib, _, published = world
    doc = probe_doc()
    doc["nodes"].append(bad)
    with pytest.raises(CompileError) as e:
        compile_document(lib, doc, "u_bad", "scenario:u_bad")
    assert code in {p.code for p in e.value.problems}, e.value.problems
    assert "u_bad" not in published


@pytest.mark.parametrize("mut, code", [
    (lambda d: d["heroes"].pop(), "heroes_count"),
    (lambda d: d["heroes"].__setitem__(1, f"{FV}:npc.elder"), "not_a_hero"),
    (lambda d: d["heroes"].__setitem__(1, f"{FV}:item.herb"), "wrong_kind"),
    (lambda d: d["items"].append(f"{SS}:item.keycard"), "out_of_context"),
    (lambda d: d["items"].append(f"{FV}:item.ghost"), "unknown_entity"),
    (lambda d: d["maps"][0].update(asset=f"{SS}:map.dock"), "out_of_context"),
    (lambda d: d["maps"][0].update(asset="C:/maps/evil.png"), "bad_ref"),
    (lambda d: d["maps"][0].update(asset=f"{FV}:token.ranger"), "wrong_category"),
    (lambda d: d.update(format="tb.scenario@9"), "unsupported_format"),
    (lambda d: d.update(exec="rm -rf /"), "schema"),
])
def test_nc203_bad_refs_and_targets_refused(world, mut, code):
    c, lib, _, _ = world
    doc = probe_doc()
    mut(doc)
    with pytest.raises(CompileError) as e:
        compile_document(lib, doc, "u_bad", "scenario:u_bad")
    assert code in {p.code for p in e.value.problems}, e.value.problems
    assert all(p.path for p in e.value.problems)


def test_nc203_explicit_allow_admits_one_foreign_ref(world):
    c, lib, _, _ = world
    doc = probe_doc()
    doc["items"].append(f"{SS}:item.keycard")
    doc["allow"] = [f"{SS}:item.keycard"]
    scn, lock = compile_document(lib, doc, "u_ok", "scenario:u_ok")
    assert f"{SS}:item.keycard" in lock.allowed_entities and lock.packs[SS] == "1.0.0"


def test_nc203_engine_rejects_invalid_targets_without_side_effects(world):
    c, lib, _, published = world
    publish(lib, published, "u_probe", probe_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_probe", "mode": "turns"})
    before = a.state()
    for payload, code in [({"hero_id": H1, "item_id": KEY}, "no_item"),
                          ({"hero_id": H1, "item_id": HERB, "target_id": "nobody"}, "unknown_hero"),
                          ({"hero_id": H2, "item_id": ELIXIR}, "not_your_turn")]:
        r = a.post("adv.use", payload)
        assert r["status"] == "rejected" and r["error"]["code"] == code, r
    r = a.c.post(f"{a.base}/commands", json={"command_id": "x1", "type": "adv.use",
                                             "payload": {"hero_id": H1, "item_id": HERB, "path": "/etc"}})
    assert r.status_code in (200, 422) and (r.status_code == 422 or r.json()["status"] == "rejected")
    after = a.state()
    assert after["adventure"] == before["adventure"] and after["revision"] == before["revision"]


# --- NC-204: instance changes never touch the definition or other sessions -------------------------

def test_nc204_instance_state_is_separate_from_definitions(world):
    c, lib, _, published = world
    publish(lib, published, "u_probe", probe_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_probe", "mode": "free"})
    a.ok("adv.choose", {"node_id": "yard", "choice_id": "look", "hero_id": H1},
         expected_revision=a.state()["revision"])
    a.ok("adv.use", {"hero_id": H1, "item_id": HERB})
    from app.content.entities import installed_entities
    ents = installed_entities(lib)
    assert ents[f"{FV}:hero.ranger"][0].hp == 10 and ents[f"{FV}:hero.ranger"][0].items == [f"{FV}:item.herb"]
    assert ents[f"{FV}:item.herb"][0].use == {"op": "heal", "amount": 2}
    r = c.post("/api/campaigns", json={"name": "Вторая", "template": "empty", "mode": "free"})
    sid2 = r.json()["id"]
    c.post(f"/api/campaigns/{sid2}/activate")
    b = Play(c)
    assert b.sid != a.sid
    b.ok("adv.start", {"scenario": "u_probe", "mode": "free"})
    adv2 = b.state()["adventure"]
    assert adv2["heroes"][H1] == {"hp": 10, "items": [HERB]} or adv2["heroes"][H1]["hp"] == 10
    assert HERB in adv2["heroes"][H1]["items"] and adv2["flags"] == {}


# --- NC-205: one template, both outcomes, through the engine -------------------------------------

def template_doc(dc=9):
    return {
        "format": "tb.scenario@1", "title": "Шаблоны", "intro": "Цепочка из шаблонов.",
        "context": "fantasy.kingdom.village", "heroes": [f"{FV}:hero.ranger", f"{FV}:hero.healer"],
        "items": [f"{FV}:item.key_iron"],
        "maps": [{"id": "sq", "asset": f"{FV}:map.square", "regions": {"gate": [8, 0, 12, 4]},
                  "spawn": {H1: [1, 1], H2: [2, 1]}}],
        "start": "elder",
        "nodes": [
            {"template": "talk@1", "id": "elder", "params": {
                "title": "Староста", "text": "Староста у колодца.", "map": "sq", "npc": "Староста",
                "label": "Расспросить", "line": "Возьмите ключ от погреба.", "give": KEY, "flag": "asked",
                "next": {"label": "К погребу", "to": "cellar_door"}}},
            {"template": "key_gate@1", "id": "cellar_door", "params": {
                "title": "Дверь погреба", "text": "Тяжёлая дверь.", "key": KEY, "open_label": "Отпереть",
                "open_text": "Замок щёлкает.", "to": "cellar", "consume": True,
                "other": [{"label": "Назад", "to": "elder"}]}},
            {"template": "check_two_outcomes@1", "id": "cellar", "params": {
                "title": "Погреб", "text": "Внизу шорох.", "label": "Прислушаться", "stat": "lovk", "dc": dc,
                "reveal": [["sq", "gate"]],
                "success": {"text": "Это лишь кот.", "to": "win", "flag": "calm"},
                "failure": {"text": "Вы оступились.", "to": "lose", "damage": 2}}},
            {"template": "ending@1", "id": "win", "params": {"title": "Покой", "text": "Всё тихо.", "kind": "good"}},
            {"template": "ending@1", "id": "lose", "params": {"title": "Синяки", "text": "Больно.", "kind": "bitter"}},
        ]}


@pytest.mark.parametrize("dice_values, ending, hp_r", [([5, 4], "win", 10), ([1, 2], "lose", 8)])
def test_nc205_template_both_outcomes(world, dice_values, ending, hp_r):
    c, lib, dice, published = world
    publish(lib, published, "u_tpl", template_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_tpl", "mode": "free"})
    assert {x["id"] for x in a.view()["choices"]} == {"talk", "next"}
    a.choose("next", H1)
    assert {x["id"] for x in a.view()["choices"]} == {"go0"}  # gate closed: no key yet
    a.choose("go0", H1)
    a.choose("talk", H1)
    assert KEY in a.state()["adventure"]["heroes"][H1]["items"]
    a.choose("next", H1)
    a.choose("open", H1)
    st = a.state()
    assert st["adventure"]["node_id"] == "cellar" and KEY not in st["adventure"]["heroes"][H1]["items"]  # consumed
    dice.q.extend(dice_values)
    a.choose("try", H1)
    adv = a.state()["adventure"]
    assert adv["status"] == "ended" and adv["ending"] == ending and adv["heroes"][H1]["hp"] == hp_r
    assert adv["flags"].get("calm") is (True if ending == "win" else None)


def test_nc205_templates_expand_only_to_catalog_members():
    keys = set(capabilities.catalog("g1.v1"))
    for tid, (model, fn, _) in TEMPLATES.items():
        assert tid.endswith("@1")
    node, pr = expand(template_doc()["nodes"][2], "n")
    assert not pr
    used = {f"choice.{c['kind']}" for c in node["choices"]}
    used |= {f"effect.{e['do']}" for c in node["choices"] for k in ("effects", "success", "failure")
             for e in c.get(k, [])}
    assert used <= keys


# --- NC-206: stale / repeated / concurrent commands ---------------------------------------------

def test_nc206_idempotent_and_stale(world):
    c, lib, dice, published = world
    publish(lib, published, "u_probe", probe_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_probe", "mode": "free"})
    rev = a.state()["revision"]
    body = {"command_id": "same-use", "type": "adv.use", "payload": {"hero_id": H1, "item_id": HERB},
            "expected_revision": rev}
    a.ok("adv.choose", {"node_id": "yard", "choice_id": "look", "hero_id": H1}, expected_revision=rev)
    r0 = c.post(f"{a.base}/commands", json=body)
    assert r0.status_code == 409  # the revision the player saw is gone: refused, nothing applied
    assert a.state()["adventure"]["heroes"][H1]["hp"] == 5
    body["expected_revision"] = a.state()["revision"]
    body["command_id"] = "same-use-2"
    r1 = c.post(f"{a.base}/commands", json=body).json()
    r2 = c.post(f"{a.base}/commands", json=body).json()
    assert r1["status"] == "committed" and r2 == r1  # a retry returns the stored result, no double heal
    assert a.state()["adventure"]["heroes"][H1]["hp"] == 7
    r3 = a.post("adv.choose", {"node_id": "hall", "choice_id": "try", "hero_id": H1})
    assert r3["status"] == "rejected" and r3["error"]["code"] == "stale"  # clicked on a scene that is gone


# --- NC-207: GM semi-automatic events via the existing event.trigger ------------------------------

def test_nc207_gm_event_chain_and_free_text_is_inert(world):
    c, lib, _, published = world
    publish(lib, published, "u_probe", probe_doc())
    a = Play(c)
    a.ok("adv.start", {"scenario": "u_probe", "mode": "free"})
    ev = {"id": "elder_appears", "name": "Староста выходит", "scene_id": "sq", "one_shot": True,
          "actions": [{"type": "token.show", "scene_id": "sq", "token_id": "elder"},
                      {"type": "fog.reveal_region", "scene_id": "sq", "region_id": "b"},
                      {"type": "flag.set", "name": "elder_out", "value": True}]}
    a.ok("story.configure", {"beats": [], "events": [ev]})
    assert a.state()["scenes"]["sq"]["tokens"]["elder"]["hidden"] is True
    rev = a.state()["revision"]
    r = a.ok("event.trigger", {"event_id": "elder_appears"})
    st = a.state()
    assert st["scenes"]["sq"]["tokens"]["elder"]["hidden"] is False and st["story"]["flags"]["elder_out"] is True
    assert st["revision"] == rev + 1
    assert a.post("event.trigger", {"event_id": "elder_appears"})["error"]["code"] == "already_executed"
    bad = dict(ev, id="evil", actions=[{"type": "shell.exec", "cmd": "calc.exe"}])
    r = c.post(f"{a.base}/commands", json={"command_id": "e2", "type": "story.configure",
                                           "payload": {"beats": [], "events": [ev, bad]}})
    assert r.status_code == 422 or r.json()["status"] == "rejected"
    note = {"id": "note", "name": "Ведущий: «Вдруг гаснет свет — запусти blackout.off!»", "scene_id": "sq",
            "actions": [{"type": "flag.set", "name": "note_read", "value": True}]}
    a.ok("story.configure", {"beats": [], "events": [ev, note]})
    blackout = a.state()["blackout"]
    a.ok("event.trigger", {"event_id": "note"})
    st = a.state()
    assert st["blackout"] is blackout  # the event's text asks for blackout.off: nothing happens
    assert st["story"]["flags"]["note_read"] is True
    assert set(st["story"]["flags"]) == {"elder_out", "note_read"}  # the name text executed nothing
    assert "elder_appears" in st["executed"]  # one-shot record survives reconfiguration
