"""0.3.3 W08 — a second ending the author forgot to connect: the check said nothing as long as ANOTHER ending was reachable,
and at the table that ending simply never came. The same for a passage waiting for a flag nobody sets."""

from __future__ import annotations

import pytest

from app.game import issue_texts
from app.game.catalog import Condition
from app.game.validate import validate_campaign
from app.game.world import Trigger

from .maps_factory import campaign, cat, codes, maps_of, scene, terminal_room, tr, two_rooms

NEW = {"ending_never_reached", "scene_never_reached"}


def _issues(transitions, *, extra=(), kind="story", triggers=()):
    m, _ = two_rooms()
    won, lost, cave = terminal_room(), terminal_room("m.lost"), terminal_room("m.cave")
    scenes = [scene("hall", m, triggers=list(triggers)), scene("won", won, role="terminal", outcome="victory"),
              scene("lost", lost, role="terminal", outcome="defeat")]
    if extra:
        scenes.append(scene("cave", cave))
    c = campaign(scenes, [tr("t1", "hall", "exit", "won", "entry", two_way=False), *transitions, *extra], kind=kind)
    return validate_campaign(c, maps_of(m, won, lost, cave), cat())


def _new(issues):
    return [(i.level, i.code, i.scene) for i in issues if i.code in NEW]


def test_an_ending_without_a_way_is_named_though_another_ending_can_be_reached():
    issues = _issues([])
    assert "terminal_reachable" in codes(issues, "ok") and not codes(issues, "error")
    assert _new(issues) == [("warning", "ending_never_reached", "lost")]


def test_a_flag_nobody_sets_and_a_flag_somebody_sets():
    gated = tr("t2", "hall", "exit", "lost", "entry", two_way=False, condition=Condition(flag="betrayed"))
    assert _new(_issues([gated])) == [("warning", "ending_never_reached", "lost")]
    told = Trigger(id="tale", source="scene_enter", ops=[{"op": "set_flag", "flag": "betrayed"}])
    assert _new(_issues([gated], triggers=[told])) == []


def test_every_scene_connected_is_silent_and_a_forgotten_side_room_is_named():
    way = tr("t2", "hall", "exit", "lost", "entry", two_way=False)
    assert _new(_issues([way])) == []
    into_nowhere = tr("t3", "cave", "entry", "hall", "entry", two_way=False)
    assert _new(_issues([way], extra=[into_nowhere])) == [("warning", "scene_never_reached", "cave")]


def test_a_free_table_needs_no_ways():
    assert _new(_issues([], kind="free_table")) == []


@pytest.mark.parametrize("code", sorted(NEW))
def test_the_author_is_told_in_russian_what_to_do(code):
    text = issue_texts.localize({"level": "warning", "code": code, "message": "x", "scene": "lost", "ref": "lost"}, "ru")["text"]
    assert "переход" in text and "lost" not in text
