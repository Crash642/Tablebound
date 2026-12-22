"""Audit 0.3.3 A03: an opening line (``starts``) whose condition names a SECRET quest opened for every hero, in an open
conversation, on the shared screen — an answer with the same condition is seen and chosen only by the owner."""

from __future__ import annotations

import json

import pytest

from app.game.engine import log_visible
from app.game.views import hero_view, public_view

from .factory import hero
from .world_factory import make_world, must, npc, quest, scene, start

SECRET = "I know whom you serve."
TALK = {"id": "dlg.e", "kind": "dialogue", "name": "e", "universal": False, "start": "a",
        "starts": [{"condition": {"quest_active": "q.s"}, "node": "b"}],
        "nodes": [{"id": "a", "speaker": "Elder", "text": "Good day.", "options": [{"id": "bye", "text": "Leave"}]},
                  {"id": "b", "speaker": "Elder", "text": SECRET, "options": [{"id": "bye", "text": "Leave"}]}]}


def table(mode="no_gm", heroes=("ann", "bob")):
    v = make_world([scene("s1", placements=[{"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}},
                                            {"id": "al", "ref": "obj.altar", "cell": {"x": 5, "y": 4}}],
                          triggers=[{"id": "t", "source": "scene_enter", "ops": [{"op": "start_quest", "quest": "q.s"}]}])],
                   extra_defs=[quest("q.s", "interact", target="obj.altar", secret=True), TALK, npc("npc.elder", ["dlg.e"])],
                   quests=[{"quest": "q.s", "scene": "s1"}])
    pt, ctx, _ = start(v, [hero(h) for h in heroes], mode=mode)
    assert pt.quests["q.s"]["secret"] and pt.quests["q.s"]["hero"] == "ann"
    return pt, ctx


def talk(pt, ctx, who):
    pt.turn.active = who
    for h in pt.heroes:
        pt.characters[h].pos.x, pt.characters[h].pos.y = (1, 2) if h == who else (1, 5)
    return must(pt, ctx, {"type": "dialogue_start", "hero": who, "npc": "s1.elder"})


def test_nobody_else_is_met_with_the_line_of_the_secret():
    pt, ctx = table()
    pt, _ = talk(pt, ctx, "bob")
    s = pt.world["dialogue"]["active"]
    assert s["node"] == "a" and not s["private"]


def test_the_owner_hears_it_in_private():
    pt, ctx = table()
    pt, out = talk(pt, ctx, "ann")
    s = pt.world["dialogue"]["active"]
    assert s["node"] == "b" and s["private"]
    assert SECRET in json.dumps(hero_view(pt, ctx, "ann"), ensure_ascii=False)
    for v in (hero_view(pt, ctx, "bob"), public_view(pt, ctx)):
        assert SECRET not in json.dumps(v, ensure_ascii=False)
        assert v["world"]["dialogue_busy"]["hero"] == "ann"
    assert not [e for e in out.logs if e.kind == "dialogue_started" and log_visible(e.audience, "hero:bob")]


@pytest.mark.parametrize("who", ["ann"])
def test_alone_at_the_computer_the_line_is_simply_heard(who):
    pt, ctx = table("solo", [who])
    pt, _ = talk(pt, ctx, who)
    assert pt.world["dialogue"]["active"]["node"] == "b"
