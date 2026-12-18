"""/api/v2 extra endpoints (app/api/v2_extra.py): autobalance, library validate (dry run), optional modules,
editor test from the current draft (hidden version), catalog completion results, Russian issue texts."""

import json
import socket
import uuid

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.v2 import build_router as build_v2
from app.api.v2_extra import build_router, detect_modules
from app.services.lan import mark_lan
from app.store.campaigns import TEST_VERSION_PREFIX, Campaigns
from app.store.db import CampaignVersionRow, DefinitionRow
from app.store.playthroughs import Playthroughs

from .helpers import enemy, fake_init, fake_reducer, item

RU = {"accept-language": "ru-RU,ru;q=0.9"}


class P:
    def __init__(self, role, device_id=None):
        self.role, self.device_id = role, device_id


def resolver(request: Request):
    role = request.headers.get("x-role", "gm")
    return None if role == "none" else P(role, request.headers.get("x-device"))


def fake_viewer(state, version, aud):
    return state if aud.kind == "gm" else {"audience": aud.kind}


@pytest.fixture
def plays(published):
    return Playthroughs(published, reducer=fake_reducer, initializer=fake_init, viewer=fake_viewer)


@pytest.fixture
def c(published, plays):
    a = FastAPI()
    a.include_router(build_v2(published, resolver, playthroughs=plays))
    a.include_router(build_router(published, resolver, playthroughs=plays, env={}))
    return TestClient(a)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def weapon(id_="weapon.test", name="Тестовый меч", damage=4, accuracy=0, **kw):
    d = {"id": id_, "kind": "weapon", "name": name, "category": "melee",
         "attack": {"name": "Удар", "stat": "strength", "range": 1, "damage": damage, "accuracy": accuracy}}
    d.update(kw)
    return d


# ---------------------------------------------------------------- access

def test_access_rules(c):
    for path, body in (("/api/v2/autobalance", {"kind": "weapon", "request": {}}),
                       ("/api/v2/library/validate", {"definition": item("item.z", "Z")}),
                       ("/api/v2/playthroughs/test-from-draft", {"campaign_id": "camp.one"})):
        assert c.post(path, json=body, headers={"x-role": "none"}).status_code == 401
        assert c.post(path, json=body, headers={"x-role": "player", "x-device": "d1"}).status_code == 403
    assert c.get("/api/v2/modules", headers={"x-role": "player"}).status_code == 403


def test_lan_forbidden(published, plays):
    a = FastAPI()
    a.include_router(build_router(published, resolver, playthroughs=plays, env={}))
    r = TestClient(mark_lan(a)).get("/api/v2/modules")
    assert r.status_code == 403 and r.json()["error"]["code"] == "lan_forbidden"


# ---------------------------------------------------------------- autobalance

def test_autobalance_propose_and_refuse(c):
    r = c.post("/api/v2/autobalance", json={"kind": "weapon", "request": {"category": "melee"}})
    b = r.json()
    assert r.status_code == 200 and b["ok"] and b["mode"] == "propose"
    assert b["proposal"]["attack"]["damage"] == 4 and b["explanations"] and b["version"].startswith("autobalance-")
    r = c.post("/api/v2/autobalance", headers=RU,
               json={"kind": "weapon", "request": {"properties": {"damage": 2}, "counterweights": ["ugly"]}})
    b = r.json()
    assert b["ok"] is False and b["refusal"] == "fake_counterweight" and "«ugly»" in b["refusal_text"]
    r = c.post("/api/v2/autobalance", json={"kind": "enemy", "request": {"role": "brute", "difficulty": "hard"}})
    assert r.json()["ok"] and r.json()["threat"] > 1
    assert c.post("/api/v2/autobalance", json={"kind": "x", "request": {}, "ruleset": "nope"}).status_code == 422


def test_autobalance_evaluate_definition(c):
    # the frontend posts the draft definition itself
    r = c.post("/api/v2/autobalance", json=weapon(damage=12, accuracy=4), headers=RU)
    b = r.json()
    assert b["mode"] == "evaluate" and b["ok"] is False and b["refusal"] == "too_strong"
    assert b["issues"][0]["code"] == "too_strong" and b["issues"][0]["text"] and b["issues"][0]["message"]
    r = c.post("/api/v2/autobalance", json={"definition": weapon()})
    assert r.json()["ok"] and r.json()["verdict"] in ("ok", "weak") and "text" not in json.dumps(r.json()["issues"])
    r = c.post("/api/v2/autobalance", json={"definition": {"id": "x", "kind": "weapon"}})
    assert r.json()["verdict"] == "refused" and r.json()["issues"][0]["code"] == "schema_invalid"


# ---------------------------------------------------------------- library validate

def count_defs(store):
    with store.sm() as db:
        return db.scalar(select(func.count()).select_from(DefinitionRow))


def test_library_validate_dry_run(c, published):
    before = count_defs(published)
    r = c.post("/api/v2/library/validate", json={"definition": weapon()})
    b = r.json()
    assert r.status_code == 200 and b["ok"] and b["mode"] == "create" and b["written"] is False
    assert b["assessment"]["kind"] == "weapon" and b["definition"]["id"] == "weapon.test"
    # bare definition body (frontend shape), name collision with an existing entry (normalized)
    b = c.post("/api/v2/library/validate", json=item("item.other", "ржавый  КЛЮЧ"), headers=RU).json()
    assert not b["ok"] and [i["code"] for i in b["issues"]] == ["name_taken"]
    assert b["issues"][0]["params"]["existing"]["id"] == "item.key" and "занято" in b["issues"][0]["text"]
    # missing reference + unknown status
    d = enemy("enemy.x", "Новый враг", loot_group="group.nope", status="needs_mechanic")
    codes = {i["code"]: i for i in c.post("/api/v2/library/validate", json={"definition": d}).json()["issues"]}
    assert codes["ref_missing"]["params"]["ref"] == "group.nope" and codes["ref_missing"]["level"] == "error"
    assert "status_not_supported" in codes
    # update of an existing id: a new version, same name allowed
    b = c.post("/api/v2/library/validate", json={"definition": item("item.key", "Ржавый ключ")}).json()
    assert b["ok"] and b["mode"] == "update" and b["issues"][0]["code"] == "new_version"
    b = c.post("/api/v2/library/validate", json={"definition": weapon(id_="item.key", name="Другое")}).json()
    assert "id_kind_conflict" in [i["code"] for i in b["issues"]]
    # schema error with a field
    b = c.post("/api/v2/library/validate", json={"definition": {"id": "weapon.y", "kind": "weapon", "name": "Y"}}).json()
    assert not b["ok"] and b["issues"][0]["code"] == "schema_invalid" and b["issues"][0]["params"]["field"]
    assert count_defs(published) == before


# ---------------------------------------------------------------- modules

def test_modules_not_installed(c):
    b = c.get("/api/v2/modules").json()
    mods = {m["id"]: m for m in b["modules"]}
    assert set(mods) == {"llm", "silero", "qwen_voice"}
    assert all(m["status"] == "not_installed" and m["available"] is False and m["need"] for m in mods.values())
    assert b["core"]["status"] == "installed"
    assert b["hardware"]["cpu_logical"] and "memory" in b["hardware"] and b["hardware"]["limits"]["hard_caps"] is False


def test_modules_detection(tmp_path):
    port = free_port()
    m = {x["id"]: x for x in detect_modules(tmp_path, {"TABLEBOUND_AI_URL": f"http://127.0.0.1:{port}/v1",
                                                       "TABLEBOUND_AI_MODEL": "m"}, timeout=0.5)}
    assert m["llm"]["status"] == "unavailable" and m["llm"]["reason"] == "runtime_not_responding"
    m = {x["id"]: x for x in detect_modules(tmp_path, {"TABLEBOUND_AI_URL": "http://example.org/v1",
                                                       "TABLEBOUND_AI_MODEL": "m"})}
    assert m["llm"]["status"] == "unavailable" and m["llm"]["reason"] == "not_loopback"
    m = {x["id"]: x for x in detect_modules(tmp_path, {"TABLEBOUND_AI_URL": f"http://127.0.0.1:{port}/v1",
                                                       "TABLEBOUND_AI_MODEL": "m"}, probe=False)}
    assert m["llm"]["status"] == "installed" and m["llm"]["available"] is None
    # a Silero folder with model files: never loaded; status depends on whether torch exists in this interpreter
    d = tmp_path / "modules" / "silero"
    d.mkdir(parents=True)
    m = {x["id"]: x for x in detect_modules(tmp_path, {})}
    assert m["silero"]["status"] == "not_installed" and m["silero"]["reason"] == "model_files_missing"
    (d / "v4_ru.pt").write_bytes(b"0" * 1024)
    s = {x["id"]: x for x in detect_modules(tmp_path, {})}["silero"]
    import importlib.util
    if importlib.util.find_spec("torch") is None:
        assert s["status"] == "unavailable" and s["reason"] == "runtime_missing" and "torch" in s["need"]
    else:
        assert s["status"] == "installed" and s["available"] is False and s["reason"] == "playback_not_integrated"
    q = tmp_path / "qv"
    q.mkdir()
    (q / "model.safetensors").write_bytes(b"0")
    assert {x["id"]: x for x in detect_modules(tmp_path, {"TABLEBOUND_QWEN_VOICE_DIR": str(q)})}["qwen_voice"]["installed"]


# ---------------------------------------------------------------- editor test from the draft

def test_test_from_draft_hidden(c, published):
    versions_before = c.get("/api/v2/campaigns/camp.one/versions").json()
    r = c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.one"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["test"] is True and b["hidden"] is True and b["campaign_id"] == TEST_VERSION_PREFIX + "camp.one"
    assert b["draft_campaign_id"] == "camp.one" and b["state"]["test"] is True
    # never listed: catalog, versions, playthrough list, saves
    cat = c.get("/api/v2/catalog").json()
    assert [x["campaign_id"] for x in cat] == ["camp.one"]
    assert c.get("/api/v2/campaigns/camp.one/versions").json() == versions_before
    assert b["id"] not in [p["id"] for p in c.get("/api/v2/playthroughs").json()]
    r = c.post(f"/api/v2/playthroughs/{b['id']}/save-and-finish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "test_not_saved"
    assert c.get("/api/v2/saves").json() == []
    # Q21 (one editor-test path): leaving the test removes its hidden version at once (it used to linger until the
    # next test); a running test's version is never pruned by another test
    def hidden():
        with published.sm() as db:
            return db.scalars(select(CampaignVersionRow.version)
                              .where(CampaignVersionRow.campaign_id == TEST_VERSION_PREFIX + "camp.one")).all()
    assert hidden() == [b["test_version"]]
    c.delete(f"/api/v2/playthroughs/{b['id']}")
    assert hidden() == []
    b2 = c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.one", "scene": "s1"}).json()
    b3 = c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.one"}).json()
    assert sorted(hidden()) == sorted([b2["test_version"], b3["test_version"]]) and b2["test_version"] != b3["test_version"]


def test_test_from_draft_heroes_and_errors(c):
    # Q21: a start the engine refuses no longer leaves a half-made test behind (it used to answer 201 with a
    # rejected start): the refusal is returned and the test with its hidden version is discarded
    r = c.post("/api/v2/playthroughs/test-from-draft",
               json={"campaign_id": "camp.one", "heroes": [{"name": "Аня", "class_id": "class.ranger"}]})
    assert r.status_code in (201, 422)
    if r.status_code == 201:
        assert r.json()["start"]["status"] == "committed"
    else:
        assert r.json()["error"]["code"] and c.get("/api/v2/playthroughs", params={"include_test": True}).json() == []
    r = c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.one", "scene": "nope"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "scene_not_found"
    assert c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.none"}).status_code == 404


def test_test_from_draft_refused(c, publish_module):
    from app.game.world import Issue

    class Refused(Exception):
        def __init__(self):
            super().__init__("refused")
            self.issues = [Issue(level="error", code="start_scene_missing", message="no start scene"),
                           Issue(level="warning", code="no_entry_point", message="x")]

    def refuse(*a, **k):
        raise Refused()

    publish_module.publish_campaign = refuse
    r = c.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.one"}, headers=RU)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "test_refused" and [i["code"] for i in err["params"]["issues"]] == ["start_scene_missing"]
    assert err["params"]["issues"][0]["text"] == "Нет стартовой сцены"
    assert c.get("/api/v2/playthroughs", params={"include_test": True}).json() == []


# ---------------------------------------------------------------- catalog results

def test_catalog_results(c, published, plays):
    card = c.get("/api/v2/catalog").json()[0]
    assert card["result"] == "not_started" and card["results"] == {"victory": 0, "defeat": 0, "neutral": 0, "never_finished": 0}
    p1 = plays.create("camp.one", 1, "gm")["id"]
    assert c.get("/api/v2/catalog").json()[0]["result"] == "never_finished"
    from app.store.playthroughs import Actor, PlayCommand
    plays.apply(p1, PlayCommand(command_id=uuid.uuid4().hex, type="win", expected_revision=0), Actor("gm"))
    card = c.get("/api/v2/catalog").json()[0]
    assert card["result"] == "victory" and card["completion"] == "completed"
    assert card["results"] == {"victory": 1, "defeat": 0, "neutral": 0, "never_finished": 0}
    plays.create("camp.one", 1, "gm", test=True)                         # tests never count
    assert c.get("/api/v2/catalog").json()[0]["results"]["never_finished"] == 0
    assert Campaigns(published).launch_catalog()[0]["result"] == "victory"


def test_test_from_draft_real_engine(store):
    """Real publish + real engine: the draft (never published) becomes a hidden test version and starts."""
    pytest.importorskip("app.game.engine")
    factory = pytest.importorskip("game.factory")
    from app.store.library import Library
    from app.store.maps import Maps

    lib = Library(store)
    for d in factory.base_defs().values():
        lib.create(d)
    Maps(store).create({"id": "map.hall", "name": "Hall", "grid": {"cols": 10, "rows": 6, "cell_px": 64},
                        "blocked": factory.MASK,
                        "points": [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 2}},
                                   {"id": "out", "kind": "exit", "cell": {"x": 9, "y": 2}}]})
    Campaigns(store).create({"id": "camp.real", "name": "Real", "start_scene": "s1", "start_point": "in",
                             "scenes": [{"id": "s1", "map_id": "map.hall", "map_version": 1, "name": "Hall",
                                         "role": "start", "outcome": "victory"}],
                             "party": {"min_heroes": 1, "max_heroes": 4, "allowed_classes": ["cls.fighter"]}})
    a = FastAPI()
    a.include_router(build_v2(store, resolver))
    a.include_router(build_router(store, resolver, env={}))
    cl = TestClient(a)
    r = cl.post("/api/v2/playthroughs/test-from-draft", json={"campaign_id": "camp.real", "heroes": [factory.hero("ann")]})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["start"]["status"] == "committed" and b["state"]["mode"] == "test" and b["state"]["started"]
    assert cl.get("/api/v2/campaigns/camp.real/versions").json() == []      # the draft stays unpublished
    assert cl.get("/api/v2/catalog").json() == []


def test_the_campaign_check_speaks_russian_when_asked():
    """Workshop «Проверка»: the campaign check gave English lines in the Russian UI (found in the Workshop-only run)."""
    import re

    from app.game import issue_texts, validate as validate_mod
    src = open(validate_mod.__file__, encoding="utf-8").read()
    codes = set(re.findall(r'sink\.add\(\s*(?:"[a-z]+"|[^,]+?),\s*"([a-z_]+)"', src, re.S))
    assert codes and not sorted(codes - set(issue_texts.RU))   # every validator code has a Russian text


def test_the_campaign_check_endpoint_adds_russian_texts(c):
    ru = c.post("/api/v2/campaigns/camp.one/validate", headers=RU).json()
    assert ru["issues"] and all(re_cyr(i["text"]) for i in ru["issues"])
    en = c.post("/api/v2/campaigns/camp.one/validate").json()
    assert [i["code"] for i in en["issues"]] == [i["code"] for i in ru["issues"]]
    assert all("text" not in i for i in en["issues"])


def re_cyr(s: str) -> bool:
    return any("а" <= ch.lower() <= "я" for ch in s)
