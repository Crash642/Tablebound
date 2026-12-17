"""Stabilization D24/D25/D30: an object's action says what it does (from its ops, no invented effects, no spoilers),
the result is reported — what visibly changed (a door that opened up), the effect that happened, or that nothing
visible happened — and the second hero at a used campfire is offered what the state really allows."""

from app.game.engine import Actor, hero_actions, interaction_options

from .world_factory import hero, make_world, must, scene, start

P = Actor.player

FIRE = {"id": "obj.fire", "kind": "world_object", "name": "Campfire", "subtype": "environment", "states": ["ready", "used"],
        "initial_state": "ready", "interactions": [{"action": "use", "from_states": ["ready"], "to_state": "used",
                                                    "ops": [{"op": "heal", "amount": 2, "target": "party"}]}]}
LEVER = {"id": "obj.lever", "kind": "world_object", "name": "Lever", "subtype": "mechanism", "states": ["up", "down"],
         "initial_state": "up", "interactions": [{"action": "pull", "from_states": ["up"], "to_state": "down",
                                                  "ops": [{"op": "set_flag", "flag": "gate.free", "value": True}]}]}
DUD = {"id": "obj.dud", "kind": "world_object", "name": "Old crank", "subtype": "mechanism", "states": ["idle"],
       "initial_state": "idle", "interactions": [{"action": "use", "ops": [{"op": "set_flag", "flag": "x.dud", "value": True}]}]}
GATE = {"id": "obj.gate", "kind": "world_object", "name": "Gate", "subtype": "door", "states": ["closed", "open"],
        "initial_state": "closed", "interactions": [{"action": "open", "from_states": ["closed"], "to_state": "open",
                                                     "condition": {"flag": "gate.free"}}]}


def _world():
    v = make_world([scene(placements=[
        {"id": "fire", "ref": "obj.fire", "cell": {"x": 2, "y": 2}},
        {"id": "lever", "ref": "obj.lever", "cell": {"x": 2, "y": 1}},
        {"id": "dud", "ref": "obj.dud", "cell": {"x": 1, "y": 1}},
        {"id": "gate", "ref": "obj.gate", "cell": {"x": 3, "y": 2}}])], extra_defs=[FIRE, LEVER, DUD, GATE])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="solo")
    return pt, ctx


def _result(out):
    return [e.data for e in out.logs if e.kind == "interaction_result"][0]


def test_d24_the_campfire_says_it_heals_the_party_and_reports_it():
    pt, ctx = _world()
    use = next(a for a in interaction_options(pt, ctx, "ann", "fire") if a["action"] == "use")
    assert use["effects"] == [{"kind": "heal", "amount": 2, "target": "party"}] and use["spent"] is False
    pt.characters["ann"].hp -= 3
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "fire", "action": "use"}, P("ann"))
    r = _result(out)
    assert r["nothing_visible"] is False and r["effects"]


def test_d25_the_second_hero_at_a_used_campfire_gets_no_impossible_action():
    pt, ctx = _world()
    pt, _ = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "fire", "action": "use"}, P("ann"))
    if pt.turn.active == "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, P("ann"))
    acts = hero_actions(pt, ctx, "bob")["objects"]["fire"]["interactions"]
    # manual test round 2 (P8): a disabled button says why — the campfire's use is "already done" (shown disabled
    # with that reason, never offered as possible); an action that does not exist in this state stays hidden
    assert [a["reason"] for a in acts if a["action"] == "use"] == ["already_done"]
    assert all(not a["available"] for a in acts)
    assert not any(a["action"] == "search" for a in acts)


def test_d30_a_lever_reports_the_gate_it_opened_up_and_a_dud_reports_nothing_visible():
    pt, ctx = _world()
    assert next(a for a in interaction_options(pt, ctx, "ann", "lever") if a["action"] == "pull")["effects"] == \
        [{"kind": "mechanism"}]
    pt.characters["ann"].pos = pt.characters["ann"].pos.model_copy(update={"x": 2, "y": 2})
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "lever", "action": "pull"}, P("ann"))
    r = _result(out)
    assert r["changed"] == ["gate"] and r["nothing_visible"] is False
    assert "gate.free" not in str(r)                                   # no flag names reach the table
    if pt.turn.active == "ann":
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"}, P("ann"))
    pt.characters["bob"].pos = pt.characters["bob"].pos.model_copy(update={"x": 1, "y": 2})
    pt, out = must(pt, ctx, {"type": "interact", "hero": "bob", "object": "dud", "action": "use"}, P("bob"))
    assert _result(out)["nothing_visible"] is True
