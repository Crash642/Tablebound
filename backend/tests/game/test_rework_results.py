"""0.3.0 rework §2: every action has an explained, server-confirmed result.

U07 — a closed answer says why (item / stat / known quest / «not yet»), never a hidden flag or someone's secret.
U32 — a failed risky answer can lead to the NPC's reaction (``fail_next``) instead of a silent dead end.
U15/U06 — «read»/«search» carry the author's text; a failed check carries its own failure text.
U08 — the journal shows the quest's description, a hint while active and what the completion changed.
U11 — a spent one-time search is refused by the server, also on a repeated command.
U18 — the view lists the fixed combat order (heroes, then the visible engaged enemies).
"""

from app.game.dice import ScriptedRng
from app.game.engine import Actor
from app.game.views import hero_view
from app.game.world_systems import world_view_fragments

from .world_factory import hero, kinds, make_world, must, npc, quest, refuse, scene, start


def opt(id_, text=None, **kw):
    return {"id": id_, "text": text or id_, **kw}


TALK = {"id": "dlg.gate", "kind": "dialogue", "name": "Gate", "universal": False, "start": "n1", "nodes": [
    {"id": "n1", "speaker": "Guard", "text": "Halt.", "options": [
        opt("key", condition={"has_item": "key.iron"}, next="n2"),
        opt("strong", condition={"stat_at_least": {"strength": 8}}),
        opt("quest", condition={"quest_done": "q.known"}),
        opt("hidden", condition={"flag": "secret_flag"}),
        opt("gone", condition={"flag_absent": "door_open"}),
        opt("bluff", check={"stat": "intellect", "difficulty": "normal"}, next="n2", fail_next="angry"),
    ]},
    {"id": "n2", "speaker": "Guard", "text": "Pass.", "options": [opt("thanks")]},
    {"id": "angry", "speaker": "Guard", "text": "Liar. The gate stays shut — find another way.", "options": [opt("leave")]},
]}
KNOWN = quest("q.known", "flag", flag="never", activation="initial")
GUARD = {"id": "guard", "ref": "npc.guard", "cell": {"x": 2, "y": 2}}


def test_closed_answers_explain_why_without_leaking_flags():
    v = make_world([scene(placements=[GUARD])], extra_defs=[TALK, KNOWN, npc("npc.guard", ["dlg.gate"])],
                   quests=[{"quest": "q.known"}])
    pt, ctx, _ = start(v, mode="solo")
    pt.flags["door_open"] = True
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.guard"})
    opts = {o["id"]: o for o in world_view_fragments(pt, "hero", "ann")["dialogue"]["options"]}
    assert opts["key"]["reason"]["code"] == "needs_item" and opts["key"]["reason"]["item"]
    assert opts["strong"]["reason"] == {"code": "needs_stat", "stat": "strength", "value": 8}
    assert opts["quest"]["reason"]["code"] == "needs_quest_done" and opts["quest"]["reason"]["quest"]
    assert opts["hidden"]["reason"] == {"code": "not_yet"}           # a hidden flag is never named
    assert opts["gone"]["reason"] == {"code": "no_longer"}
    assert opts["bluff"]["available"] and opts["bluff"]["reason"] is None
    assert opts["bluff"]["stat"] == "intellect" and opts["bluff"]["difficulty"] == "normal"


def test_failed_risky_answer_goes_to_the_npc_reaction():
    v = make_world([scene(placements=[GUARD])], extra_defs=[TALK, KNOWN, npc("npc.guard", ["dlg.gate"])],
                   quests=[{"quest": "q.known"}])
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng([1, 1]))
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.guard"})
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bluff"})
    d = world_view_fragments(pt, "hero", "ann")["dialogue"]
    assert d is not None and d["text"].startswith("Liar"), "the failure is explained by the NPC, the talk goes on"
    tried = {o["id"]: o for o in d["options"]}
    assert "leave" in tried
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "leave"})
    assert "dialogue_ended" in kinds(out)


READ = {"id": "obj.stone", "kind": "world_object", "name": "Stone", "subtype": "story_object", "flavor": "Moss-grown.",
        "states": ["stuck", "moved"], "initial_state": "stuck",
        "interactions": [{"action": "read", "text": "TURN BACK"},
                         {"action": "search", "text": "A coin under the stone.",
                          "ops": [{"op": "give_item", "item": "pot.heal"}]},
                         {"action": "force", "check": {"stat": "strength", "difficulty": "hard"},
                          "fail_text": "It does not move. Someone stronger might.", "to_state": "moved"}]}


def test_read_and_search_carry_text_and_search_is_once():
    v = make_world([scene(placements=[{"id": "st", "ref": "obj.stone", "cell": {"x": 2, "y": 2}}])], extra_defs=[READ])
    pt, ctx, _ = start(v, mode="solo")
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "st", "action": "read"})
    res = [e for e in out.logs if e.kind == "interaction_result"][0]
    assert res.data["text"] == "TURN BACK" and res.data["nothing_visible"] is False
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "st", "action": "read"})   # repeatable
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "st", "action": "search"})
    assert pt.characters["ann"].inventory.count("pot.heal") == 1
    for _ in range(3):        # ten fast taps / a repeated command: refused by the server, one reward only
        refuse(pt, ctx, {"type": "interact", "hero": "ann", "object": "st", "action": "search"}, "already_done")
    acts = {a["action"]: a for a in hero_view(pt, ctx, "ann")["objects"][0]["actions"]}
    assert acts["search"]["reason"] == "already_done" and acts["read"]["available"]


def test_failed_check_has_the_author_failure_text():
    v = make_world([scene(placements=[{"id": "st", "ref": "obj.stone", "cell": {"x": 2, "y": 2}}])], extra_defs=[READ])
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng([1, 1]))
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "st", "action": "force"})
    failed = [e for e in out.logs if e.kind == "interact_failed"][0]
    assert failed.data["text"].startswith("It does not move")


def test_quest_journal_has_description_hint_and_result():
    q = quest("q.find", "flag", flag="found", activation="initial")
    q.update(flavor="The miller's daughter vanished at the fair.", hint="Ask the melon seller near the gate.",
             done_text="The daughter is home; the miller owes you.", optional=False)
    v = make_world([scene()], extra_defs=[q], quests=[{"quest": "q.find"}])
    pt, ctx, _ = start(v, mode="solo")
    jq = hero_view(pt, ctx, "ann")["quests"][0]
    assert jq["description"].startswith("The miller") and jq["hint"].startswith("Ask") and "done_text" not in jq
    assert jq["optional"] is False
    pt.quests["q.find"]["status"] = "done"
    jq = hero_view(pt, ctx, "ann")["quests"][0]
    assert jq["done_text"].startswith("The daughter") and "hint" not in jq


def test_combat_order_lists_heroes_then_visible_engaged_enemies():
    v = make_world([scene(placements=[{"id": "g", "ref": "en.goblin", "cell": {"x": 3, "y": 2}}])])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    view = hero_view(pt, ctx, "ann")
    if pt.combat:
        order = view["turn"]["order"]
        assert [o["side"] for o in order][:2] == ["hero", "hero"]
        assert all(o["side"] == "enemy" for o in order[2:])
    else:
        assert "order" not in view["turn"]
