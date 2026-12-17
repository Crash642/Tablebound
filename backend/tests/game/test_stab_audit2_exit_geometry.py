"""Audit-2 P3: gathering at an exit follows the map, not the bare Chebyshev distance. Exit and the first hero on
(3,3), the second hero on (2,2), walls on (3,2) and (2,3): the diagonal step cuts a wall corner, so the second
hero is NOT at the exit — the view, the proposal and the commit agree, and the group never travels from there.
The same hero one legal step away (corner open, or orthogonal) counts as gathered."""

from app.game.engine import Actor
from app.game.state import Pos
from app.game.views import hero_view

from .world_factory import hero, make_world, map_def, must, refuse, scene, start

P = Actor.player
TRANS = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]
POINTS = [{"id": "in", "kind": "entry", "cell": {"x": 1, "y": 1}}, {"id": "out", "kind": "exit", "cell": {"x": 3, "y": 3}}]
CORNER = ["......",
          "......",
          "...#..",
          "..#...",
          "......"]
OPEN = ["......"] * 5


def world(mask, bob_at=(2, 2)):
    maps = [map_def("map.hall", mask=mask, points=POINTS), map_def("map.two", points=POINTS)]
    v = make_world([scene("s1"), scene("s2", map_id="map.two")], maps=maps, transitions=TRANS)
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm")
    pt.characters["ann"].pos = Pos(scene="s1", x=3, y=3)
    pt.characters["bob"].pos = Pos(scene="s1", x=bob_at[0], y=bob_at[1])
    pt.turn.active, pt.turn.acted = "ann", False
    return pt, ctx


def exit_view(pt, ctx, who):
    pt2 = pt.model_copy(deep=True)
    pt2.scenes["s1"].explored = ["1" * len(r) for r in pt2.scenes["s1"].explored]
    return hero_view(pt2, ctx, who)["exits"][0]


def test_wall_corner_keeps_the_second_hero_away_from_the_exit():
    pt, ctx = world(CORNER)
    ex = exit_view(pt, ctx, "ann")
    assert ex["party_near"] == ["ann"] and ex["party_far"] == ["bob"]          # the UI shows the same rule
    refuse(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, "party_not_gathered", P("ann"))
    assert pt.scene == "s1"


def test_bob_cannot_start_the_travel_across_the_corner():
    pt, ctx = world(CORNER)
    pt.turn.active = "bob"
    refuse(pt, ctx, {"type": "travel", "hero": "bob", "transition": "t1"}, "too_far", P("bob"))


def test_a_hero_moving_away_across_the_corner_cancels_a_pending_proposal():
    """Proposal made while both stood legally; bob then stands across the wall corner: the commit re-checks."""
    pt, ctx = world(CORNER, bob_at=(3, 4))
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, P("ann"))
    assert pt.pause is not None and pt.pause.awaiting == ["bob"]
    pt.characters["bob"].pos = Pos(scene="s1", x=2, y=2)
    pt, out = must(pt, ctx, {"type": "ack", "hero": "bob", "proposal": pt.pause.data["proposal"]}, P("bob"))
    assert pt.scene == "s1" and "transition_cancelled" in [e.kind for e in out.logs]


def test_open_corner_and_orthogonal_neighbour_count_as_gathered():
    for mask, bob in ((OPEN, (2, 2)), (CORNER, (3, 4)), (CORNER, (4, 4))):
        pt, ctx = world(mask, bob_at=bob)
        ex = exit_view(pt, ctx, "ann")
        assert sorted(ex["party_near"]) == ["ann", "bob"] and ex["party_far"] == [], (mask, bob)
        pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t1"}, P("ann"))
        pt, _ = must(pt, ctx, {"type": "ack", "hero": "bob", "proposal": pt.pause.data["proposal"]}, P("bob"))
        assert pt.scene == "s2"
