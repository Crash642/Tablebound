"""M11 — quests (activation initial/trigger, N of a group, progress once, cross-scene, reward once,
optional skip, failure) and M12 — secret motive privacy across every view and log."""

import json

from app.game.engine import Actor
from app.game.views import gm_view, hero_view, public_view, visible_logs
from app.game.world_systems import world_view_fragments

from .world_factory import GM, HOST, hero, kinds, make_world, map_def, must, quest, refuse, scene, start

R = lambda x, y, w=1, h=1: {"x": x, "y": y, "w": w, "h": h}  # noqa: E731
GOBLINS = {"id": "grp.goblins", "kind": "group", "name": "Goblins", "purpose": "quest_target",
           "members": ["en.goblin", "en.coward"]}
ALTAR = {"id": "altar", "ref": "obj.altar", "cell": {"x": 2, "y": 2}}


def test_initial_and_trigger_activation_and_flag_already_set():
    qs = [quest("q.init", "flag", flag="lit", activation="initial"),
          quest("q.trig", "flag", flag="lit")]
    trig = {"id": "start-trig", "source": "area", "area": [R(2, 2)], "ops": [{"op": "start_quest", "quest": "q.trig"}]}
    v = make_world([scene(triggers=[trig])], extra_defs=qs, quests=[{"quest": "q.init"}, {"quest": "q.trig"}])
    pt, ctx, _ = start(v, mode="solo")
    assert pt.quests["q.init"]["status"] == "active" and "q.trig" not in pt.quests
    pt = pt.model_copy(deep=True)
    pt.flags["lit"] = True                       # state objective: checked at activation
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    assert pt.quests["q.trig"]["status"] == "done" and pt.quests["q.init"]["status"] == "active"


def test_defeat_n_of_group_progress_once_per_enemy_and_reward_once():
    q = quest("q.hunt", "defeat", group="grp.goblins", count=2, activation="initial",
              rewards=[{"op": "give_item", "item": "pot.heal"}])
    pl = [{"id": f"g{i}", "ref": ref, "cell": {"x": 8, "y": i}} for i, ref in enumerate(["en.goblin", "en.coward",
                                                                                         "en.goblin"])]
    v = make_world([scene(placements=pl)], extra_defs=[q, GOBLINS], quests=[{"quest": "q.hunt"}])
    pt, ctx, _ = start(v, mode="test")
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "s1.g0", "hp": 0})
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "s1.g0", "hp": 0})     # dead again: no double count
    assert pt.quests["q.hunt"]["progress"] == 1
    pt, out = must(pt, ctx, {"type": "debug_set_hp", "character": "s1.g1", "hp": 0})
    assert pt.quests["q.hunt"]["status"] == "done" and pt.quests["q.hunt"]["rewarded"]
    assert pt.characters["ann"].inventory.count("pot.heal") == 1
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "s1.g2", "hp": 0})
    assert pt.characters["ann"].inventory.count("pot.heal") == 1 and pt.quests["q.hunt"]["progress"] == 2


def test_interacting_twice_with_the_same_object_counts_once():
    q = quest("q.pray", "interact", target="obj.altar", count=2, activation="initial")
    v = make_world([scene(placements=[ALTAR])], extra_defs=[q], quests=[{"quest": "q.pray"}])
    pt, ctx, _ = start(v, mode="solo")
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "altar", "action": "use"})
    # 0.3.0 rework U11: the repeats of a spent one-time action are refused by the server (already_done)
    for _ in range(2):
        refuse(pt, ctx, {"type": "interact", "hero": "ann", "object": "altar", "action": "use"}, "already_done")
    assert pt.quests["q.pray"]["progress"] == 1 and pt.quests["q.pray"]["status"] == "active"


def test_cross_scene_visit_and_collect():
    qs = [quest("q.go", "visit", area="s2", activation="initial"),
          quest("q.loot", "collect", target="pot.heal", count=1, activation="initial")]
    scenes = [scene("s1"), scene("s2", placements=[{"id": "flask", "ref": "pot.heal", "cell": {"x": 2, "y": 2}}])]
    tr = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]
    v = make_world(scenes, extra_defs=qs, quests=[{"quest": "q.go"}, {"quest": "q.loot"}], transitions=tr)
    pt, ctx, _ = start(v, mode="solo")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 8, "y": 2})
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"})
    assert pt.scene == "s2" and pt.quests["q.go"]["status"] == "done"
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "ann", "object": "flask"})
    assert pt.quests["q.loot"]["status"] == "done"


def test_deliver_needs_item_and_place():
    q = quest("q.post", "deliver", target="key.iron", area="desk", activation="initial")
    v = make_world(extra_defs=[q], quests=[{"quest": "q.post"}],
                   maps=[map_def(regions=[{"id": "desk", "purpose": "area", "rects": [R(3, 2)]}])])
    pt, ctx, _ = start(v, mode="solo")
    refuse(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.post"}, "no_item")
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    refuse(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.post"}, "too_far")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    pt, _ = must(pt, ctx, {"type": "quest_deliver", "hero": "ann", "quest": "q.post"})
    assert pt.quests["q.post"]["status"] == "done" and "key.iron" not in pt.characters["ann"].inventory
    assert pt.turn.active == "ann" and not pt.turn.acted                 # a simple action


def test_optional_skip_mandatory_cannot_be_skipped_and_gm_fail():
    qs = [quest("q.side", "flag", flag="x", activation="initial"),
          quest("q.main", "flag", flag="y", activation="initial", optional=False)]
    v = make_world(extra_defs=qs, quests=[{"quest": "q.side"}, {"quest": "q.main"}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="gm")
    pt, _ = must(pt, ctx, {"type": "quest_abandon", "quest": "q.side"}, Actor.player("ann"))
    assert pt.quests["q.side"]["status"] == "abandoned"
    refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.main"}, "not_optional", Actor.player("ann"))
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.main"}, "forbidden", Actor.player("ann"))
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.main"}, GM)
    assert pt.quests["q.main"]["status"] == "failed"
    pt = pt.model_copy(deep=True)
    pt.flags["y"] = True
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, GM)
    assert pt.quests["q.main"]["status"] == "failed"                        # end states never change back


# ------------------------------------------------------------------ M12 secret motives

def secret_game(mode="no_gm"):
    qs = [quest("q.greed", "collect", target="pot.heal", secret=True, activation="initial",
                rewards=[{"op": "give_item", "item": "key.iron"}]),
          quest("q.party", "flag", flag="z", activation="initial")]
    pl = [{"id": "chest", "ref": "obj.chest", "cell": {"x": 2, "y": 1}, "contents": ["pot.heal", "pot.heal"]}]
    v = make_world([scene(placements=pl)], extra_defs=qs,
                   quests=[{"quest": "q.greed", "assigned_to": "hero_slot", "hero_slot": 1}, {"quest": "q.party"}])
    return start(v, [hero("ann"), hero("bob")], mode=mode)


def test_secret_motive_visible_only_to_owner_and_gm_in_views_and_logs():
    pt, ctx, out0 = secret_game()
    assert pt.quests["q.greed"]["hero"] == "bob" and pt.quests["q.greed"]["secret"]
    logs = list(out0.logs)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    logs += out.logs
    pt, out = must(pt, ctx, {"type": "interact", "hero": "bob", "object": "chest", "action": "open"})
    logs += out.logs
    pt, out = must(pt, ctx, {"type": "take_item", "hero": "bob", "object": "chest"})
    logs += out.logs
    assert pt.quests["q.greed"]["status"] == "done" and "key.iron" in pt.characters["bob"].inventory
    pub = json.dumps(public_view(pt, ctx, logs)) + json.dumps(world_view_fragments(pt, "public"))
    ann = json.dumps(hero_view(pt, ctx, "ann", logs)) + json.dumps(world_view_fragments(pt, "hero", "ann"))
    bob = json.dumps(hero_view(pt, ctx, "bob", logs)) + json.dumps(world_view_fragments(pt, "hero", "bob"))
    gm = json.dumps(gm_view(pt, ctx, logs))
    for blob in (pub, ann):
        assert "q.greed" not in blob and "key.iron" not in blob
        assert "q.party" in blob
    assert "q.greed" in bob and "q.greed" in gm
    for e in visible_logs(logs, "hero:ann") + visible_logs(logs, "public"):
        assert "q.greed" not in json.dumps(e)
    assert all(e.audience in ("hero:bob", "gm") for e in logs if "q.greed" in json.dumps(e.data))


def test_other_heroes_and_host_get_no_confirmation_of_a_secret():
    pt, ctx, _ = secret_game()
    a = refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.greed"}, "unknown_quest", Actor.player("ann"))
    b = refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.nothing"}, "unknown_quest", Actor.player("ann"))
    assert a.rejection == b.rejection                                  # same answer as for a missing quest
    refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.greed"}, "unknown_quest", HOST)
    pt2, _ = must(pt, ctx, {"type": "quest_abandon", "quest": "q.greed"}, Actor.player("bob"))
    assert pt2.quests["q.greed"]["status"] == "abandoned"


def test_secret_motive_not_assigned_without_private_channel_or_missing_slot():
    pt, ctx, out = secret_game(mode="solo")
    assert "q.greed" not in pt.quests
    assert any(e.kind == "quest_not_assigned" and e.audience == "gm" for e in out.logs)
    qs = [quest("q.m", "flag", flag="m", secret=True, activation="initial")]
    v = make_world(extra_defs=qs, quests=[{"quest": "q.m", "assigned_to": "hero_slot", "hero_slot": 3}])
    pt, ctx, out = start(v, [hero("ann")], mode="no_gm")
    assert "q.m" not in pt.quests and "quest_not_assigned" in kinds(out)
