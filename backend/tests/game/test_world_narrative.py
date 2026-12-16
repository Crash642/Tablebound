"""M09 — independent narrative points: any/N/all heroes, pause blocks turns and moves, resume at the same
boundary without a new turn, one-shot vs repeat, disconnect/skip, GM/solo variants, missing audio -> text."""

from app.game.engine import Actor
from app.game.world_systems import world_view_fragments

from .world_factory import GM, HOST, hero, kinds, make_world, must, refuse, scene, start

AREA = [{"x": 3, "y": 1, "w": 2, "h": 2}]
TEXTS = {"t.gate": "The gate groans open.", "t.camp": "Smoke rises over the camp."}


def point(id_="gate", who="all", n=1, repeat=False, area=AREA, audio=None, text_id="t.gate"):
    p = {"id": id_, "area": area, "who": who, "n": n, "text_id": text_id, "repeat": repeat}
    if audio:
        p["audio"] = audio
    return p


def two(pt_point, mode="no_gm", heroes=("ann", "bob")):
    v = make_world([scene(narrative=[pt_point])], texts=TEXTS)
    return start(v, [hero(h) for h in heroes], mode=mode)


def test_all_heroes_inside_pauses_blocks_and_resumes_at_same_boundary():
    pt, ctx, _ = two(point(who="all"))
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.pause is None
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, out = must(pt, ctx, {"type": "move", "hero": "bob", "x": 3, "y": 1})
    assert pt.pause.kind == "narrative" and pt.pause.awaiting == ["ann", "bob"]
    assert next(e for e in out.logs if e.kind == "moved").data["stopped"] == "pause"
    frag = world_view_fragments(pt, "public")
    assert frag["narrative"]["text"] == "The gate groans open." and frag["narrative"]["audio"] is None
    left, rnd = pt.turn.movement_left, pt.turn.round
    refuse(pt, ctx, {"type": "move", "hero": "bob", "x": 2, "y": 1}, "paused")
    refuse(pt, ctx, {"type": "end_turn", "hero": "bob"}, "paused")
    pt, _ = must(pt, ctx, {"type": "ack", "hero": "ann"}, Actor.player("ann"))
    assert pt.pause is not None
    pt, out = must(pt, ctx, {"type": "ack", "hero": "bob"}, Actor.player("bob"))
    assert pt.pause is None and "narrative_done" in kinds(out)
    assert pt.turn.active == "bob" and pt.turn.movement_left == left and pt.turn.round == rnd
    assert "turn_started" not in kinds(out)


def test_n_of_group_and_any():
    pt, ctx, _ = two(point(who="n", n=2), heroes=("ann", "bob", "cid"))
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.pause is None
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = must(pt, ctx, {"type": "move", "hero": "bob", "x": 3, "y": 1})
    assert pt.pause is not None and pt.pause.awaiting == ["ann", "bob", "cid"]
    pt, ctx, _ = two(point(who="any"))
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.pause is not None


def test_one_shot_by_default_and_repeat_after_leaving():
    for repeat, expect in ((False, None), (True, "narrative")):
        pt, ctx, _ = two(point(who="any", repeat=repeat), mode="solo", heroes=("ann",))
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
        assert pt.pause.awaiting == ["ann"]                               # solo: the one player
        pt, _ = must(pt, ctx, {"type": "ack", "hero": "ann"})
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})   # inside: never every step
        assert pt.pause is None
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 1, "y": 2})
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
        assert (pt.pause.kind if pt.pause else None) == expect


def test_disconnected_player_does_not_block_forever():
    pt, ctx, _ = two(point(who="any"))
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    pt, _ = must(pt, ctx, {"type": "ack", "hero": "ann"}, Actor.player("ann"))
    refuse(pt, ctx, {"type": "narrative_skip_wait"}, "forbidden", Actor.player("ann"))
    refuse(pt, ctx, {"type": "ack", "hero": "bob"}, "forbidden", Actor.player("ann"))
    pt, out = must(pt, ctx, {"type": "narrative_skip_wait"}, HOST)
    assert pt.pause is None and "narrative_wait_skipped" in kinds(out) and pt.turn.active == "ann"
    refuse(pt, ctx, {"type": "narrative_skip_wait"}, "not_paused", HOST)


def test_gm_acknowledges_in_gm_mode():
    pt, ctx, _ = two(point(who="any"), mode="gm")
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.pause.awaiting == ["gm"]
    refuse(pt, ctx, {"type": "ack", "hero": "ann"}, "not_awaited", Actor.player("ann"))
    pt, _ = must(pt, ctx, {"type": "ack"}, GM)
    assert pt.pause is None


def test_scene_entry_point_pauses_before_the_first_turn_and_missing_audio_never_blocks():
    v = make_world([scene(narrative=[point("camp", area=[], text_id="t.camp", audio="voice.missing.file")])],
                   texts=TEXTS)
    pt, ctx, out = start(v, [hero("ann")], mode="solo")
    assert pt.pause.kind == "narrative" and pt.turn.active is None
    frag = world_view_fragments(pt, "hero", "ann")
    assert frag["narrative"]["text"] == "Smoke rises over the camp." and frag["narrative"]["audio"] == "voice.missing.file"
    pt, out = must(pt, ctx, {"type": "ack", "hero": "ann"})
    assert pt.pause is None and pt.turn.active == "ann" and pt.turn.round == 1


def test_narrative_point_starts_nothing_and_view_shows_no_future_points():
    pt, ctx, _ = two(point(who="any"))
    for role, hid in (("public", None), ("hero", "ann")):
        frag = world_view_fragments(pt, role, hid)
        assert frag["narrative"] is None and "t.gate" not in str(frag) and "gate" not in str(frag)
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert not pt.quests and not pt.flags and not pt.enemy_order
