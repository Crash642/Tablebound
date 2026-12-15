"""Free-table sets (N3: NC-301…NC-306): draft -> validate -> publish immutable version -> start a
set-bound campaign; server-side refusal of anything outside the set; versions never drift."""

import json
import sqlite3

import pytest
from PIL import Image

from conftest import Api, LoopbackClient
from app.library import importer
from app.library.fixtures import build_pack, rehash
from app.main import create_app

FV = "demo.fantasy_village"
SS = "demo.scifi_station"

FANTASY = {"format": "tb.tableset@1", "title": "Деревня", "context": "fantasy.kingdom.village",
           "maps": [f"{FV}:map.square", f"{FV}:map.cellar"],
           "entities": [f"{FV}:npc.elder", f"{FV}:npc.wolf", f"{FV}:item.herb"], "templates": ["talk@1"]}
SCIFI = {"format": "tb.tableset@1", "title": "Станция", "context": "scifi.orbit.station",
         "maps": [f"{SS}:map.dock", f"{SS}:map.lab"], "entities": [f"{SS}:npc.ai", f"{SS}:npc.drone"]}


@pytest.fixture
def c(night_app):
    with LoopbackClient(night_app) as client:
        yield client


def mkset(c, doc):
    r = c.post("/api/tablesets", json={"doc": doc})
    assert r.status_code == 200, r.text
    return r.json()


def publish(c, set_id):
    return c.post(f"/api/tablesets/{set_id}/publish")


def start(c, set_id, version, name="Партия"):
    return c.post(f"/api/tablesets/{set_id}/start", json={"name": name, "version": version})


def play(c, sid) -> Api:
    a = Api.__new__(Api)
    a.c, a.sid, a.base = c, sid, f"/api/sessions/{sid}"
    return a


def campaigns(c):
    return {x["id"] for x in c.get("/api/campaigns").json()["campaigns"]}


# --- NC-301 --------------------------------------------------------------------------------------

def test_nc301_publish_and_start_a_real_bound_session(c):
    s = mkset(c, FANTASY)
    assert s["problems"] == []
    v = publish(c, s["id"]).json()
    assert v["version"] == 1 and v["lock"]["source"] == f"tableset:{s['id']}@1"
    assert v["lock"]["packs"] == {FV: "1.0.0"} and set(v["lock"]["allowed_maps"]) == set(FANTASY["maps"])
    r = start(c, s["id"], 1)
    assert r.status_code == 200, r.text
    a = play(c, r.json()["id"])
    st = a.state()
    assert st["content_lock"]["source"] == f"tableset:{s['id']}@1"
    (scene,) = st["scenes"].values()
    sha = v["lock"]["assets"][f"{FV}:map.square"]["sha256"]
    assert scene["library_ref"] == f"{FV}:map.square" and scene["map_url"] == f"/api/library/blob/{sha}"
    assert (scene["map_w_px"], scene["map_h_px"], scene["grid"]["map_cell_px"]) == (1200, 800, 100)
    assert c.get(scene["map_url"]).status_code == 200
    r = a.ok("token.create", {"scene_id": scene["id"], "token": {"label": "Староста", "pos_map_px": {"x": 150, "y": 150},
                                                                 "entity_ref": f"{FV}:npc.elder"}})
    tid = r["data"]["token_id"]
    assert a.state()["scenes"][scene["id"]]["tokens"][tid]["entity_ref"] == f"{FV}:npc.elder"
    a.ok("scene.create", {"name": "Погреб", "library_ref": f"{FV}:map.cellar"})
    a.ok("scene.publish", {"scene_id": scene["id"]})
    pub = c.get(f"{a.base}/public-state").json()
    assert "entity_ref" not in json.dumps(pub)  # the table never learns definition refs


# --- NC-302 --------------------------------------------------------------------------------------

@pytest.mark.parametrize("mut, code", [
    (lambda d: d["maps"].append(f"{SS}:map.dock"), "out_of_context"),
    (lambda d: d["entities"].append(f"{SS}:npc.drone"), "out_of_context"),
    (lambda d: d["maps"].append(f"{FV}:map.nowhere"), "unknown_asset"),
    (lambda d: d["maps"].append(f"{FV}:token.elder"), "wrong_category"),
    (lambda d: d["maps"].append("tb.core:fallback.map"), "fallback_only"),
    (lambda d: d["maps"].append("../../tabletop.db"), "bad_ref"),
    (lambda d: d["entities"].append(f"{FV}:hero.nobody"), "unknown_entity"),
    (lambda d: d.update(maps=[]), "empty_set"),
    (lambda d: d.update(rules="dnd5e"), "schema"),
    (lambda d: d["templates"].append("spell@1"), "unsupported_template"),
    (lambda d: d.update(allow=[f"{SS}:map.lab"]), "unused_allow"),
])
def test_nc302_invalid_set_refused_before_start_no_ghost(c, mut, code):
    doc = json.loads(json.dumps(FANTASY))
    mut(doc)
    s = mkset(c, doc)  # an incomplete draft is still saved, with its problems
    assert code in {p["code"] for p in s["problems"]}
    before = campaigns(c)
    r = publish(c, s["id"])
    assert r.status_code == 422 and code in {p["code"] for p in r.json()["problems"]}
    assert start(c, s["id"], 1).status_code == 404  # nothing was published
    assert campaigns(c) == before


def test_nc302_pinned_asset_gone_refused_without_ghost(c, night_app):
    s = mkset(c, FANTASY)
    publish(c, s["id"])
    with night_app.state.library.sm() as db:  # simulate an index that lost the pinned version
        db.execute(__import__("sqlalchemy").text("DELETE FROM library_assets WHERE asset_id='map.square'"))
        db.commit()
    before = campaigns(c)
    r = start(c, s["id"], 1)
    assert r.status_code == 422 and r.json()["problems"][0]["code"] == "pinned_missing"
    assert campaigns(c) == before


# --- NC-303 --------------------------------------------------------------------------------------

def test_nc303_direct_api_cannot_mix_in_other_content(c):
    s = mkset(c, FANTASY)
    publish(c, s["id"])
    a = play(c, start(c, s["id"], 1).json()["id"])
    st0 = a.state()
    scene_id = next(iter(st0["scenes"]))
    tries = [
        ("scene.create", {"name": "x", "library_ref": f"{SS}:map.dock"}),  # other world
        ("scene.create", {"name": "x", "library_ref": f"{FV}:map.forest"}),  # same world, not in the set
        ("scene.create", {"name": "x", "demo": "crypt"}),  # built-in demo map
        ("scene.create", {"name": "x", "asset_id": "0" * 64}),  # an uploaded file
        ("token.create", {"scene_id": scene_id, "token": {"pos_map_px": {"x": 1, "y": 1},
                                                          "entity_ref": f"{SS}:npc.drone"}}),
        ("token.create", {"scene_id": scene_id, "token": {"pos_map_px": {"x": 1, "y": 1},
                                                          "entity_ref": f"{FV}:item.elixir"}}),
        ("adv.start", {"scenario": "black_tower", "mode": "free"}),
    ]
    for type_, payload in tries:
        r = a.post(type_, payload)
        assert r["status"] == "rejected" and r["error"]["code"] == "not_in_set", (type_, payload, r)
    st1 = a.state()
    assert st1["revision"] == st0["revision"] and st1["scenes"] == st0["scenes"]
    plain = a.ok("token.create", {"scene_id": scene_id, "token": {"label": "Метка", "pos_map_px": {"x": 5, "y": 5}}})
    assert plain["status"] == "committed"  # a plain marker is not library content


# --- NC-304 --------------------------------------------------------------------------------------

def test_nc304_explicit_exception_is_local_to_one_set_version(c):
    doc = json.loads(json.dumps(FANTASY))
    doc["maps"].append(f"{SS}:map.lab")
    doc["allow"] = [f"{SS}:map.lab"]
    s = mkset(c, doc)
    assert s["problems"] == []
    v = publish(c, s["id"]).json()
    assert v["lock"]["packs"] == {FV: "1.0.0", SS: "1.0.0"} and f"{SS}:map.lab" in v["lock"]["allowed_maps"]
    a = play(c, start(c, s["id"], 1).json()["id"])
    assert a.ok("scene.create", {"name": "Лаборатория", "library_ref": f"{SS}:map.lab"})["status"] == "committed"
    assert a.post("scene.create", {"name": "Док", "library_ref": f"{SS}:map.dock"})["error"]["code"] == "not_in_set"
    other = mkset(c, dict(FANTASY, maps=FANTASY["maps"] + [f"{SS}:map.lab"]))  # no allow in this set
    assert "out_of_context" in {p["code"] for p in other["problems"]}
    b = play(c, start(c, mkset_published(c, FANTASY), 1).json()["id"])
    assert b.post("scene.create", {"name": "Лаб", "library_ref": f"{SS}:map.lab"})["error"]["code"] == "not_in_set"


def mkset_published(c, doc):
    s = mkset(c, doc)
    assert publish(c, s["id"]).status_code == 200
    return s["id"]


# --- NC-305 --------------------------------------------------------------------------------------

def _red_square(m, root):
    p = root / m["assets"][0]["file"]
    Image.new("RGB", (1200, 800), (200, 10, 10)).save(p, format="PNG")
    rehash(m, root, m["assets"][0]["id"])


def test_nc305_runtime_changes_and_new_versions_do_not_drift(c, night_app, data_dir, tmp_path):
    sid_set = mkset_published(c, FANTASY)
    a = play(c, start(c, sid_set, 1, "Старая партия").json()["id"])
    scene_id = next(iter(a.state()["scenes"]))
    old_sha = a.state()["scenes"][scene_id]["map_url"].rsplit("/", 1)[1]
    tid = a.ok("token.create", {"scene_id": scene_id, "token": {"label": "Волк", "pos_map_px": {"x": 50, "y": 50},
                                                                "entity_ref": f"{FV}:npc.wolf"}})["data"]["token_id"]
    a.ok("token.update", {"scene_id": scene_id, "token_id": tid, "patch": {"pos_map_px": {"x": 450, "y": 250}}})
    save = a.ok("save.write", {"kind": "manual", "slot": 1, "label": "до обновления"})["data"]["save"]
    # the source changes: a new pack version with another square map, and a new set version
    importer.import_pack(night_app.state.library,
                         build_pack(tmp_path / "v11", "fantasy", version="1.1.0", mutate=_red_square))
    doc2 = dict(FANTASY, maps=FANTASY["maps"] + [f"{FV}:map.forest"])
    assert c.put(f"/api/tablesets/{sid_set}", json={"doc": doc2}).json()["problems"] == []
    v2 = publish(c, sid_set).json()
    assert v2["version"] == 2 and v2["lock"]["packs"] == {FV: "1.1.0"}
    assert v2["lock"]["assets"][f"{FV}:map.square"]["sha256"] != old_sha
    st = a.state()  # the running campaign is untouched
    assert st["content_lock"]["source"] == f"tableset:{sid_set}@1" and st["content_lock"]["packs"] == {FV: "1.0.0"}
    assert st["scenes"][scene_id]["map_url"].endswith(old_sha)
    assert a.post("scene.create", {"name": "Лес", "library_ref": f"{FV}:map.forest"})["error"]["code"] == "not_in_set"
    assert c.delete(f"/api/library/packs/{FV}/1.0.0").status_code == 409  # pinned by the campaign and set v1
    b = play(c, start(c, sid_set, 2, "Новая партия").json()["id"])
    assert b.ok("scene.create", {"name": "Лес", "library_ref": f"{FV}:map.forest"})["status"] == "committed"
    new_scene = next(x for x in b.state()["scenes"].values() if x["library_ref"] == f"{FV}:map.square")
    assert not new_scene["map_url"].endswith(old_sha)
    # the token definition in the pack did not change because of play
    from app.content.entities import installed_entities
    assert installed_entities(night_app.state.library)[f"{FV}:npc.wolf"][0].role == "enemy"
    old_id = a.sid
    # restart the backend on the same data dir, then continue and load
    c.__exit__(None, None, None)
    app2 = create_app(data_dir)
    with LoopbackClient(app2) as c2:
        a2 = play(c2, old_id)
        st = a2.state()
        assert st["content_lock"]["packs"] == {FV: "1.0.0"} and st["scenes"][scene_id]["tokens"][tid]["pos_map_px"] == \
               {"x": 450.0, "y": 250.0}
        assert c2.get(st["scenes"][scene_id]["map_url"]).status_code == 200  # 1.0.0 file still served
        a2.ok("token.update", {"scene_id": scene_id, "token_id": tid, "patch": {"pos_map_px": {"x": 10, "y": 10}}})
        a2.ok("save.load", {"save_id": save["id"]}, expected_revision=a2.state()["revision"])
        st = a2.state()
        assert st["scenes"][scene_id]["tokens"][tid]["pos_map_px"] == {"x": 450.0, "y": 250.0}
        assert st["content_lock"]["source"] == f"tableset:{sid_set}@1"
        sets = c2.get("/api/tablesets").json()["sets"]
        assert next(x for x in sets if x["id"] == sid_set)["versions"] == [1, 2]


# --- NC-306 --------------------------------------------------------------------------------------

def test_nc306_g0_invariants_and_plain_campaigns_unchanged(c):
    active = c.get("/api/active").json()["session_id"]
    sid_set = mkset_published(c, FANTASY)
    new = start(c, sid_set, 1).json()["id"]
    assert c.get("/api/active").json()["session_id"] == active  # starting a set campaign does not switch
    a = play(c, new)
    st = a.state()
    assert st["blackout"] is True  # a fresh campaign is dark until the user lifts it explicitly
    scene_id = next(iter(st["scenes"]))
    save = a.ok("save.write", {"kind": "manual", "slot": 2})["data"]["save"]
    a.ok("blackout.set", {"on": False})
    rev_before = a.state()["scenes"][scene_id]["fog"]["rev"]
    a.ok("save.load", {"save_id": save["id"]}, expected_revision=a.state()["revision"])
    st = a.state()
    assert st["blackout"] is False  # a load never changes blackout (KEEP_ON_LOAD)
    assert st["scenes"][scene_id]["fog"]["rev"] > rev_before  # fog revisions only grow
    other = play(c, active)
    r = other.post("save.load", {"save_id": save["id"]}, expected_revision=other.state()["revision"])
    assert r["status"] == "rejected" and r["error"]["code"] == "unknown_save"  # never another campaign's save
    # ordinary M1 campaign: no lock, demo maps and uploads work exactly as before
    assert other.state().get("content_lock") is None
    assert other.ok("scene.create", {"name": "Демо", "demo": "crypt"})["status"] == "committed"
    r = other.post("token.create", {"scene_id": other.state()["working_scene_id"],
                                    "token": {"pos_map_px": {"x": 1, "y": 1}, "entity_ref": f"{FV}:npc.elder"}})
    assert r["error"]["code"] == "not_in_set"  # entity refs exist only in set-bound campaigns
