"""M10 — dialogue with and without mechanics, condition vs check vs ops, first valid choice, private answer
protection, GM on behalf of the party, universal pool excludes campaign-bound dialogue."""

from app.game.catalog import Catalog
from app.game.dialogue import universal_dialogues
from app.game.dice import ScriptedRng
from app.game.engine import Actor, build_catalog
from app.game.world_systems import world_view_fragments

from .world_factory import GM, hero, kinds, make_world, must, npc, quest, refuse, scene, start

ANN, BOB = Actor.player("ann"), Actor.player("bob")


def opt(id_, text=None, **kw):
    return {"id": id_, "text": text or id_, **kw}


CHAT = {"id": "dlg.chat", "kind": "dialogue", "name": "Chat", "universal": True, "start": "n1", "nodes": [
    {"id": "n1", "speaker": "Villager", "text": "Hello, traveller.", "options": [
        opt("bye"),
        opt("gossip", ops=[{"op": "set_flag", "flag": "gossip"}], next="n2"),
        opt("key", condition={"has_item": "key.iron"}, ops=[{"op": "set_flag", "flag": "key_shown"}]),
        opt("bluff", check={"stat": "intellect", "difficulty": "normal"},
            ops=[{"op": "give_item", "item": "pot.heal"}], fail_ops=[{"op": "damage", "amount": 1, "target": "self"}]),
        opt("bribe", condition={"quest_active": "q.greed"}, ops=[{"op": "set_flag", "flag": "bribed"}]),
    ]},
    {"id": "n2", "speaker": "Villager", "text": "They say the crypt is open.", "options": [opt("thanks")]},
]}
BOSS = {"id": "dlg.boss", "kind": "dialogue", "name": "Boss talk", "universal": False, "start": "a",
        "nodes": [{"id": "a", "speaker": "Lich", "text": "Kneel.", "options": [opt("no")]}]}
LORE = {"id": "dlg.lore", "kind": "dialogue", "name": "Lore", "universal": True, "start": "a",
        "nodes": [{"id": "a", "speaker": "Lich", "text": "Old tales.", "options": [opt("ok")]}]}
GREED = quest("q.greed", "flag", flag="never", secret=True, activation="initial")
DEFS = [CHAT, BOSS, LORE, GREED, npc("npc.villager", ["dlg.chat"]),
        npc("npc.lich", ["dlg.boss", "dlg.lore"], campaign_bound=True)]
VIL = {"id": "vil", "ref": "npc.villager", "cell": {"x": 2, "y": 2}}


def game(mode="solo", heroes=("ann",), rng=None, secret_slot=None):
    qs = [{"quest": "q.greed", "assigned_to": "hero_slot", "hero_slot": secret_slot}] if secret_slot is not None else []
    v = make_world([scene(placements=[VIL])], extra_defs=DEFS, quests=qs)
    return start(v, [hero(h) for h in heroes], mode=mode, rng=rng)[:2]


def choose(step, option, session="dlg-1"):
    return {"type": "dialogue_choose", "session": session, "step": step, "option": option}


def test_plain_dialogue_without_mechanics_does_not_end_the_turn():
    pt, ctx = game()
    pt, out = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"})
    frag = world_view_fragments(pt, "hero", "ann")["dialogue"]
    assert frag["text"] == "Hello, traveller." and [o["id"] for o in frag["options"]] == ["bye", "gossip", "key", "bluff"]
    pt, out = must(pt, ctx, choose(0, "bye"))
    assert "dialogue_ended" in kinds(out) and pt.world["dialogue"]["active"] is None
    assert pt.turn.active == "ann" and not pt.turn.acted and not pt.flags


def test_ops_condition_and_stale_choice():
    pt, ctx = game()
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"})
    refuse(pt, ctx, choose(0, "key"), "option_unavailable")
    pt, _ = must(pt, ctx, choose(0, "gossip"))
    assert pt.flags["gossip"] and pt.world["dialogue"]["active"]["node"] == "n2"
    refuse(pt, ctx, choose(0, "gossip"), "stale_choice")          # a second / old choice never applies twice
    pt2 = pt.model_copy(deep=True)
    pt2.world["dialogue"]["active"] = None
    pt2.characters["ann"].inventory.append("key.iron")
    pt2, _ = must(pt2, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"})
    pt2, _ = must(pt2, ctx, choose(0, "key", "dlg-2"))
    assert pt2.flags["key_shown"]


def test_risky_option_is_a_meaningful_check_that_ends_the_turn():
    for faces, success in (((6, 6), True), ((1, 1), False)):
        rng = ScriptedRng()
        pt, ctx = game(mode="no_gm", heroes=("ann", "bob"), rng=rng)
        pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"})
        rng.push(*faces)
        pt, out = must(pt, ctx, choose(0, "bluff"))
        assert "check" in kinds(out) and pt.turn.active == "bob"
        ann = pt.characters["ann"]
        if success:
            assert "pot.heal" in ann.inventory and pt.world["dialogue"]["active"] is None   # no next -> finished
        else:
            assert ann.hp == ann.max_hp - 1 and pt.world["dialogue"]["active"] is None


def test_open_dialogue_blocks_end_turn_and_cannot_be_taken_over():
    # Stabilization D08/D32 (owner's playtest): ending the turn with an open conversation and answering it from
    # another phone used to be allowed; the conversation is now finished/left by its own hero first.
    pt, ctx = game(mode="no_gm", heroes=("ann", "bob"))
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"}, ANN)
    refuse(pt, ctx, {"type": "end_turn", "hero": "ann"}, "dialogue_active", ANN)
    refuse(pt, ctx, {"type": "move", "hero": "ann", "x": 1, "y": 3}, "dialogue_active", ANN)
    refuse(pt, ctx, choose(0, "gossip"), "forbidden", BOB)
    pt, _ = must(pt, ctx, choose(0, "gossip"), ANN)
    pt, _ = must(pt, ctx, {"type": "dialogue_leave", "session": "dlg-1"}, ANN)
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, ANN)
    assert pt.turn.active == "bob"


def test_first_valid_choice_wins_between_gm_and_player():
    pt, ctx = game(mode="gm", heroes=("ann", "bob"))
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"}, GM)
    a, _ = must(pt, ctx, choose(0, "gossip"), GM)              # GM answers for the party
    refuse(a, ctx, choose(0, "bye"), "stale_choice", ANN)
    b, _ = must(pt, ctx, choose(0, "bye"), ANN)                # (other order) the player first
    refuse(b, ctx, choose(0, "gossip"), "stale_choice", GM)
    assert a.flags.get("gossip") and not b.flags.get("gossip")


def test_private_dialogue_only_the_hero_answers_and_others_do_not_see_it():
    pt, ctx = game(mode="gm", heroes=("ann", "bob"))
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil", "private": True}, "forbidden", GM)
    pt, out = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil", "private": True}, ANN)
    assert all(e.audience == "hero:ann" for e in out.logs if e.kind.startswith("dialogue"))
    refuse(pt, ctx, choose(0, "gossip"), "forbidden", GM)
    refuse(pt, ctx, choose(0, "gossip"), "forbidden", BOB)
    assert world_view_fragments(pt, "public")["dialogue"] is None
    assert world_view_fragments(pt, "hero", "bob")["dialogue"] is None
    assert world_view_fragments(pt, "hero", "ann")["dialogue"]["private"]
    pt, _ = must(pt, ctx, choose(0, "gossip"), ANN)


def test_secret_option_only_for_the_motive_owner_never_for_gm():
    pt, ctx = game(mode="gm", heroes=("ann", "bob"), secret_slot=1)        # bob owns q.greed
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"}, ANN)
    for role, hid in (("public", None), ("hero", "ann"), ("hero", "bob")):
        assert "bribe" not in str(world_view_fragments(pt, role, hid)["dialogue"])
    refuse(pt, ctx, choose(0, "bribe"), "unknown_option", ANN)
    pt, _ = must(pt, ctx, choose(0, "bye"), ANN)
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, GM)
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "bob", "npc": "s1.vil"}, BOB)
    assert "bribe" in str(world_view_fragments(pt, "hero", "bob")["dialogue"])
    assert "bribe" not in str(world_view_fragments(pt, "public")["dialogue"])
    refuse(pt, ctx, choose(0, "bribe", "dlg-2"), "forbidden", GM)
    pt, _ = must(pt, ctx, choose(0, "bribe", "dlg-2"), BOB)
    assert pt.flags["bribed"]


def test_dialogue_drives_quest_objective_and_dialogue_trigger():
    q = quest("q.talk", "dialogue", target="dlg.chat", flag="gossip", activation="initial")
    trig = {"id": "after-gossip", "source": "dialogue", "object_id": "dlg.chat:gossip",
            "ops": [{"op": "set_flag", "flag": "rumour_spread"}]}
    v = make_world([scene(placements=[VIL], triggers=[trig])], extra_defs=DEFS + [q], quests=[{"quest": "q.talk"}])
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"})
    pt, _ = must(pt, ctx, choose(0, "gossip"))
    assert pt.quests["q.talk"]["status"] == "done" and pt.flags["rumour_spread"]


def test_universal_pool_excludes_campaign_bound_dialogue():
    v = make_world(extra_defs=DEFS)
    pool = universal_dialogues(build_catalog(v))
    assert "dlg.chat" in pool and "dlg.boss" not in pool and "dlg.lore" not in pool
    assert universal_dialogues(Catalog()) == []


def test_start_requires_adjacent_visible_npc_with_that_dialogue():
    pt, ctx = game()
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil", "dialogue": "dlg.boss"}, "no_dialogue")
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.nobody"}, "unknown_target")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    refuse(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.vil"}, "too_far")


def test_a_dialogue_gives_a_portable_story_object():
    """A token of trust handed over in a conversation (a portable world object, not an item) reaches the
    inventory — the same as taking it from the map — so a passage that needs it opens."""
    token = {"id": "obj.token", "kind": "world_object", "name": "Token", "subtype": "story_object", "portable": True,
             "interactions": [{"action": "take"}]}
    statue = {"id": "obj.statue", "kind": "world_object", "name": "Statue", "subtype": "environment"}
    gift = {"id": "dlg.gift", "kind": "dialogue", "name": "Gift", "start": "a", "nodes": [
        {"id": "a", "speaker": "Envoy", "text": "Take this.", "options": [
            opt("take", ops=[{"op": "give_item", "item": "obj.token"}]),
            opt("statue", ops=[{"op": "give_item", "item": "obj.statue"}])]}]}
    v = make_world([scene(placements=[{"id": "env", "ref": "npc.envoy", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[token, statue, gift, npc("npc.envoy", ["dlg.gift"])])
    pt, ctx = start(v, [hero("ann")])[:2]
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.env"})
    pt, _ = must(pt, ctx, choose(0, "take"))
    assert "obj.token" in pt.characters["ann"].inventory
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.env"})
    pt, _ = must(pt, ctx, choose(0, "statue", "dlg-2"))
    assert "obj.statue" not in pt.characters["ann"].inventory      # a fixed object is never carried
