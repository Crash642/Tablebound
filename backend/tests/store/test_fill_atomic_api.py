"""Atomic random fill through /api/v2 (audit D4-S05): ``maps/fill`` and ``campaigns/{cid}/scenes/{sid}/fill``.

A refusal returns the map / draft exactly as it was sent (earlier generated objects included), explains itself and
offers a reroll seed when one exists; ``allow_partial`` is the explicit «place what fits»; ``keep_generated`` adds
to the earlier generated layer instead of replacing it."""

import copy

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.api.v2 import build_router
from app.store.playthroughs import Playthroughs

from .helpers import a_campaign, fake_init, fake_reducer

FIELDS = {"ok", "map", "placed", "problems", "requested", "placeable", "reroll_seed"}


class P:
    def __init__(self, role):
        self.role, self.device_id = role, None


def resolver(request: Request):
    return P("gm")


@pytest.fixture
def c(published):
    a = FastAPI()
    a.include_router(build_router(published, resolver, playthroughs=Playthroughs(
        published, reducer=fake_reducer, initializer=fake_init, viewer=lambda s, v, aud: s)))
    cl = TestClient(a)
    for d in ({"id": "obj.peg", "kind": "world_object", "name": "Колышек", "subtype": "key", "portable": True},
              {"id": "obj.pin", "kind": "world_object", "name": "Шпилька", "subtype": "key", "portable": True},
              {"id": "group.pegs", "kind": "group", "name": "Колышки", "purpose": "fill", "members": ["obj.peg", "obj.pin"]},
              {"id": "group.pins", "kind": "group", "name": "Шпильки", "purpose": "fill", "members": ["obj.pin"]}):
        assert cl.post("/api/v2/library/definitions", json={"definition": d}).status_code == 201
    assert cl.post("/api/v2/maps", json={"map": big_map()}).status_code == 201
    return cl


def big_map(objects=None, regions=None) -> dict:
    return {"id": "map.big", "name": "Склад", "grid": {"cols": 12, "rows": 8, "cell_px": 64}, "blocked": ["." * 12] * 8,
            "points": [{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}},
                       {"id": "out", "kind": "exit", "cell": {"x": 11, "y": 7}}],
            "regions": regions or [{"id": "nook", "purpose": "placement", "rects": [{"x": 6, "y": 5, "w": 1, "h": 1}]},
                                   {"id": "za", "purpose": "placement", "rects": [{"x": 1, "y": 6, "w": 3, "h": 1}]},
                                   {"id": "zb", "purpose": "placement", "rects": [{"x": 1, "y": 6, "w": 2, "h": 1}]}],
            "objects": objects or []}


EARLIER = [{"id": "gen-pegs", "ref": "obj.peg", "cell": {"x": 4, "y": 4}},                       # unpinned generated
           {"id": "gen-pegs-2", "ref": "obj.pin", "cell": {"x": 5, "y": 2}, "pinned": True}]   # pinned generated


# ---------------------------------------------------------------- maps/fill

def test_map_fill_success_contains_the_objects_and_the_full_contract(c):
    r = c.post("/api/v2/maps/fill", json={"map": big_map(EARLIER), "seed": 4,
                                          "requests": [{"group": "group.pegs", "count": 4}]}).json()
    assert FIELDS <= set(r) and r["ok"] and r["problems"] == [] and r["reroll_seed"] is None
    assert (r["requested"], r["placeable"], len(r["placed"])) == (4, 4, 4)
    ids = [o["id"] for o in r["map"]["objects"]]
    assert set(r["placed"]) <= set(ids) and "gen-pegs-2" in ids
    assert len(ids) == len(set(ids)) == 5                                    # the unpinned earlier one was replaced
    assert {"x": 4, "y": 4} not in [o["cell"] for o in r["map"]["objects"] if o["id"] not in r["placed"]]


def test_map_fill_refusal_returns_the_sent_map_unchanged(c):
    sent = big_map(EARLIER)
    keep = copy.deepcopy(sent)
    r = c.post("/api/v2/maps/fill", json={"map": sent, "seed": 4,
                                          "requests": [{"group": "group.pegs", "count": 3, "region": "nook"}]}).json()
    assert not r["ok"] and r["placed"] == [] and r["map"] == keep          # earlier generated objects survive
    assert (r["requested"], r["placeable"], r["reroll_seed"]) == (3, 1, None)
    assert r["problems"][-1]["code"] == "not_applied" and "Ничего не изменено" in r["problems"][-1]["message"]
    # the explicit «place what fits»
    p = c.post("/api/v2/maps/fill", json={"map": sent, "seed": 4, "allow_partial": True,
                                          "requests": [{"group": "group.pegs", "count": 3, "region": "nook"}]}).json()
    assert not p["ok"] and len(p["placed"]) == 1 and p["problems"] and p["map"] != keep


def test_map_fill_keep_generated_adds_more(c):
    first = c.post("/api/v2/maps/fill", json={"map": big_map(EARLIER), "seed": 2,
                                              "requests": [{"group": "group.pegs", "count": 2}]}).json()
    more = c.post("/api/v2/maps/fill", json={"map": first["map"], "seed": 2, "keep_generated": True,
                                             "requests": [{"group": "group.pins", "count": 2}]}).json()
    assert more["ok"] and len(more["placed"]) == 2
    ids = [o["id"] for o in more["map"]["objects"]]
    assert set(first["placed"]) <= set(ids) and len(ids) == len(set(ids)) == 5


def test_map_fill_reroll_seed_really_succeeds_and_same_seed_reproduces(c):
    reqs = [{"group": "group.pegs", "count": 2, "region": "za"}, {"group": "group.pins", "count": 1, "region": "zb"}]
    body = {"map": big_map(), "requests": reqs}
    refused = None
    for s in range(1, 120):
        r = c.post("/api/v2/maps/fill", json=dict(body, seed=s)).json()
        if not r["ok"]:
            refused, seed = r, s
            break
    assert refused is not None and refused["map"] == big_map() and refused["placeable"] == 2
    assert refused["reroll_seed"] is not None and seed < refused["reroll_seed"] <= seed + 30
    ok = c.post("/api/v2/maps/fill", json=dict(body, seed=refused["reroll_seed"])).json()
    assert ok["ok"] and len(ok["placed"]) == 3
    assert ok == c.post("/api/v2/maps/fill", json=dict(body, seed=refused["reroll_seed"])).json()


def test_map_fill_clear_only_is_unchanged_behaviour(c):
    r = c.post("/api/v2/maps/fill", json={"map": big_map(EARLIER), "clear_only": True}).json()
    assert r["ok"] and [o["id"] for o in r["map"]["objects"]] == ["gen-pegs-2"]


# ---------------------------------------------------------------- scene fill

def draft(placements=None) -> dict:
    d = a_campaign(map_id="map.big", placements=placements or [])
    return d


SCENE_FIELDS = {"campaign", "issues", "log", "changed", "ok", "placed", "requested", "placeable", "reroll_seed"}


def _scene(out: dict) -> dict:
    return next(s for s in out["campaign"]["scenes"] if s["id"] == "s1")


def test_scene_fill_success_contains_the_objects(c):
    sent = draft(EARLIER)
    r = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
               json={"campaign": sent, "seed": 5, "requests": [{"group": "group.pegs", "count": 3}]}).json()
    assert SCENE_FIELDS <= set(r) and r["ok"], r["issues"]
    assert (r["requested"], r["placeable"], len(r["placed"])) == (3, 3, 3) and r["reroll_seed"] is None
    ids = [p["id"] for p in _scene(r)["placements"]]
    assert set(r["placed"]) <= set(ids) and "gen-pegs-2" in ids and "gen-pegs" not in ids and len(ids) == 4


def test_scene_fill_refusal_returns_the_sent_draft_unchanged(c):
    sent = draft(EARLIER)
    keep = copy.deepcopy(sent)
    r = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill", headers={"accept-language": "ru"},
               json={"campaign": sent, "seed": 5, "requests": [{"group": "group.pegs", "count": 3, "region": "nook"}]})
    out = r.json()
    assert r.status_code == 200 and not out["ok"] and out["campaign"] == keep and out["placed"] == []
    assert (out["requested"], out["placeable"]) == (3, 1) and out["reroll_seed"] is None
    note = next(i for i in out["issues"] if i["code"] == "fill_not_applied")
    assert "Ничего не изменено" in note["text"] and note["scene"] == "s1"
    assert any(i["code"] == "placement_refused" and i.get("text") for i in out["issues"])
    p = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
               json={"campaign": sent, "seed": 5, "allow_partial": True,
                     "requests": [{"group": "group.pegs", "count": 3, "region": "nook"}]}).json()
    assert not p["ok"] and len(p["placed"]) == 1 and set(p["placed"]) <= {x["id"] for x in _scene(p)["placements"]}


def test_scene_fill_keep_generated_and_reroll(c):
    first = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
                   json={"campaign": draft(), "seed": 1, "requests": [{"group": "group.pegs", "count": 2}]}).json()
    assert first["ok"]
    more = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
                  json={"campaign": first["campaign"], "seed": 1, "keep_generated": True,
                        "requests": [{"group": "group.pins", "count": 1}]}).json()
    ids = [p["id"] for p in _scene(more)["placements"]]
    assert more["ok"] and set(first["placed"]) <= set(ids) and len(ids) == len(set(ids)) == 3
    reqs = [{"group": "group.pegs", "count": 2, "region": "za"}, {"group": "group.pins", "count": 1, "region": "zb"}]
    for s in range(1, 120):
        r = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill", json={"campaign": draft(), "seed": s, "requests": reqs}).json()
        if not r["ok"]:
            break
    assert not r["ok"] and r["campaign"] == draft() and r["reroll_seed"] is not None
    ok = c.post("/api/v2/campaigns/camp.one/scenes/s1/fill",
                json={"campaign": draft(), "seed": r["reroll_seed"], "requests": reqs}).json()
    assert ok["ok"] and len(ok["placed"]) == 3
