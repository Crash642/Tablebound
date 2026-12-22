"""Role views: public / hero / GM separation (no hidden objects, secrets, private logs or RNG data)."""

import json

from app.game.views import gm_view, hero_view, public_view, visible_logs

from .factory import hero, make_version, ok, start_game

SEED = 918273645123

PLACE = [
    {"id": "chest", "ref": "obj.chest", "cell": {"x": 2, "y": 2}, "contents": ["pot.heal"]},
    {"id": "stash", "ref": "obj.chest", "cell": {"x": 1, "y": 4}, "hidden": True, "contents": ["key.iron"]},
    {"id": "ambush", "ref": "en.goblin", "cell": {"x": 3, "y": 4}, "hidden": True},
    {"id": "far", "ref": "en.goblin", "cell": {"x": 9, "y": 5}},
]


def game():
    pt, ctx = start_game(make_version(PLACE), [hero("ann"), hero("bob")], seed=SEED)
    pt, o1 = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "chest", "action": "open"})
    pt, o2 = ok(pt, ctx, {"type": "take_item", "hero": "ann", "object": "chest"})
    pt = pt.model_copy(deep=True)
    pt.quests["q.secret"] = {"status": "active", "secret": True, "hero": "ann"}
    pt.quests["q.party"] = {"status": "active"}
    return pt, ctx, o1.logs + o2.logs


def ids(items):
    return {x["id"] for x in items}


def test_public_view_hides_hidden_unexplored_private_and_rng():
    pt, ctx, logs = game()
    v = public_view(pt, ctx, logs)
    blob = json.dumps(v)
    assert ids(v["objects"]) == {"chest"}
    assert ids(v["enemies"]) == set()                     # hidden ambusher + unexplored far goblin
    assert "s1.ambush" not in blob and "s1.far" not in blob and "stash" not in blob
    assert all("inventory" not in h for h in v["heroes"])
    assert ids(v["quests"]) == {"q.party"}
    assert all(e["audience"] == "all" for e in v["logs"])
    assert not any(e["kind"] == "item_gained" for e in v["logs"])
    assert str(SEED) not in blob and "rng" not in blob


def test_hero_view_own_secrets_only_and_moves_only_on_own_turn():
    pt, ctx, logs = game()
    ann = hero_view(pt, ctx, "ann", logs)
    bob = hero_view(pt, ctx, "bob", logs)
    assert ann["me"]["inventory"] == ["pot.heal"] and "pot.heal" not in json.dumps(bob["me"])
    assert ids(ann["quests"]) == {"q.party", "q.secret"} and ids(bob["quests"]) == {"q.party"}
    assert any(e["kind"] == "item_gained" for e in ann["logs"])
    assert not any(e["kind"] == "item_gained" for e in bob["logs"])
    assert ann["legal_moves"] and bob["legal_moves"] == []
    for v in (ann, bob):
        blob = json.dumps(v)
        assert "s1.ambush" not in blob and "stash" not in blob and str(SEED) not in blob
    # the view keys are a superset of the public view
    pub = public_view(pt, ctx, logs)
    assert set(pub) <= set(ann)


def test_hidden_enemy_cell_is_listed_as_reachable_no_leak():
    pt, ctx, logs = game()
    pt = pt.model_copy(deep=True)
    pt.turn.movement_left = 4
    ann = hero_view(pt, ctx, "ann", logs)
    assert [3, 4] in ann["legal_moves"]


def test_gm_view_sees_everything_but_the_seed():
    pt, ctx, logs = game()
    v = gm_view(pt, ctx, logs)
    assert {"chest", "stash"} <= ids(v["objects"])
    assert {"s1.ambush", "s1.far"} <= ids(v["enemies"])
    assert ids(v["quests"]) == {"q.party", "q.secret"}
    assert len(v["logs"]) == len(logs)
    assert str(SEED) not in json.dumps(v)


def test_physical_pending_details_only_for_owner():
    pt, ctx = start_game(make_version([{"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 2}}]),
                         [hero("ann"), hero("bob")], dice_mode="physical")
    pt, _ = ok(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "pick_lock"})
    a, b = hero_view(pt, ctx, "ann"), hero_view(pt, ctx, "bob")
    assert a["my_pending"]["dice_count"] == 2 and b["my_pending"] is None
    assert a["my_pending"]["ones_fail"] is False         # the rules of this test know no «double one» (shipped: test_rules_kept_033)
    assert public_view(pt, ctx)["pending"]["hero"] == "ann"


def test_visible_logs_filter():
    pt, ctx, logs = game()
    assert len(visible_logs(logs, "gm")) == len(logs)
    assert all(e["audience"] in ("all", "hero:ann") for e in visible_logs(logs, "hero:ann"))
