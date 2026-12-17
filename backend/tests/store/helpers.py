"""Builders and fakes shared by the store tests (temporary data folders only)."""

from __future__ import annotations

import sys
import types

import pytest

from app.store.db import open_store
from app.store.playthroughs import Reduced


@pytest.fixture
def store(tmp_path):
    s = open_store(tmp_path / "data", seed=False)
    yield s
    s.close()


def enemy(id_: str, name: str, **kw) -> dict:
    d = {"id": id_, "kind": "enemy", "name": name, "subtype": "skeleton", "role": "archer",
         "body": {"stats": {"dexterity": 2}, "attacks": []},
         "behaviour": {"profile": "aggressive", "weights": {"attack": 1.0}}}
    d.update(kw)
    return d


def item(id_: str, name: str, **kw) -> dict:
    d = {"id": id_, "kind": "item", "name": name}
    d.update(kw)
    return d


def group(id_: str, name: str, members: list[str]) -> dict:
    return {"id": id_, "kind": "group", "name": name, "purpose": "open", "members": members}


def door(id_: str, name: str, open_group: str | None = None) -> dict:
    return {"id": id_, "kind": "world_object", "name": name, "subtype": "door", "states": ["closed", "open"],
            "initial_state": "closed", "blocks_movement": {"closed": True},
            "interactions": [{"action": "unlock", "open_group": open_group, "to_state": "open"}]}


def a_map(id_: str = "map.hall", name: str = "Зал", objects: list[dict] | None = None, image: str | None = None) -> dict:
    return {"id": id_, "name": name, "image": image,
            "grid": {"cols": 4, "rows": 3, "cell_px": 64},
            "blocked": ["....", ".#..", "...."],
            "points": [{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}},
                       {"id": "out", "kind": "exit", "cell": {"x": 3, "y": 2}}],
            "objects": objects or []}


def a_campaign(id_: str = "camp.one", name: str = "Башня", map_id: str = "map.hall", map_version: int = 1,
               placements: list[dict] | None = None) -> dict:
    return {"id": id_, "name": name, "premise": "Открытое начало", "description": "СЕКРЕТ: дракон в подвале",
            "ruleset": "builtin-fallback",
            "party": {"min_heroes": 1, "max_heroes": 2},
            "scenes": [{"id": "s1", "map_id": map_id, "map_version": map_version, "name": "Подвал дракона",
                        "role": "start", "placements": placements or []}],
            "start_scene": "s1", "start_point": "in", "texts": {"end": "Финал-спойлер"}}


def fake_publish(campaign, maps, catalog, *, ruleset, version):
    """Stand-in for app.game.publish.publish_campaign (no content validation): pins every referenced definition
    snapshot, so the store tests run on a minimal campaign."""
    import json

    from app.game.world import CampaignVersion
    from app.store.refs import def_refs

    known = set(catalog.defs)
    refs = def_refs(json.loads(campaign.model_dump_json()), known)
    for m in maps.values():
        refs |= def_refs(json.loads(m.model_dump_json()), known)
    todo = list(refs)
    while todo:   # transitive closure: door -> group -> key
        for r in def_refs(json.loads(catalog.defs[todo.pop()].model_dump_json()), known):
            if r not in refs:
                refs.add(r)
                todo.append(r)
    defs = {r: json.loads(catalog.defs[r].model_dump_json()) for r in sorted(refs)}
    return CampaignVersion(campaign_id=campaign.id, version=version, campaign=campaign, maps=maps, defs=defs,
                           ruleset=ruleset.id, ruleset_version=ruleset.version, seed=campaign.seed, content_hash="")


@pytest.fixture
def publish_module(monkeypatch):
    mod = types.ModuleType("app.game.publish")
    mod.publish_campaign = fake_publish
    monkeypatch.setitem(sys.modules, "app.game.publish", mod)
    return mod


def fake_init(version: dict, setup: dict, pid: str, mode: str, test: bool) -> dict:
    heroes = setup.get("heroes") or [{"name": "Аня", "class_id": "class.ranger"}]
    chars = {f"h{i}": {"name": h["name"], "class_id": h["class_id"], "alive": True} for i, h in enumerate(heroes)}
    return {"id": pid, "mode": mode, "test": test, "counter": 0, "pending": None, "pause": None,
            "heroes": list(chars), "characters": chars, "scene": "s1",
            "scenes": {"s1": {"entered": True}}, "turn": {"round": 1}, "secret": "gm-only"}


def fake_reducer(state, cmd, actor, ctx):
    s = dict(state)
    if cmd.type == "inc":
        s["counter"] += int(cmd.payload.get("by", 1))
        return Reduced(state=s, data={"counter": s["counter"]},
                       log=[{"kind": "inc", "audience": "all"}, {"kind": "secret", "audience": "gm"}])
    if cmd.type == "check":
        if s.get("pending"):
            return Reduced(rejected=("pending_check", "уже есть проверка"))
        s["pending"] = {"id": "c1", "hero": "h0"}
        return Reduced(state=s)
    if cmd.type == "resolve":
        s["pending"] = None
        return Reduced(state=s)
    if cmd.type == "transition":
        s["pause"] = {"kind": "transition", "id": "t1"}
        return Reduced(state=s)
    if cmd.type == "win":
        s["outcome"] = "victory"
        return Reduced(state=s)
    return Reduced(rejected=("unknown_command", cmd.type))


@pytest.fixture
def published(store, publish_module):
    """A store with one map, one campaign and its first published version."""
    from app.store.campaigns import Campaigns
    from app.store.library import Library
    from app.store.maps import Maps

    lib = Library(store)
    lib.create(item("item.key", "Ржавый ключ"))
    lib.create(group("group.keys", "Ключи от подвала", ["item.key"]))
    lib.create(door("obj.door", "Дверь подвала", "group.keys"))
    Maps(store).create(a_map(objects=[{"id": "d1", "ref": "obj.door", "cell": {"x": 2, "y": 0}}]))
    camps = Campaigns(store)
    camps.create(a_campaign())
    camps.publish("camp.one")
    return store
