"""M08 — typed triggers: area / object / scene entry / flag / turn / round / quest / dialogue, deterministic
order, once semantics, legal spawn only, GM manual trigger respecting context and once, no duplicate firing."""

from app.game.engine import Actor

from .world_factory import GM, hero, kinds, make_world, must, refuse, scene, start

R = lambda x, y, w=1, h=1: {"x": x, "y": y, "w": w, "h": h}  # noqa: E731


def trig(id_, source, ops, **kw):
    return {"id": id_, "source": source, "ops": ops, **kw}


def flag(name):
    return [{"op": "set_flag", "flag": name}]


def fired(out):
    return [e.data["trigger"] for e in out.logs if e.kind == "trigger_fired"]


def test_area_trigger_fires_on_entering_once_and_order_is_deterministic():
    ts = [trig("b", "area", flag("b"), area=[R(3, 2, 2, 1)], order=1),
          trig("a", "area", flag("a"), area=[R(3, 2, 2, 1)], order=1),
          trig("z", "area", flag("z"), area=[R(3, 2, 2, 1)], order=-5),
          trig("rep", "area", flag("rep"), area=[R(3, 2, 2, 1)], once=False, order=50)]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), mode="solo")
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert fired(out) == ["z", "a", "b", "rep"]
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 4, "y": 2})     # moving inside: no re-entry
    assert fired(out) == []
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, _ = must(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})       # leave the area
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})     # re-entry: only the repeatable
    assert fired(out) == ["rep"]
    assert pt.world["triggers"]["fired"] == {"s1:z": 1, "s1:a": 1, "s1:b": 1, "s1:rep": 2}


def test_object_scene_enter_turn_round_and_flag_triggers():
    ts = [trig("on-altar", "object", flag("altar_used"), object_id="altar"),
          trig("enter", "scene_enter", flag("entered")),
          trig("turn", "turn", flag("turned")),
          trig("round", "round", [{"op": "set_flag", "flag": "rounds"}]),
          trig("chain", "flag", flag("chained"), condition={"flag": "altar_used"})]
    v = make_world([scene(triggers=ts, placements=[{"id": "altar", "ref": "obj.altar", "cell": {"x": 2, "y": 2}}])])
    pt, ctx, out = start(v, mode="solo")
    assert pt.flags.get("entered") and fired(out) == ["enter"]
    pt, out = must(pt, ctx, {"type": "interact", "hero": "ann", "object": "altar", "action": "use"})
    # 'chain' reacts to the flag set INSIDE on-altar's ops, so it completes (and is logged) first
    assert fired(out) == ["chain", "on-altar"] and pt.flags["chained"]
    # once: the altar's one-time ops are spent, so the server refuses the repeat (0.3.0 rework U11) — nothing fires
    refuse(pt, ctx, {"type": "interact", "hero": "ann", "object": "altar", "action": "use"}, "already_done")
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert fired(out) == ["turn", "round"]


def test_trigger_condition_uses_the_causing_hero_and_no_fire_on_duplicate_command():
    ts = [trig("keyed", "area", flag("keyed"), area=[R(2, 2)], condition={"has_item": "key.iron"})]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), mode="solo")
    pt2, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 2, "y": 2})
    assert fired(out) == []
    pt = pt.model_copy(deep=True)
    pt.characters["ann"].inventory.append("key.iron")
    cmd = {"type": "move", "hero": "ann", "x": 2, "y": 2}
    pt, out = must(pt, ctx, cmd)
    assert fired(out) == ["keyed"]
    refuse(pt, ctx, cmd)                                                         # duplicate: no move, no fire


def test_spawn_only_into_legal_free_cells_and_within_the_limit():
    pack = [{"op": "spawn_encounter", "encounter": "enc.pack"}]
    ts = [trig("ambush", "area", pack, area=[R(6, 1), R(3, 2)], order=0),      # anchor = a wall cell
          trig("second", "area", pack, area=[R(3, 2)], order=1)]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), mode="solo")
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert fired(out) == ["ambush"]
    m = ctx.version.maps["map.hall@1"]
    spawned = [c for c in pt.characters.values() if c.side == "enemy"]
    cells = [c.pos.cell() for c in pt.characters.values() if c.alive]
    assert len(spawned) == 2 and len(set(cells)) == len(cells)
    assert all(not m.is_blocked(*c.pos.cell()) for c in spawned)
    assert all(max(abs(c.pos.x - 6), abs(c.pos.y - 1)) <= 2 for c in spawned)
    refusal = [e for e in out.logs if e.kind == "world_refused"]
    assert [e.data["reason"] for e in refusal] == ["spawn_limit"] and refusal[0].audience == "gm"
    assert "s1:second" not in pt.world["triggers"]["fired"]                     # refused -> stays unused


def test_spawn_without_space_is_refused():
    from .world_factory import map_def
    ts = [trig("ambush", "scene_enter", [{"op": "spawn_encounter", "encounter": "enc.pack"}])]
    tiny = map_def(mask=["..", "##"], points=[{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}])
    pt, ctx, out = start(make_world([scene(triggers=ts)], maps=[tiny]), mode="solo")
    assert fired(out) == [] and not pt.enemy_order
    assert [e.data["reason"] for e in out.logs if e.kind == "world_refused"] == ["no_space"]


def test_end_turn_trigger_stops_movement_on_the_trigger_cell():
    ts = [trig("snare", "area", [{"op": "end_turn"}], area=[R(3, 2)])]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), [hero("ann"), hero("bob")], mode="no_gm")
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 5, "y": 2})
    assert next(e for e in out.logs if e.kind == "moved").data["stopped"] == "trigger"
    assert pt.characters["ann"].pos.cell() == (3, 2) and pt.turn.active == "bob"


def test_gm_manual_trigger_respects_once_and_condition_and_role():
    ts = [trig("door-bang", "object", flag("bang"), object_id="nothing"),
          trig("locked", "round", flag("x"), condition={"flag": "never"})]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), mode="gm")
    refuse(pt, ctx, {"type": "gm_fire_trigger", "trigger": "door-bang"}, "forbidden", Actor.player("ann"))
    refuse(pt, ctx, {"type": "gm_fire_trigger", "trigger": "door-bang"}, "forbidden", Actor("host"))
    pt, out = must(pt, ctx, {"type": "gm_fire_trigger", "trigger": "door-bang"}, GM)
    assert pt.flags["bang"] and fired(out) == ["door-bang"]
    refuse(pt, ctx, {"type": "gm_fire_trigger", "trigger": "door-bang"}, "trigger_used", GM)
    refuse(pt, ctx, {"type": "gm_fire_trigger", "trigger": "locked"}, "condition_unmet", GM)
    refuse(pt, ctx, {"type": "gm_fire_trigger", "trigger": "ghost"}, "unknown_trigger", GM)


def test_atmosphere_trigger_never_pauses():
    ts = [trig("music", "area", [{"op": "atmosphere", "asset": "music.dark"}], area=[R(2, 2)])]
    pt, ctx, _ = start(make_world([scene(triggers=ts)]), mode="solo")
    pt, out = must(pt, ctx, {"type": "move", "hero": "ann", "x": 3, "y": 2})
    assert pt.pause is None and "atmosphere" in kinds(out) and pt.characters["ann"].pos.cell() == (3, 2)
