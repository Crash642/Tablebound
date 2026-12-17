"""Stabilization D23: the adventure's chronicle lives in the playthrough state — meaningful entries with round and
scene, readable after a change of turn, a reconnect or a resume from the saved state; no turn mechanics or enemy
AI internals; private lines only for their owner (neutral copy for the others); bounded."""

import json

from app.game.engine import CHRONICLE_MAX, Actor
from app.game.state import Playthrough
from app.game.views import gm_view, hero_view, public_view

from .test_stab_privacy import ANN, SECRETS, game
from .world_factory import must

P = Actor.player


def test_the_story_survives_turns_and_resume_without_mechanics():
    pt, ctx = game()
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bye"}, ANN)
    if pt.turn.active == "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, ANN)
    kinds = [c["kind"] for c in pt.chronicle]
    assert "started" in kinds and "dialogue_started" in kinds
    assert not {"turn_started", "turn_ended", "end_turn", "enemy_decision", "round_started", "moved"} & set(kinds)
    assert all("round" in c and "scene" in c for c in pt.chronicle)
    again = Playthrough.model_validate(json.loads(pt.model_dump_json()))      # the saved state / reconnect
    assert public_view(again, ctx, [])["chronicle"] == public_view(pt, ctx, [])["chronicle"]


def test_private_lines_reach_only_their_owner():
    pt, ctx = game()
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.g"}, ANN)
    pt, _ = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "bribe"}, ANN)
    text = lambda v: json.dumps(v["chronicle"], ensure_ascii=False)  # noqa: E731
    bob, table = hero_view(pt, ctx, "bob", [], controlled=["bob"]), public_view(pt, ctx, [])
    assert [s for s in SECRETS if s in text(bob)] == [] and [s for s in SECRETS if s in text(table)] == []
    ann = hero_view(pt, ctx, "ann", [], controlled=["ann"])
    assert "bribe" in text(ann) and not any(c["audience"].startswith("others:") for c in ann["chronicle"])
    assert "bribe" in text(gm_view(pt, ctx, []))


def test_the_chronicle_is_bounded():
    pt, ctx = game()
    from app.game.engine import Tx
    tx = Tx(pt, ctx)
    for i in range(CHRONICLE_MAX + 50):
        tx.log("narrate", "all", text=f"line {i}")
    assert len(pt.chronicle) == CHRONICLE_MAX and pt.chronicle[-1]["data"]["text"] == f"line {CHRONICLE_MAX + 49}"
