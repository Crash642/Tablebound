"""Stabilization D26: one spatial rule (§1.3) — a cell's passability comes from the map mask and the object's
blocks_movement for its current state; occupancy is separate; the refusal names the reason; the public view marks
which objects block; legal_moves and the move command agree for every visible cell."""

from app.game.engine import Actor, apply, legal_moves
from app.game.views import public_view

from .world_factory import hero, make_world, must, scene, start

P = Actor.player

LEVER = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "mechanism", "states": ["up", "down"],
         "initial_state": "up", "interactions": [{"action": "pull", "from_states": ["up"], "to_state": "down"}]}
FIRE = {"id": "obj.fire", "kind": "world_object", "name": "Bonfire", "subtype": "environment", "states": ["burning", "out"],
        "initial_state": "burning", "blocks_movement": {"burning": True},
        "interactions": [{"action": "use", "from_states": ["burning"], "to_state": "out"}]}
DOOR = {"id": "obj.door", "kind": "world_object", "name": "Door", "subtype": "door", "states": ["closed", "open"],
        "initial_state": "closed", "blocks_movement": {"closed": True},
        "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open"}]}


def _world():
    v = make_world([scene(placements=[
        {"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 2}},
        {"id": "fire", "ref": "obj.fire", "cell": {"x": 2, "y": 1}},
        {"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 3}}])], extra_defs=[LEVER, FIRE, DOOR])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    return pt, ctx


def _move(pt, ctx, x, y):
    return apply(pt, {"type": "move", "hero": "ann", "x": x, "y": y}, ctx.as_actor(P("ann")))


def test_blocking_follows_the_definition_and_state_and_the_view_shows_it():
    pt, ctx = _world()
    blocks = {o["id"]: o["blocks"] for o in public_view(pt, ctx, [])["objects"]}
    assert blocks == {"lever": False, "fire": True, "door": True}
    legal = {tuple(c) for c in legal_moves(pt, ctx, "ann")}
    assert (2, 2) in legal and (2, 1) not in legal and (2, 3) not in legal
    assert _move(pt, ctx, 2, 1).rejection.code == "object_blocks"
    assert _move(pt, ctx, 2, 3).rejection.code == "object_blocks"
    out = _move(pt, ctx, 2, 2)                                   # a lever's cell is walkable
    assert out.ok, out.rejection


def test_opening_the_door_or_putting_out_the_fire_frees_the_cell():
    pt, ctx = _world()
    pt.characters["ann"].pos = pt.characters["ann"].pos.model_copy(update={"x": 1, "y": 2})
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "door", "action": "open"}, P("ann"))
    assert any(o["id"] == "door" and not o["blocks"] for o in public_view(pt, ctx, [])["objects"])
    if pt.turn.active != "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "bob"}, P("bob"))
    assert (2, 3) in {tuple(c) for c in legal_moves(pt, ctx, "ann")}


def test_occupancy_is_separate_and_named():
    pt, ctx = _world()
    bob = pt.characters["bob"].pos
    out = _move(pt, ctx, bob.x, bob.y)
    assert out.rejection.code == "occupied"


def test_legal_moves_and_the_move_command_agree_on_every_cell():
    pt, ctx = _world()
    legal = {tuple(c) for c in legal_moves(pt, ctx, "ann")}
    m = ctx.version.maps[next(iter(ctx.version.maps))]
    for y in range(m.grid.rows):
        for x in range(m.grid.cols):
            if (x, y) == (pt.characters["ann"].pos.x, pt.characters["ann"].pos.y):
                continue
            assert _move(pt, ctx, x, y).ok == ((x, y) in legal), (x, y)
