"""Batch 4: engine hooks/aliases for WORLD and the new role-filtered view fields for PLAY-UI (with privacy checks)."""

import json

from app.game import engine
from app.game.catalog import Objective
from app.game.engine import build_context, interaction_options
from app.game.state import Pause
from app.game.views import gm_view, hero_view, public_view

from .factory import BUILTIN, SYSTEM, ScriptedRng, hero, make_version, ok, start_game

DOOR = [{"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 2}},
        {"id": "stash", "ref": "obj.chest", "cell": {"x": 1, "y": 3}, "hidden": True, "contents": ["key.iron"]}]


def test_use_item_emits_item_used_for_world_listeners():
    seen = []

    def installer(h):
        h.on("item_used", lambda tx, **d: seen.append(d))

    ctx = build_context(make_version(), SYSTEM, rng=ScriptedRng(), ruleset=BUILTIN, installers=[installer])
    pt = engine.apply(engine.new_playthrough(ctx, "p", "solo", seed=1),
                      {"type": "start", "heroes": [hero("ann")]}, ctx).state
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("pot.heal")
    pt.characters["ann"].hp -= 1                              # B5.3: the whole have nothing to heal
    ok(pt, ctx, {"type": "use_item", "hero": "ann", "item": "pot.heal"})
    assert seen == [{"hero": "ann", "item": "pot.heal", "target": "ann"}]


def test_public_helper_names_and_objective_self_confirm():
    for name in ("condition_ok", "authorize_hero", "require_turn", "require_gm", "held_from_group"):
        assert getattr(engine, name) is getattr(engine, "_" + name)
    assert Objective(type="real_world").self_confirm is False
    assert Objective(type="real_world", self_confirm=True).self_confirm is True


def test_every_view_carries_the_world_fragment_for_its_role():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")])
    assert "world" in public_view(pt, ctx) and "world" in gm_view(pt, ctx)
    assert "world" in hero_view(pt, ctx, "ann")


def test_object_actions_come_from_engine_legality_and_leak_nothing():
    pt, ctx = start_game(make_version(DOOR), [hero("ann"), hero("bob")], mode="no_gm")
    v = hero_view(pt, ctx, "ann")
    door = next(o for o in v["objects"] if o["id"] == "door")
    acts = {a["action"]: a for a in door["actions"]}
    assert acts["unlock"] == {"action": "unlock", "kind": "simple", "stat": None, "difficulty": None,
                              "key": "missing", "effects": [], "spent": False,
                              "available": False, "reason": "needs_key"}
    assert acts["force"]["available"] and acts["force"]["kind"] == "check" and acts["force"]["stat"] == "strength"
    assert acts["open"]["reason"] == "not_available"                         # locked: open is not possible yet
    assert "grp.key" not in json.dumps(door) and "key.iron" not in json.dumps(v["objects"])
    assert all("stash" != o["id"] for o in v["objects"])                     # hidden object: no entry, no actions
    other = {a["action"]: a for a in next(o for o in hero_view(pt, ctx, "bob")["objects"]
                                          if o["id"] == "door")["actions"]}
    assert other["force"]["reason"] == "not_your_turn" and other["open"]["reason"] == "not_available"
    assert "actions" not in json.dumps(public_view(pt, ctx)["objects"])      # the shared display gets no actions
    assert interaction_options(pt, ctx, "ann", "stash") == []
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    acts = {a["action"]: a for a in interaction_options(pt, ctx, "ann", "door")}
    assert acts["unlock"]["available"]
    pt2, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "unlock"})  # same verdict
    assert pt2.scenes["s1"].objects["door"].state == "closed"


def test_names_cover_only_what_the_view_references():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")], mode="no_gm")
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("bomb.fire")                       # private to ann
    ann = hero_view(pt, ctx, "ann")["names"]
    assert ann["bomb.fire"] == {"name": "Fire flask", "icon": None, "kind": "consumable"} and ann["cls.fighter"]["name"] == "Fighter"
    assert "wpn.sword" in ann                                                # equipped gear is public anyway
    assert "bomb.fire" not in hero_view(pt, ctx, "bob")["names"]
    assert "bomb.fire" not in public_view(pt, ctx)["names"]


def test_pause_texts_are_public_but_transition_target_only_when_known():
    scenes = [{"id": "s1", "map_id": "map.hall", "map_version": 1, "name": "Hall"},
              {"id": "s2", "map_id": "map.hall", "map_version": 1, "name": "Secret crypt"}]
    trans = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]
    pt, ctx = start_game(make_version(scenes=scenes, transitions=trans), [hero("ann"), hero("bob")], mode="no_gm")
    pt = pt.model_copy(deep=True)
    pt.pause = Pause(kind="narrative", id="intro", awaiting=["ann", "bob"], data={"text_id": "t.intro", "text": "Fog."})
    assert public_view(pt, ctx)["pause"]["text"] == "Fog." and hero_view(pt, ctx, "bob")["pause"]["text"] == "Fog."
    pt.pause = Pause(kind="transition", id="t1", awaiting=["bob"], data={"reverse": False, "by": "ann"})
    for v in (public_view(pt, ctx), hero_view(pt, ctx, "bob")):
        assert v["pause"]["to_scene_name"] is None and "Secret crypt" not in json.dumps(v)
    assert gm_view(pt, ctx)["pause"]["id"] == "t1"


def test_exits_hide_unexplored_cells_unknown_targets_and_condition_contents():
    scenes = [{"id": "s1", "map_id": "map.hall", "map_version": 1, "name": "Hall"},
              {"id": "s2", "map_id": "map.hall", "map_version": 1, "name": "Secret crypt"}]
    trans = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in",
              "condition": {"flag": "crypt_open"}}]
    pt, ctx = start_game(make_version(scenes=scenes, transitions=trans), [hero("ann")])
    assert public_view(pt, ctx)["exits"] == []                               # exit cell still in the fog
    g = gm_view(pt, ctx)["exits"]
    assert g[0]["to_scene"] == "s2" and g[0]["condition_met"] is False
    pt = pt.model_copy(deep=True)
    pt.scenes["s1"].explored = ["1" * len(r) for r in pt.scenes["s1"].explored]
    ex = hero_view(pt, ctx, "ann")["exits"]
    assert ex == [{"transition": "t1", "point": "out", "x": g[0]["x"], "y": g[0]["y"], "to_scene_name": None,
                   "party_near": [], "party_far": ["ann"], "condition_met": False,
                   "condition_met_by": {"ann": False},                      # per controlled hero (audit EXTRA)
                   "can_pass": []}]                                         # F20: who of the party may lead (nobody yet)
    assert "crypt_open" not in json.dumps(ex) and "Secret crypt" not in json.dumps(public_view(pt, ctx))
    pt.flags["crypt_open"] = True
    assert public_view(pt, ctx)["exits"][0]["condition_met"] is True


def test_gm_view_lists_enemy_attacks_and_players_do_not_get_them():
    pt, ctx = start_game(make_version([{"id": "g", "ref": "en.goblin", "cell": {"x": 3, "y": 2}}]), [hero("ann")])
    assert gm_view(pt, ctx)["enemies"][0]["attacks"] == [
        {"index": 0, "name": "stab", "stat": "strength", "range": 1, "damage": 2, "accuracy": 0}]
    assert "attacks" not in public_view(pt, ctx)["enemies"][0]
    assert "attacks" not in hero_view(pt, ctx, "ann")["enemies"][0]


def test_legal_moves_by_hero_for_every_controlled_hero():
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")])          # solo: one device, both heroes
    by = hero_view(pt, ctx, "bob")["legal_moves_by_hero"]
    assert set(by) == {"ann", "bob"} and by["ann"] and by["bob"] == []        # only the active hero may move
    pt, ctx = start_game(make_version(), [hero("ann"), hero("bob")], mode="no_gm")
    assert set(hero_view(pt, ctx, "bob")["legal_moves_by_hero"]) == {"bob"}   # a phone sees only its own hero
    assert set(hero_view(pt, ctx, "bob", controlled=["ann"])["legal_moves_by_hero"]) == {"ann", "bob"}
