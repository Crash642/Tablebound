"""Audit 0.3.3 A07: the check of a campaign took every answer behind an opening line (``starts``) for available at any
time. A key said on a line that never opens, and a key on the first line that a later line shuts, both passed as
«an ending can be reached»."""

from __future__ import annotations

import pytest

from app.game.engine import build_catalog
from app.game.validate import validate_campaign

from .world_factory import make_world, npc, quest, scene

TAKE = {"id": "take", "text": "Take", "ops": [{"op": "give_item", "item": "key.iron"}]}
BYE = {"id": "bye", "text": "Leave"}


def found(first, other, when, level="error"):
    side = quest("q.side", "interact", target="obj.altar", activation="initial")
    talk = {"id": "dlg.e", "kind": "dialogue", "name": "e", "universal": False, "start": "a",
            "starts": [{"condition": when, "node": "b"}],
            "nodes": [{"id": "a", "speaker": "E", "text": "a", "options": first},
                      {"id": "b", "speaker": "E", "text": "b", "options": other}]}
    v = make_world([scene("s1", placements=[{"id": "elder", "ref": "npc.elder", "cell": {"x": 2, "y": 2}},
                                            {"id": "al", "ref": "obj.altar", "cell": {"x": 5, "y": 4}}]),
                    scene("end", role="terminal", outcome="victory")],
                   extra_defs=[side, talk, npc("npc.elder", ["dlg.e"])], quests=[{"quest": "q.side", "scene": "s1"}],
                   transitions=[{"id": "win", "from_scene": "s1", "from_point": "out", "to_scene": "end", "to_point": "in",
                                 "two_way": False, "condition": {"has_item": "key.iron"}}])
    c = v.campaign.model_copy(update={"start_point": "in"})
    return {i.code for i in validate_campaign(c, v.maps, build_catalog(v)) if i.level == level}


def test_a_line_that_never_opens_gives_nothing():
    assert "no_terminal_reachable" in found([BYE], [TAKE, BYE], {"flag": "never.set"})


def test_the_author_is_told_about_a_line_that_shuts_the_one_with_the_key():
    assert "dialogue_line_shuts_gain" in found([TAKE, BYE], [BYE], {"quest_done": "q.side"}, "warning")


@pytest.mark.parametrize("first,other,when", [
    ([BYE], [TAKE, BYE], {"quest_done": "q.side"}),                   # the thanks after the errand
    ([TAKE, BYE], [TAKE, BYE], {"quest_done": "q.side"}),             # both lines offer it
    ([TAKE, BYE], [BYE], {"quest_active": "q.side"}),                 # shut only while the errand lasts
    ([dict(TAKE, next="b"), BYE], [BYE], {"has_item": "key.iron"}),   # the usual «you already have it»
])
def test_lines_that_lose_nothing_are_accepted(first, other, when):
    assert found(first, other, when) == set()
    assert "dialogue_line_shuts_gain" not in found(first, other, when, "warning")
