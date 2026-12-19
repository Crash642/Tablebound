"""Independent audit of adc84fe (Codex), findings F01–F03 and the per-hero exit condition.

F01 — a required quest cannot be failed (GM, failed challenge) or dropped so that no ending stays reachable; the
      server refuses ``quest_required_for_ending`` and the views say so per quest (``gm_fail`` / ``abandon``).
F02 — one resolution per playthrough: the shipped campaigns close the other resolutions once one is chosen, and the
      validator finds ending flags that several non-exclusive choices can set.
F03 — ``remove_item``: a typed, atomic hand-over (owner + quantity) in dialogues, interactions, triggers; «show»
      stays a ``has_item`` condition; the validator knows what can never be handed over.
EXTRA — a device controlling several heroes sees each exit's condition per hero (``condition_met_by``).
"""

from __future__ import annotations

import pytest

from app.game import engine as E
from app.game.builtin_campaigns import load_builtin, publish_builtin, validate_builtin
from app.game.engine import Actor
from app.game.views import gm_view, hero_view
from app.game.world import Trigger
from app.game.world_systems import world_view_fragments

from .campaign_driver import template_hero
from .world_factory import GM, hero, kinds, make_world, must, npc, quest, refuse, scene, start

ANN, BOB = Actor.player("ann"), Actor.player("bob")
R = lambda x, y, w=1, h=1: {"x": x, "y": y, "w": w, "h": h}  # noqa: E731
VET = "hero_template.warrior.veteran"


def opt(id_, text=None, **kw):
    return {"id": id_, "text": text or id_, **kw}


def rm(item, count=1, frm=None):
    return {"op": "remove_item", "item": item, "count": count, **({"from": frm} if frm else {})}


def choose(pt, option):
    s = pt.world["dialogue"]["active"]
    return {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": option}


def options(pt, hid="ann"):
    return {o["id"]: o for o in world_view_fragments(pt, "hero", hid)["dialogue"]["options"]}


def give(pt, hid, *items):
    pt = pt.model_copy(deep=True)
    pt.characters[hid].inventory.extend(items)
    return pt


# ====================================================================== F03 remove_item

GIFT = {"id": "dlg.gift", "kind": "dialogue", "name": "Gift", "universal": False, "start": "n1", "nodes": [
    {"id": "n1", "speaker": "Elder", "text": "What do you bring?", "options": [
        opt("show", condition={"has_item": "key.iron"}, ops=[{"op": "set_flag", "flag": "shown"}], next="n1"),
        opt("give", condition={"has_item": "key.iron"}, ops=[{"op": "set_flag", "flag": "given"}, rm("key.iron")]),
        opt("two", ops=[{"op": "set_flag", "flag": "two"}, rm("key.iron", 2)]),
        opt("pool", ops=[{"op": "set_flag", "flag": "pooled"}, rm("key.iron", 2, "party")]),
        opt("bye"),
    ]}]}
ELDER = {"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}
TOLL = {"id": "obj.toll", "kind": "world_object", "name": "Toll box", "subtype": "mechanism",
        "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "tolled"}, rm("key.iron")]}]}
BOX = {"id": "box", "ref": "obj.toll", "cell": {"x": 1, "y": 3}}


def gift_game(heroes=("ann",), mode="solo", triggers=None):
    v = make_world([scene(placements=[ELDER, BOX], triggers=triggers or [])],
                   extra_defs=[GIFT, TOLL, npc("npc.elder", ["dlg.gift"], campaign_bound=True)])
    return start(v, [hero(h) for h in heroes], mode=mode)[:2]


def test_f03_give_takes_the_item_show_keeps_it():
    pt, ctx = gift_game()
    pt = give(pt, "ann", "key.iron")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"})
    pt, _ = must(pt, ctx, choose(pt, "show"))
    assert pt.flags["shown"] and pt.characters["ann"].inventory.count("key.iron") == 1     # shown, not handed over
    pt, out = must(pt, ctx, choose(pt, "give"))
    assert pt.flags["given"] and "key.iron" not in pt.characters["ann"].inventory
    removed = [e for e in out.logs if e.kind == "item_removed"]
    assert [(e.data["hero"], e.data["item"], e.data["count"], e.audience) for e in removed] == [
        ("ann", "key.iron", 1, "all")]


def test_f03_a_hand_over_without_the_item_is_a_closed_answer_and_the_server_refuses_it():
    pt, ctx = gift_game()
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"})
    o = options(pt)
    assert not o["two"]["available"] and o["two"]["reason"] == {"code": "needs_item", "item": "Iron key"}
    refuse(pt, ctx, choose(pt, "two"), "option_unavailable")


def test_f03_atomic_all_removals_of_a_list_or_nothing():
    pt, ctx = gift_game()
    pt = give(pt, "ann", "key.iron")                    # one key, the answer takes two
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"})
    assert not options(pt)["two"]["available"]
    refuse(pt, ctx, choose(pt, "two"), "option_unavailable")
    assert "two" not in pt.flags and pt.characters["ann"].inventory.count("key.iron") == 1


def test_f03_owner_check_actor_versus_party():
    pt, ctx = gift_game(("ann", "bob"))
    pt = give(give(pt, "ann", "key.iron"), "bob", "key.iron")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"})
    o = options(pt)
    assert not o["two"]["available"]                    # "actor": only ann's own key counts
    assert o["pool"]["available"]                       # "party": ann's key, then bob's
    pt, out = must(pt, ctx, choose(pt, "pool"))
    assert pt.flags["pooled"]
    assert "key.iron" not in pt.characters["ann"].inventory and "key.iron" not in pt.characters["bob"].inventory
    assert [e.data["hero"] for e in out.logs if e.kind == "item_removed"] == ["ann", "bob"]


def test_f03_interaction_hands_over_only_with_the_item():
    from app.game.engine import interaction_options
    pt, ctx = gift_game()
    acts = {a["action"]: a for a in interaction_options(pt, ctx, "ann", "box")}
    assert not acts["use"]["available"] and acts["use"]["reason"] == "condition_unmet"
    refuse(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "use"}, "condition_unmet")
    pt = give(pt, "ann", "key.iron")
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "box", "action": "use"})
    assert pt.flags["tolled"] and "key.iron" not in pt.characters["ann"].inventory
    assert "item_removed" in kinds(out)


def test_f03_a_trigger_that_cannot_take_its_items_skips_the_whole_list_and_stays_unused():
    trig = {"id": "toll", "source": "area", "area": [R(3, 2)], "once": True,
            "ops": [{"op": "set_flag", "flag": "paid"}, rm("key.iron")]}
    pt, ctx = gift_game(triggers=[trig])
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert "paid" not in pt.flags
    assert any(e.kind == "world_refused" and e.data["reason"] == "missing_item:key.iron" for e in out.logs)
    assert not (pt.world.get("triggers") or {}).get("fired")          # not spent: it may fire on a later entry
    pt = give(pt, "ann", "key.iron")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.flags["paid"] and "key.iron" not in pt.characters["ann"].inventory


def test_f03_validator_knows_what_can_never_be_handed_over():
    b = load_builtin("witches")
    b.defs.append({"id": "wt.item.test_ring", "kind": "item", "name": "Тестовое кольцо"})
    dom = next(d for d in b.defs if d["id"] == "wt.dlg.domovoi")
    dom["nodes"][0]["options"].append({"id": "ring", "text": "Отдать кольцо", "ops": [rm("wt.item.test_ring")]})
    errors = [(i.code, i.ref) for i in validate_builtin(b) if i.level == "error"]
    assert ("remove_item_never_obtainable", "wt.dlg.domovoi") in errors, errors


def test_f03_validator_finds_a_hand_over_never_chosen_with_the_item():
    """An item that exists only after a one-way exit is asked for by a conversation before it."""
    b = load_builtin("witches")
    b.defs.append({"id": "wt.item.test_ring", "kind": "item", "name": "Тестовое кольцо"})
    epi = next(s for s in b.campaign.scenes if s.id == "epilogue")
    epi.triggers.append(Trigger.model_validate(
        {"id": "ring_gift", "source": "scene_enter", "ops": [{"op": "give_item", "item": "wt.item.test_ring"}]}))
    dom = next(d for d in b.defs if d["id"] == "wt.dlg.domovoi")
    dom["nodes"][0]["options"].append({"id": "ring", "text": "Отдать кольцо", "ops": [rm("wt.item.test_ring")]})
    warns = [(i.code, i.ref) for i in validate_builtin(b) if i.level == "warning"]
    assert ("remove_item_without_item", "wt.dlg.domovoi:ring") in warns, warns


# ====================================================================== shipped content helpers

def shipped(cid, mode="test", heroes=(("ann", VET),)):
    version = publish_builtin(load_builtin(cid))
    pt, ctx, _ = start(version, [template_hero(h, t) for h, t in heroes], mode=mode)
    return settle(pt, ctx), ctx


def settle(pt, ctx):
    """Acknowledge the opening narration (whoever is awaited)."""
    for _ in range(20):
        if pt.pause is None:
            return pt
        who = pt.pause.awaiting[0]
        pt, _ = must(pt, ctx, {"type": "ack", "hero": None if who == "gm" else who, "accept": True},
                     GM if who == "gm" else Actor.player(who))
    raise AssertionError("pause does not close")


def goto(pt, ctx, scene_id, near=None):
    """Fixture: the party in ``scene_id`` (as after a transition), its enemies gone, ann next to placement ``near``."""
    pt = pt.model_copy(deep=True)
    tx = E.Tx(pt, ctx)
    E._enter_scene(tx, scene_id, None)
    for c in pt.characters.values():
        if c.side == "enemy":
            c.alive, c.hp = False, 0
    pt.pause, pt.combat = None, False
    pt.turn.side, pt.turn.active, pt.turn.acted, pt.turn.movement_left = "heroes", "ann", False, 5
    if near is not None:
        target = next(c for c in pt.characters.values() if c.placement == near and c.pos.scene == scene_id) \
            if any(c.placement == near for c in pt.characters.values()) else pt.scenes[scene_id].objects[near]
        x, y = (target.pos.x, target.pos.y) if hasattr(target, "pos") else (target.x, target.y)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            out = E.apply(pt, {"type": "debug_teleport", "character": "ann", "x": x + dx, "y": y + dy}, ctx.as_actor(GM))
            if out.ok:
                pt = out.state
                break
        else:
            raise AssertionError(f"no free cell next to {near}")
    return pt


def npc_id(pt, placement):
    return next(c.id for c in pt.characters.values() if c.placement == placement)


def talk(pt, ctx, placement):
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": npc_id(pt, placement)}, GM)
    return pt


def leave(pt, ctx):
    s = pt.world["dialogue"]["active"]
    if s is not None:
        pt, _ = must(pt, ctx, {"type": "dialogue_leave", "session": s["id"]}, GM)
    return pt


# ====================================================================== F03 shipped hand-overs

GIVES = {"witches": {("wt.dlg.domovoi", "feed_bread"): "consumable.food.bread",
                     ("wt.dlg.leshy", "offer_bread"): "consumable.food.bread",
                     ("wt.dlg.vodyanoy", "give_bundle"): "wt.obj.sleep_bundle",
                     ("wt.obj.horpyna_barn", "use"): "consumable.food.bread",
                     ("wt.obj.offering_stump", "use"): "consumable.food.bread"},
         "shadow_kingdom": {}}
SHOWS = {"witches": [("wt.dlg.katrusya", "show_bundle"), ("wt.dlg.fyodor_home", "show_bundle")],
         "shadow_kingdom": [("sk.dlg.kull", "show_armlet"), ("sk.dlg.captain", "armlet"), ("sk.dlg.kull_hall", "seal"),
                            ("sk.dlg.false_king", "gem")]}


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_f03_shipped_give_options_take_the_item_and_show_options_do_not(cid):
    defs = {d["id"]: d for d in load_builtin(cid).defs}

    def entry(did, key):
        d = defs[did]
        if d["kind"] == "dialogue":
            return next(o for n in d["nodes"] for o in n["options"] if o["id"] == key)
        return next(it for it in d["interactions"] if it["action"] == key and it.get("condition", {}).get("has_item"))

    for (did, key), item in GIVES[cid].items():
        e = entry(did, key)
        assert {"op": "remove_item", "item": item, "count": 1, "from": "actor"} in e["ops"], (did, key)
        assert e["condition"]["has_item"] == item
    for did, key in SHOWS[cid]:
        e = entry(did, key)
        assert e["condition"].get("has_item") and not [op for op in e["ops"] if op["op"] == "remove_item"], (did, key)


def test_f03_witches_one_loaf_feeds_one_spirit_and_the_cart_gives_two():
    cart = next(d for d in load_builtin("witches").defs if d["id"] == "wt.obj.melon_cart")
    gift = cart["interactions"][0]["ops"][0]
    assert (gift["op"], gift["item"], gift["count"]) == ("give_item", "consumable.food.bread", 2)
    pt, ctx = shipped("witches")
    pt = give(goto(pt, ctx, "hut", near="domovoi"), "ann", "consumable.food.bread")
    pt = talk(pt, ctx, "domovoi")
    pt, out = must(pt, ctx, choose(pt, "feed_bread"), GM)
    assert pt.flags["wt_domovoi_friend"] and "consumable.food.bread" not in pt.characters["ann"].inventory
    assert "item_removed" in kinds(out)
    pt = talk(leave(pt, ctx), ctx, "domovoi")
    o = options(pt)
    assert not o["feed_bread"]["available"] and not o["respect_old"]["available"]   # befriended: no second loaf


# ====================================================================== F02 one resolution per playthrough

def test_f02_witches_after_one_deal_with_the_vodyanoy_no_other_resolution_is_open():
    pt, ctx = shipped("witches")
    pt = give(goto(pt, ctx, "mill", near="vodyanoy"), "ann", "wt.obj.sleep_bundle")
    pt.flags["wt_leshy_friend"] = pt.flags["wt_wheel_turned"] = True
    pt = talk(pt, ctx, "vodyanoy")
    assert options(pt)["give_leshy_gift"]["available"]
    pt, _ = must(pt, ctx, choose(pt, "give_bundle"), GM)
    assert pt.flags["wt_end_deal"] and pt.flags["wt_oath_broken"]
    assert "wt.obj.sleep_bundle" not in pt.characters["ann"].inventory
    pt = talk(leave(pt, ctx), ctx, "vodyanoy")
    o = options(pt)
    for oid in ("give_bundle", "give_leshy_gift", "wheel", "trick_water", "refuse"):
        assert not o[oid]["available"], oid
    assert o["give_leshy_gift"]["reason"] == {"code": "no_longer"}
    assert o["farewell"]["available"]
    refuse(pt, ctx, choose(pt, "give_leshy_gift"), "option_unavailable", GM)
    pt = leave(pt, ctx)
    pt = goto(pt, ctx, "mill", near="knot")
    pt.flags["wt_end_deal"] = pt.flags["wt_oath_broken"] = True
    for action in ("use", "pull"):
        out = E.apply(pt, {"type": "interact", "hero": "ann", "object": "knot", "action": action}, ctx.as_actor(GM))
        assert not out.ok and out.rejection.code == "condition_unmet", (action, out.rejection)
    assert not any(pt.flags.get(f) for f in ("wt_end_kin", "wt_end_wheel", "wt_end_trick", "wt_end_force"))


def test_f02_shadow_kingdom_no_steel_after_the_word_and_no_word_after_the_steel():
    pt, ctx = shipped("shadow_kingdom")
    pt = give(goto(pt, ctx, "council", near="double"), "ann", "sk.obj.serpent_gem")
    pt = talk(pt, ctx, "double")
    pt, _ = must(pt, ctx, choose(pt, "gem"), GM)
    assert pt.flags["sk_throne_saved"] and pt.flags["sk_end_word"]
    pt = talk(leave(pt, ctx), ctx, "double")
    o = options(pt)
    assert not o["steel"]["available"] and o["steel"]["reason"] == {"code": "no_longer"}
    assert o["decided"]["available"]
    refuse(pt, ctx, choose(pt, "steel"), "option_unavailable", GM)
    assert "sk.q.double_fight" not in pt.quests
    # the other way round: steel drawn, the words are gone
    pt, ctx = shipped("shadow_kingdom")
    pt = give(goto(pt, ctx, "council", near="double"), "ann", "sk.obj.serpent_gem")
    pt = talk(pt, ctx, "double")
    pt, _ = must(pt, ctx, choose(pt, "steel"), GM)
    assert pt.quests["sk.q.double_fight"]["status"] == "active"
    pt = goto(leave(pt, ctx), ctx, "council", near="double")
    pt = talk(pt, ctx, "double")
    assert not options(pt)["gem"]["available"]
    assert "sk_end_word" not in pt.flags


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
def test_f02_shipped_campaigns_have_exclusive_endings(cid):
    codes = [i.code for i in validate_builtin(load_builtin(cid))]
    assert "ending_choices_not_exclusive" not in codes


@pytest.mark.parametrize("cid,did,flag", [("witches", "wt.dlg.vodyanoy", "wt_oath_broken"),
                                          ("shadow_kingdom", "sk.dlg.false_king", "sk_throne_saved")])
def test_f02_validator_finds_endings_that_do_not_exclude_each_other(cid, did, flag):
    """The content of adc84fe (no exclusions): the validator names the ending flag."""
    b = load_builtin(cid)
    d = next(x for x in b.defs if x["id"] == did)
    for n in d["nodes"]:
        for o in n["options"]:
            o.get("condition", {}).pop("flag_absent", None)
    warns = [(i.code, i.ref) for i in validate_builtin(b) if i.level == "warning"]
    assert ("ending_choices_not_exclusive", flag) in warns, warns


# ====================================================================== F01 failures that would leave no ending

def test_f01_gm_cannot_fail_the_quest_the_only_ending_needs_witches():
    pt, ctx = shipped("witches", mode="gm")
    assert pt.quests["wt.q.oath"]["status"] == "active" and not pt.quests["wt.q.oath"]["optional"]
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "wt.q.oath"}, "quest_required_for_ending", GM)
    q = next(q for q in gm_view(pt, ctx)["quests"] if q["id"] == "wt.q.oath")
    assert q["gm_fail"] == {"allowed": False, "reason": "quest_required_for_ending"}
    # an optional side quest stays the GM's to fail
    side = next(q for q in gm_view(pt, ctx)["quests"] if q["id"] == "wt.q.wedding")
    assert side["gm_fail"] == {"allowed": True, "reason": None}
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "wt.q.wedding"}, GM)
    assert pt.quests["wt.q.wedding"]["status"] == "failed"


@pytest.mark.parametrize("qid,scene_id", [("sk.q.shadow_throne", None), ("sk.q.night_knife", "ambush"),
                                          ("sk.q.false_council", "accursed")])
def test_f01_gm_cannot_fail_a_required_quest_shadow_kingdom(qid, scene_id):
    pt, ctx = shipped("shadow_kingdom", mode="gm")
    if scene_id:
        pt = goto(pt, ctx, scene_id)
    assert pt.quests[qid]["status"] == "active"
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": qid}, "quest_required_for_ending", GM)


def _ending_world(*, defeat_exit=False):
    """s1 -> win (needs q.main done); q.main waits for flag 'seal', given only by q.side's reward; optionally a
    defeat ending reachable from s1 whatever happens."""
    qs = [quest("q.main", "flag", flag="seal", activation="initial", optional=False),
          quest("q.side", "flag", flag="never", activation="initial",
                rewards=[{"op": "set_flag", "flag": "seal", "value": True}])]
    scenes = [scene("s1"), scene("win", role="terminal", outcome="victory")]
    tr = [{"id": "t_win", "from_scene": "s1", "from_point": "out", "to_scene": "win", "to_point": "in",
           "condition": {"quest_done": "q.main"}, "two_way": False}]
    if defeat_exit:
        scenes.append(scene("lose", role="terminal", outcome="defeat"))
        tr.append({"id": "t_lose", "from_scene": "s1", "from_point": "in", "to_scene": "lose", "to_point": "in",
                   "two_way": False})
    v = make_world(scenes, extra_defs=qs, quests=[{"quest": "q.main"}, {"quest": "q.side"}], transitions=tr)
    return start(v, [hero("ann"), hero("bob")], mode="gm")[:2]


def test_f01_a_chain_counts_the_side_quest_whose_reward_the_ending_needs():
    pt, ctx = _ending_world()
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.main"}, "quest_required_for_ending", GM)
    refuse(pt, ctx, {"type": "gm_quest_fail", "quest": "q.side"}, "quest_required_for_ending", GM)
    refuse(pt, ctx, {"type": "quest_abandon", "quest": "q.side"}, "quest_required_for_ending", ANN)
    hv = {q["id"]: q for q in hero_view(pt, ctx, "ann")["quests"]}
    assert hv["q.side"]["abandon"] == {"allowed": False, "reason": "quest_required_for_ending"}
    assert hv["q.main"]["abandon"] == {"allowed": False, "reason": "not_optional"}


def test_f01_an_authored_defeat_ending_keeps_the_failure_allowed():
    pt, ctx = _ending_world(defeat_exit=True)
    q = {x["id"]: x for x in gm_view(pt, ctx)["quests"]}
    assert q["q.main"]["gm_fail"] == {"allowed": True, "reason": None}
    pt, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.main"}, GM)
    assert pt.quests["q.main"]["status"] == "failed"


def test_f01_a_failed_challenge_of_a_required_quest_opens_a_new_try():
    q = quest("q.oath", "real_world", instruction="Sing.", activation="initial", optional=False)
    scenes = [scene("s1"), scene("win", role="terminal", outcome="victory")]
    tr = [{"id": "t_win", "from_scene": "s1", "from_point": "out", "to_scene": "win", "to_point": "in",
           "condition": {"quest_done": "q.oath"}, "two_way": False}]
    v = make_world(scenes, extra_defs=[q], quests=[{"quest": "q.oath"}], transitions=tr)
    pt, ctx = start(v, [hero("ann"), hero("bob")], mode="gm")[:2]
    pt, out = must(pt, ctx, {"type": "challenge_vote", "challenge": "ch-1", "judge": None, "verdict": False}, GM)
    assert pt.quests["q.oath"]["status"] == "active"
    items = pt.world["challenges"]["items"]
    assert items["ch-1"]["status"] == "failed" and items["ch-2"]["status"] == "open"
    assert "quest_fail_refused" in kinds(out)


# ====================================================================== EXTRA: exits judged per hero

def test_exit_condition_is_judged_for_every_hero_the_device_controls():
    scenes = [scene("s1"), scene("s2")]
    tr = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in",
           "condition": {"has_item": "key.iron"}}]
    v = make_world(scenes, transitions=tr)
    pt, ctx = start(v, [hero("ann"), hero("bob")], mode="solo")[:2]
    pt = give(pt, "bob", "key.iron")
    ss = pt.scenes["s1"]
    ss.explored = ["1" * len(row) for row in ss.explored]       # the exit is in sight
    view = hero_view(pt, ctx, "ann", controlled=["ann", "bob"])
    ex = next(e for e in view["exits"] if e["transition"] == "t1")
    assert ex["condition_met_by"] == {"ann": False, "bob": True}
    one = next(e for e in hero_view(pt, ctx, "bob", controlled=["bob"])["exits"] if e["transition"] == "t1")
    assert one["condition_met_by"] == {"bob": True}


def test_remove_item_op_schema_round_trips_with_the_from_key():
    from pydantic import TypeAdapter

    from app.game.catalog import Op
    ta = TypeAdapter(Op)
    op = ta.validate_python({"op": "remove_item", "item": "key.iron", "from": "party", "count": 3})
    assert ta.dump_python(op, mode="json") == {"op": "remove_item", "item": "key.iron", "count": 3, "from": "party"}
    assert ta.dump_python(ta.validate_python({"op": "remove_item", "item": "key.iron"}), mode="json")["from"] == "actor"
    with pytest.raises(Exception):
        ta.validate_python({"op": "remove_item", "item": "key.iron", "count": 21})
    with pytest.raises(Exception):
        ta.validate_python({"op": "remove_item", "item": "key.iron", "from": "npc"})
