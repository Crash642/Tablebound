"""Audit 0.3.3 A06: the protection of the last way to an ending (E1) did not look at the conditions of opening lines
(``starts``). The only key was said on a line that opens while a side quest is active; the game master failed that quest,
the line never opened again and no ending was left. The same condition on the ANSWER was always refused."""

from __future__ import annotations

from .world_factory import GM, act, make_world, must, npc, quest, refuse, scene, start

KEY = {"op": "give_item", "item": "key.iron"}
ELDER = {"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}
ALTAR = {"id": "al", "ref": "obj.altar", "cell": {"x": 5, "y": 4}}
WIN = [{"id": "win", "from_scene": "s1", "from_point": "out", "to_scene": "end", "to_point": "in", "two_way": False,
        "condition": {"has_item": "key.iron"}}]
TAKE = {"id": "take", "text": "Take", "ops": [KEY]}
BYE = {"id": "bye", "text": "Leave"}


def talk(first, other, when):
    return {"id": "dlg.e", "kind": "dialogue", "name": "e", "universal": False, "start": "a",
            "starts": [{"condition": when, "node": "b"}],
            "nodes": [{"id": "a", "speaker": "E", "text": "a", "options": first},
                      {"id": "b", "speaker": "E", "text": "b", "options": other}]}


def table(dialogue, *quests):
    v = make_world([scene("s1", placements=[ELDER, ALTAR]), scene("end", role="terminal", outcome="victory")],
                   extra_defs=[*quests, dialogue, npc("npc.elder", ["dlg.e"])],
                   quests=[{"quest": q["id"], "scene": "s1"} for q in quests], transitions=WIN)
    pt, ctx, _ = start(v, mode="gm")
    return pt, ctx


def fail(q):
    return {"type": "gm_quest_fail", "quest": q}


def test_a_quest_that_opens_the_line_with_the_last_key_cannot_be_failed():
    side = quest("q.side", "interact", target="obj.altar", activation="initial")
    pt, ctx = table(talk([BYE], [TAKE, BYE], {"quest_active": "q.side"}), side)
    refuse(pt, ctx, fail("q.side"), "quest_required_for_ending", GM)
    pt.characters["ann"].inventory.append("key.iron")            # the key is had: the line is not needed any more
    must(pt, ctx, fail("q.side"), GM)


def test_a_key_on_a_line_shut_for_good_is_no_key():
    side = quest("q.side", "interact", target="obj.altar", activation="initial")
    paid = quest("q.paid", "flag", flag="never", activation="initial", rewards=[KEY])
    pt, ctx = table(talk([TAKE, BYE], [BYE], {"quest_done": "q.side"}), side, paid)
    assert act(pt, ctx, GM, fail("q.paid")).ok                   # the elder still offers the other key
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 5, 3
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "al", "action": "use"})
    assert pt.quests["q.side"]["status"] == "done"
    refuse(pt, ctx, fail("q.paid"), "quest_required_for_ending", GM)
