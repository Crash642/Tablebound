"""Audit 0.3.3 A08: what a hero hands over in a private conversation (or by a secret answer) is that player's own. The gain
was already kept back; the loss was told to every phone and the shared screen by name, and since 0.3.3 it also stayed
in everybody's journal."""

from __future__ import annotations

from app.game.engine import apply, log_visible
from app.game.views import chronicle_for

from .factory import hero
from .world_factory import make_world, must, npc, scene, start

TALK = {"id": "dlg.e", "kind": "dialogue", "name": "e", "universal": False, "start": "a", "nodes": [
    {"id": "a", "speaker": "Elder", "text": "Well?", "options": [
        {"id": "give", "text": "Give", "ops": [{"op": "remove_item", "item": "key.iron"}, {"op": "give_item", "item": "pot.heal"}]},
        {"id": "bye", "text": "Leave"}]}]}


def hand_over(private):
    v = make_world([scene("s1", placements=[{"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[TALK, npc("npc.elder", ["dlg.e"])])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")])
    pt.characters["ann"].inventory.append("key.iron")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.elder", "private": private})
    s = pt.world["dialogue"]["active"]
    out = apply(pt, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "give"}, ctx)
    assert out.ok and "key.iron" not in out.state.characters["ann"].inventory
    return out


def told(out, viewer):
    return [e.kind for e in out.logs if "item" in e.kind and log_visible(e.audience, viewer)]


def test_the_table_does_not_learn_what_was_handed_over_in_private():
    out = hand_over(True)
    assert told(out, "hero:ann") == ["item_removed", "item_gained"]
    for viewer in ("hero:bob", "public"):
        assert told(out, viewer) == []
        assert not [c for c in chronicle_for(out.state, [viewer]) if "item" in c["kind"]]


def test_an_open_hand_over_is_still_seen_by_everybody():
    assert told(hand_over(False), "hero:bob") == ["item_removed"]
