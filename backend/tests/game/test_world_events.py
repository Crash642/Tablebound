"""M07 — event pools: 4 categories, global/local, prepared order, two digital stages, frequency,
cursor on failure, exhaustion policy, persistence; GM trigger."""

import json

import pytest

from app.game import events
from app.game.dice import CounterRng, ScriptedRng
from app.game.engine import Actor, Tx
from app.game.rules import BUILTIN, load
from app.game.state import Pause, Playthrough

from .world_factory import GM, HOST, event, hero, kinds, make_world, must, refuse, scene, start, wilson

FIRE = (1, 6, 6)          # stage 1 draw (always under p1) + stage 2 faces 6+6
MISS1 = (1_000_000,)      # stage 1 draw above any p1 <= p_max


def four_defs():
    return [
        event("ev.pos", "positive", ops=[{"op": "give_item", "item": "pot.heal"}]),
        event("ev.neg", "negative", ops=[{"op": "damage", "amount": 1, "target": "party"}]),
        event("ev.neu", "neutral", ops=[{"op": "set_flag", "flag": "fog"}]),
        event("ev.story", "story", ops=[{"op": "set_flag", "flag": "omen"}]),
        event("ev.g1", "neutral", scope="global", ops=[{"op": "set_flag", "flag": "g1"}]),
        event("ev.g2", "positive", scope="global", repeatable=True, ops=[{"op": "set_flag", "flag": "g2"}]),
    ]


def pool(events_, freq="round", id_="local"):
    return {"id": id_, "events": events_, "frequency": freq}


def checks(out):
    return [(e.data["event"], e.data["result"]) for e in out.logs if e.kind == "event_check"]


# ------------------------------------------------------------------ pure model

def test_stage1_curves_and_total_match_research_candidate():
    rs = load("candidate-1")
    assert events.stage1_probability(rs.events, 2) == pytest.approx(0.6)
    assert events.stage1_probability(rs.events, 4) == pytest.approx(0.6 * 2.718281828 ** -0.7, rel=1e-6)
    assert events.stage2_probability(rs) == pytest.approx(10 / 36)
    assert events.occurrence_probability(rs, 2) == pytest.approx(0.16667, abs=1e-4)
    assert events.occurrence_probability(rs, 8) == pytest.approx(0.02041, abs=1e-4)
    assert events.refused_as_extreme(rs.events, 14) and events.occurrence_probability(rs, 14) == 0
    # stronger impact is never more likely (positive and negative alike: impact is a magnitude)
    vals = [events.occurrence_probability(rs, i) for i in (0.5, 1, 2, 3, 4, 6, 8, 10)]
    assert vals == sorted(vals, reverse=True)


def _harness(impact, ruleset, n, seed):
    v = make_world(extra_defs=[event("ev.x", "neutral", impact=impact, repeatable=True)],
                   global_events=pool(["ev.x"], id_="g"))
    pt, ctx, _ = start(v, seed=seed, rng=CounterRng(), ruleset=ruleset)
    tx = Tx(pt.model_copy(deep=True), ctx)
    p = ctx.version.campaign.global_events
    fired = sum(events.check_pool(tx, "global", p, "global", f"b{i}", None) for i in range(n))
    stage1 = sum(1 for e in tx.logs if e.kind == "event_check" and e.data["result"] != "stage1_failed")
    return fired, stage1


@pytest.mark.parametrize("impact", [2.0, 4.0, 8.0])
def test_two_stages_measured_over_seed_series_inside_wilson_ci(impact):
    rs = load("candidate-1")
    n = 2500
    fired = stage1 = 0
    for seed in (11, 22):
        f, s1 = _harness(impact, rs, n, seed)
        fired, stage1 = fired + f, stage1 + s1
    total = 2 * n
    lo, hi = wilson(fired, total)
    assert lo <= events.occurrence_probability(rs, impact) <= hi, (fired, total)
    lo1, hi1 = wilson(stage1, total)
    assert lo1 <= events.stage1_probability(rs.events, impact) <= hi1, (stage1, total)


# ------------------------------------------------------------------ engine boundaries

def test_four_categories_local_order_effects_and_one_event_per_boundary():
    rng = ScriptedRng()
    v = make_world([scene(event_pool=pool(["ev.neu", "ev.pos", "ev.neg", "ev.story"]))], extra_defs=four_defs(),
                   global_events=pool(["ev.g1"], id_="g"))
    pt, ctx, _ = start(v, mode="solo", rng=rng)
    rng.push(*MISS1, *FIRE)   # round 2: local ev.neu misses stage 1 -> global ev.g1 fires
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.neu", "stage1_failed"), ("ev.g1", "fired")] and pt.flags.get("g1")
    rng.push(*FIRE)           # round 3: local ev.pos fires -> global not checked this boundary
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.pos", "fired")] and "pot.heal" in pt.characters["ann"].inventory
    rng.push(*FIRE)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.neg", "fired")] and pt.characters["ann"].hp == pt.characters["ann"].max_hp - 1
    rng.push(*FIRE)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.story", "fired")] and pt.flags["omen"]
    fired_public = [e for e in out.logs if e.kind == "event"]
    assert fired_public and fired_public[0].audience == "all" and fired_public[0].data["category"] == "story"
    assert all(e.audience == "gm" for e in out.logs if e.kind == "event_check")


def test_cursor_advances_on_failure_and_exhaustion_reshuffles_only_repeatables():
    rng = ScriptedRng()
    defs = [event("ev.once", "neutral"), event("ev.rep", "positive", repeatable=True),
            event("ev.rep2", "negative", repeatable=True)]
    v = make_world([scene(event_pool=pool(["ev.once", "ev.rep", "ev.rep2"]))], extra_defs=defs)
    pt, ctx, _ = start(v, mode="solo", rng=rng)
    seen = []
    for _ in range(3):
        rng.push(*MISS1)
        pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        seen += checks(out)
    assert seen == [("ev.once", "stage1_failed"), ("ev.rep", "stage1_failed"), ("ev.rep2", "stage1_failed")]
    ps = pt.events["pools"]["scene:s1"]
    assert ps["cursor"] == 3 and ps["cycle"] == 0
    # exhaustion -> one Fisher-Yates draw over the 2 repeatables, then two checks; again
    rng.push(0, *MISS1, *MISS1, 1, *MISS1, *MISS1)
    for _ in range(4):
        pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
        seen += checks(out)
    assert not rng.values
    ps = pt.events["pools"]["scene:s1"]
    assert ps["cycle"] >= 1 and sorted(ps["order"]) == ["ev.rep", "ev.rep2"]
    assert all(ev != "ev.once" for ev, _ in seen[3:])           # a one-shot never comes back


def test_pool_without_repeatables_is_exhausted_for_good():
    rng = ScriptedRng()
    v = make_world([scene(event_pool=pool(["ev.a"]))], extra_defs=[event("ev.a", "neutral")])
    pt, ctx, _ = start(v, mode="solo", rng=rng)
    rng.push(*FIRE)
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert "event_pool_exhausted" in kinds(out) and checks(out) == []
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert "event_pool_exhausted" not in kinds(out) and checks(out) == []


@pytest.mark.parametrize("freq,per_round", [("round", 1), ("turn", 2)])
def test_frequency_turn_or_round_with_two_heroes(freq, per_round):
    defs = [event(f"ev.{i}", "neutral", repeatable=True) for i in range(3)]
    v = make_world([scene(event_pool=pool([d["id"] for d in defs], freq=freq))], extra_defs=defs)
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], rng=CounterRng())
    n = 0
    for _ in range(3):                                  # three full rounds
        for h in ("ann", "bob"):
            pt, out = must(pt, ctx, {"type": "end_turn", "hero": h})
            n += len(checks(out))
    assert n == 3 * per_round


def test_no_check_for_dead_hero_turn_or_during_pause_and_same_basis_once():
    v = make_world([scene(event_pool=pool(["ev.a"], freq="turn"))], extra_defs=[event("ev.a", "neutral",
                                                                                       repeatable=True)])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], rng=CounterRng())
    tx = Tx(pt.model_copy(deep=True), ctx)
    tx.pt.characters["bob"].alive = False
    events._on_turn_ended(tx, character="bob")
    assert not any(e.kind == "event_check" for e in tx.logs)
    tx.pt.pause = Pause(kind="narrative", id="n1", awaiting=["ann"])
    events._on_turn_ended(tx, character="ann")
    assert [e.kind for e in tx.logs] == ["event_check_skipped"]
    tx.pt.pause = None
    events._on_turn_ended(tx, character="ann")
    events._on_turn_ended(tx, character="ann")          # same basis (round, hero): never checked twice
    assert sum(1 for e in tx.logs if e.kind == "event_check") == 1


def test_events_never_consume_a_turn_and_boundary_end_turn_is_dropped():
    rng = ScriptedRng()
    ev = event("ev.trip", "negative", ops=[{"op": "end_turn"}, {"op": "set_flag", "flag": "tripped"}])
    v = make_world([scene(event_pool=pool(["ev.trip"]))], extra_defs=[ev])
    pt, ctx, _ = start(v, mode="solo", rng=rng)
    full = pt.turn.movement_left
    rng.push(*FIRE)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert pt.flags["tripped"] and "turn_interrupted" not in kinds(out)
    assert pt.turn.active == "ann" and pt.turn.movement_left == full and not pt.turn.acted


def test_too_extreme_event_is_refused_never_fires():
    steep = BUILTIN.model_copy(update={"events": BUILTIN.events.model_copy(update={"steepness": 3.0})})
    v = make_world([scene(event_pool=pool(["ev.doom"]))], extra_defs=[event("ev.doom", "negative", impact=10)])
    assert events.refused_as_extreme(steep.events, 10)
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng([1, 6, 6]), ruleset=steep)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.doom", "too_extreme")] and not pt.flags


def test_context_and_scope_filter_candidates():
    defs = [event("ev.crypt", "neutral", contexts=["crypt"]), event("ev.loc", "neutral", scope="local")]
    v = make_world(extra_defs=defs, global_events=pool(["ev.crypt", "ev.loc"], id_="g"))
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng())
    pt, o1 = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    pt, o2 = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(o1) + checks(o2) == [("ev.crypt", "context"), ("ev.loc", "scope")]


def test_order_cursor_and_rng_survive_json_roundtrip():
    defs = [event(f"ev.{i}", "neutral", repeatable=True) for i in range(4)]
    v = make_world([scene(event_pool=pool([d["id"] for d in defs]))], extra_defs=defs)
    pt, ctx, _ = start(v, mode="solo", rng=CounterRng(), seed=99)
    for _ in range(6):
        pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    restored = Playthrough.model_validate(json.loads(json.dumps(pt.model_dump(mode="json"))))
    assert restored == pt
    a, b = pt, restored
    for _ in range(8):
        a, oa = must(a, ctx, {"type": "end_turn", "hero": "ann"})
        b, ob = must(b, ctx, {"type": "end_turn", "hero": "ann"})
        assert checks(oa) == checks(ob)
    assert a.model_dump() == b.model_dump()


# ------------------------------------------------------------------ GM trigger

def test_gm_trigger_bypasses_chance_but_not_context_or_one_shot_and_needs_gm_role():
    defs = four_defs() + [event("ev.crypt", "neutral", contexts=["crypt"])]
    v = make_world([scene(event_pool=pool(["ev.neu", "ev.crypt"]))], extra_defs=defs,
                   global_events=pool(["ev.g2"], id_="g"))
    pt, ctx, _ = start(v, mode="gm", rng=ScriptedRng([1_000_000] * 5))
    pt, out = must(pt, ctx, {"type": "gm_trigger_event", "event": "ev.neu"}, GM)
    assert pt.flags["fog"] and "event" in kinds(out)
    refuse(pt, ctx, {"type": "gm_trigger_event", "event": "ev.neu"}, "event_unavailable", GM)     # one-shot used
    refuse(pt, ctx, {"type": "gm_trigger_event", "event": "ev.crypt"}, "event_unavailable", GM)   # wrong context
    refuse(pt, ctx, {"type": "gm_trigger_event", "event": "ev.pos"}, "event_unavailable", GM)     # not prepared here
    refuse(pt, ctx, {"type": "gm_trigger_event", "event": "ev.g2"}, "forbidden", Actor.player("ann"))
    pt, _ = must(pt, ctx, {"type": "gm_trigger_event", "event": "ev.g2"}, GM)
    pt, _ = must(pt, ctx, {"type": "gm_trigger_event", "event": "ev.g2"}, GM)                        # repeatable
    assert pt.events["pools"]["global"]["fired"]["ev.g2"] == 2 and pt.events["pools"]["global"]["cursor"] == 0


def test_host_without_gm_cannot_trigger_events():
    v = make_world([scene(event_pool=pool(["ev.neu"]))], extra_defs=four_defs())
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm")
    refuse(pt, ctx, {"type": "gm_trigger_event", "event": "ev.neu"}, "forbidden", HOST)


def test_boundary_spawn_without_space_is_refused_not_crashing_the_turn():
    tiny = ["..", "##"]
    from .world_factory import map_def
    ev = event("ev.ambush", "negative", ops=[{"op": "spawn_encounter", "encounter": "enc.pack"}])
    v = make_world([scene(event_pool=pool(["ev.ambush"]))], extra_defs=[ev],
                   maps=[map_def(mask=tiny, points=[{"id": "in", "kind": "entry", "cell": {"x": 0, "y": 0}}])])
    pt, ctx, _ = start(v, mode="solo", rng=ScriptedRng([*FIRE]))
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    assert checks(out) == [("ev.ambush", "refused")]
    assert any(e.kind == "world_refused" and e.audience == "gm" for e in out.logs) and not pt.enemy_order
    assert BUILTIN.events.curve == "exp"


def test_event_save_per_hero_skips_harm_only_for_the_saver_even_in_physical_mode():
    ev = event("ev.gas", "negative", ops=[{"op": "damage", "amount": 2, "target": "party"},
                                          {"op": "apply_effect", "effect": "fx.poison", "target": "party"},
                                          {"op": "set_flag", "flag": "gas_seen"}])
    ev["save"] = {"stat": "endurance", "difficulty": "normal"}
    rng = ScriptedRng()
    v = make_world([scene(event_pool=pool(["ev.gas"]))], extra_defs=[ev])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], dice_mode="physical", rng=rng)
    pt, _ = must(pt, ctx, {"type": "end_turn", "hero": "ann"})
    rng.push(*FIRE, 0, 6, 6, 1, 1)        # fire, subject pick, ann saves (12+END), bob fails (2+END)
    pt, out = must(pt, ctx, {"type": "end_turn", "hero": "bob"})
    saves = {e.data["hero"]: e.data["success"] for e in out.logs if e.kind == "event_save"}
    assert saves == {"ann": True, "bob": False}
    assert all(e.audience == "all" for e in out.logs if e.kind == "event_save")
    ann, bob = pt.characters["ann"], pt.characters["bob"]
    assert ann.hp == ann.max_hp and "poison" not in ann.debuffs
    assert bob.hp == bob.max_hp - 2 and "poison" in bob.debuffs
    assert pt.flags["gas_seen"] and pt.pending is None and pt.turn.active == "ann" and not pt.turn.acted
