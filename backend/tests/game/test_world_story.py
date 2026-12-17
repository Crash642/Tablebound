"""V3-style prepared story on the real reducer: two linked scenes, a narrative point (pause) independent from a
game trigger (drop), a story NPC dialogue activating a reachable quest, a skipped side quest, a private
motive, and returning never duplicates rewards or drops."""

import json

from app.game.engine import Actor
from app.game.views import hero_view, public_view

from .world_factory import gather, hero, make_world, map_def, must, npc, quest, scene, start

P = Actor.player
PTS = [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 2}}, {"id": "out", "kind": "exit", "cell": {"x": 4, "y": 2}}]
TALK = {"id": "dlg.elder", "kind": "dialogue", "name": "Elder", "universal": False, "start": "a", "nodes": [
    {"id": "a", "speaker": "Elder", "text": "The relic lies beyond the gate.", "options": [
        {"id": "help", "text": "We will bring it.", "ops": [{"op": "start_quest", "quest": "q.relic"}]},
        {"id": "no", "text": "Not today."}]}]}
DEFS = [TALK, npc("npc.elder", ["dlg.elder"], campaign_bound=True),
        quest("q.relic", "collect", target="key.iron", rewards=[{"op": "give_item", "item": "gear.amulet"}]),
        quest("q.side", "flag", flag="never", activation="initial"),
        quest("q.greed", "flag", flag="never", secret=True, activation="initial")]



def prop(pt) -> dict:
    """Audit-2 P2: a transition answer names the proposal it answers."""
    return {"proposal": pt.pause.data["proposal"]} if pt.pause is not None and pt.pause.kind == "transition" else {}

def test_v3_prepared_story_two_scenes():
    s1 = scene("s1", placements=[{"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 1}}],
               narrative=[{"id": "gate", "area": [{"x": 3, "y": 2, "w": 1, "h": 1}], "text_id": "t.gate"}])
    s2 = scene("s2", placements=[{"id": "relic", "ref": "key.iron", "cell": {"x": 2, "y": 2}}],
               triggers=[{"id": "drop", "source": "scene_enter", "ops": [{"op": "give_item", "item": "pot.heal"}]}])
    v = make_world([s1, s2], extra_defs=DEFS, maps=[map_def(points=PTS)], texts={"t.gate": "Wind howls."},
                   transitions=[{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2",
                                 "to_point": "in"}],
                   quests=[{"quest": "q.side"}, {"quest": "q.greed", "assigned_to": "hero_slot", "hero_slot": 1}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm")
    assert "q.relic" not in pt.quests                                  # not before its activation moment
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder"}, P("ann"))
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "help"}, P("ann"))
    assert pt.quests["q.relic"]["status"] == "active"
    pt, _ = must(pt, ctx, {"type": "quest_abandon", "quest": "q.side"}, P("bob"))        # conscious skip
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2}, P("ann"))
    assert pt.pause.kind == "narrative" and not pt.flags                 # narration only, no game effect
    for h in ("ann", "bob"):
        pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": h}, P(h))
    pt = gather(pt, ctx, "t1")                     # §1.2: the whole group at the exit, everyone agrees
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, P("ann"))
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "bob"}, P("bob"))
    assert pt.scene == "s2" and pt.characters["ann"].inventory.count("pot.heal") == 1      # trigger drop
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, P("ann"))
    pt, _ = must(pt, ctx, {"type": "take_item", "hero": "bob", "object": "relic"}, P("bob"))
    assert pt.quests["q.relic"]["status"] == "done" and "gear.amulet" in pt.characters["bob"].inventory
    # back to s1 and into s2 again: nothing is granted twice
    pt = gather(pt, ctx, "t1")
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "bob", "transition": "t1"}, P("bob"))
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "ann"}, P("ann"))
    assert pt.scene == "s1"
    while pt.turn.active != "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": pt.turn.active}, P(pt.turn.active))
    ann = pt.characters["ann"]
    if ann.pos.cell() != (3, 2) and max(abs(ann.pos.x - 4), abs(ann.pos.y - 2)) > 1:
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2}, P("ann"))
    assert pt.pause is None                                              # the narrative point was one-shot
    pt = gather(pt, ctx, "t1")
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, P("ann"))
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "bob"}, P("bob"))
    everyone = [c for h in ("ann", "bob") for c in pt.characters[h].inventory]
    assert everyone.count("pot.heal") == 1 and everyone.count("gear.amulet") + sum(
        1 for h in ("ann", "bob") if pt.characters[h].equipped.get("accessory") == "gear.amulet") == 1
    # the private motive stays with bob
    assert "q.greed" not in json.dumps(public_view(pt, ctx)) + json.dumps(hero_view(pt, ctx, "ann"))
    assert "q.greed" in json.dumps(hero_view(pt, ctx, "bob"))
