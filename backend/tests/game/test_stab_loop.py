"""Stabilization §1.2 / D09 / D37 (group transition: everyone near + everyone agreed) and D08 / D32 (dialogue holds
the turn; a risky answer ends the turn once, when the conversation is over)."""

from app.game.dice import ScriptedRng
from app.game.engine import Actor
from app.game.validate import validate_campaign
from app.game.views import hero_view

from .world_factory import gather, hero, make_world, map_def, must, npc, refuse, scene, start

P = Actor.player
TRANS = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]


def prop(pt) -> dict:
    """Audit-2 P2: a transition answer names the proposal it answers."""
    return {"proposal": pt.pause.data["proposal"]} if pt.pause is not None and pt.pause.kind == "transition" else {}

def world(n_heroes=2, mode="no_gm"):
    v = make_world([scene("s1"), scene("s2")], transitions=TRANS)
    pt, ctx, _ = start(v, [hero(h) for h in ("ann", "bob", "cid", "dan")[:n_heroes]], mode=mode)
    return pt, ctx


def travel(pt, ctx, h="ann"):
    return must(pt, ctx, {"type": "travel", "hero": h, "transition": "t1"}, P(h))


def test_a4_far_hero_blocks_and_is_named_in_the_view():
    pt, ctx = world()
    pt = gather(pt, ctx, "t1", ["ann"])
    out = refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, "party_not_gathered", P("ann"))
    assert "Bob" in out.rejection.message
    pt2 = pt.model_copy(deep=True)
    pt2.scenes["s1"].explored = ["1" * len(r) for r in pt2.scenes["s1"].explored]
    ex = hero_view(pt2, ctx, "ann")["exits"][0]
    assert ex["party_near"] == ["ann"] and ex["party_far"] == ["bob"]


def test_a4_one_agrees_nothing_moves_refusal_cancels_new_proposal_moves_once():
    pt, ctx = world()
    pt = gather(pt, ctx, "t1")
    pt, _ = travel(pt, ctx)
    assert pt.scene == "s1" and pt.pause.awaiting == ["bob"]
    proposal = pt.pause.data["proposal"]
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "bob", "accept": False}, P("bob"))
    assert pt.scene == "s1" and pt.pause is None and {h.pos.scene for h in pt.hero_chars()} == {"s1"}
    pt, _ = travel(pt, ctx)
    assert pt.pause.data["proposal"] != proposal
    # audit-2 P2: an answer without a proposal id or for the declined proposal never applies to the new one
    refuse(pt, ctx, {"type": "ack", "hero": "bob"}, "proposal_required", P("bob"))
    refuse(pt, ctx, {"type": "ack", "hero": "bob", "accept": False}, "proposal_required", P("bob"))
    refuse(pt, ctx, {"type": "ack", "hero": "bob", "proposal": proposal}, "stale_proposal", P("bob"))
    refuse(pt, ctx, {"type": "ack", "hero": "bob", "accept": False, "proposal": proposal}, "stale_proposal", P("bob"))
    refuse(pt, ctx, {**prop(pt), "type": "ack", "hero": "bob", "pause": "t-other"}, "stale_pause", P("bob"))
    assert pt.scene == "s1" and pt.pause.awaiting == ["bob"]
    ok_state, out = must(pt, ctx, {"type": "ack", "hero": "bob", "proposal": pt.pause.data["proposal"]}, P("bob"))
    assert ok_state.scene == "s2" and [e.kind for e in out.logs].count("transition") == 1
    assert [e.kind for e in out.logs].count("scene_entered") == 1
    # duplicate / concurrent second vote on the old state cannot move the group again
    refuse(ok_state, ctx, {**prop(ok_state), "type": "ack", "hero": "bob"}, "not_paused", P("bob"))
    cells = [h.pos.cell() for h in ok_state.hero_chars()]
    assert len(set(cells)) == 2 and all(c is not None for c in cells)


def test_a4_single_hero_needs_only_own_explicit_action_and_four_heroes_all_agree():
    pt, ctx = world(1)
    pt = gather(pt, ctx, "t1")
    pt, _ = travel(pt, ctx)
    assert pt.scene == "s2"
    pt, ctx = world(4)
    pt = gather(pt, ctx, "t1")
    pt, _ = travel(pt, ctx)
    for h in ("bob", "cid"):
        pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": h}, P(h))
        assert pt.scene == "s1"
    refuse(pt, ctx, {**prop(pt), "type": "ack", "hero": "dan"}, "forbidden", P("cid"))    # nobody votes for another hero
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "dan"}, P("dan"))
    assert pt.scene == "s2" and {h.pos.scene for h in pt.hero_chars()} == {"s2"}


def test_a4_dead_hero_is_not_a_voter_and_gm_cannot_vote():
    pt, ctx = world(3, mode="gm")
    pt = pt.model_copy(deep=True)
    pt.characters["cid"].alive = False
    pt.characters["cid"].hp = 0
    pt = gather(pt, ctx, "t1")
    pt, _ = travel(pt, ctx)
    assert pt.pause.awaiting == ["bob"]
    refuse(pt, ctx, {**prop(pt), "type": "ack"}, "forbidden", Actor("gm"))
    pt, _ = must(pt, ctx, {**prop(pt), "type": "ack", "hero": "bob"}, P("bob"))
    assert pt.scene == "s2"


def test_transition_during_open_dialogue_is_refused():
    v = make_world([scene("s1", placements=[{"id": "v", "ref": "npc.v", "cell": {"x": 2, "y": 2}}]), scene("s2")],
                   transitions=TRANS, extra_defs=[npc("npc.v", ["dlg.x"]), {
                       "id": "dlg.x", "kind": "dialogue", "name": "X", "universal": True, "start": "a",
                       "nodes": [{"id": "a", "speaker": "V", "text": "Hi", "options": [{"id": "o", "text": "o"}]}]}])
    pt, ctx, _ = start(v, [hero("ann")], mode="solo")
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.v"}, P("ann"))
    pt = gather(pt, ctx, "t1")
    refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, "dialogue_active", P("ann"))


def test_auto_activation_is_reported_as_played_by_group_consent():
    from app.game.validate import validate_campaign as vc  # noqa: F401
    from .maps_factory import campaign, cat, maps_of, scene as mscene, terminal_room, tr, two_rooms
    m, _ = two_rooms()
    v = terminal_room()
    c = campaign([mscene("hall", m), mscene("vault", v, role="terminal", outcome="victory")],
                 [tr("t1", "hall", "exit", "vault", "entry", two_way=False, activation="auto")])
    iss = validate_campaign(c, maps_of(m, v), cat())
    assert any(i.code == "transition_auto_as_consent" and i.level == "warning" for i in iss)


# ------------------------------------------------------------------ D32 risky answer defers the end of turn

RISKY = {"id": "dlg.r", "kind": "dialogue", "name": "R", "universal": True, "start": "a", "nodes": [
    {"id": "a", "speaker": "V", "text": "Prove it", "options": [
        {"id": "try", "text": "try", "check": {"stat": "intellect", "difficulty": "normal"}, "next": "b"}]},
    {"id": "b", "speaker": "V", "text": "Well done", "options": [{"id": "thanks", "text": "thanks"}]}]}


def test_d32_risky_success_continues_the_talk_then_the_turn_ends_exactly_once():
    rng = ScriptedRng()
    v = make_world([scene("s1", placements=[{"id": "v", "ref": "npc.v", "cell": {"x": 2, "y": 2}}])],
                   extra_defs=[npc("npc.v", ["dlg.r"]), RISKY])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm", rng=rng)
    pt, _ = must(pt, ctx, {"type": "dialogue_start", "hero": "ann", "npc": "s1.v"}, P("ann"))
    rng.push(6, 6)
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 0, "option": "try"}, P("ann"))
    assert pt.turn.active == "ann" and pt.turn.acted and pt.world["dialogue"]["active"]["node"] == "b"
    assert "turn_ended" not in [e.kind for e in out.logs]
    refuse(pt, ctx, {"type": "end_turn", "hero": "ann"}, "dialogue_active", P("ann"))
    pt, out = must(pt, ctx, {"type": "dialogue_choose", "session": "dlg-1", "step": 1, "option": "thanks"}, P("ann"))
    assert [e.kind for e in out.logs].count("turn_ended") == 1 and pt.turn.active == "bob"
