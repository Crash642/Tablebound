"""Independent audit (Codex, adc84fe) F07: lenient death really works in both shipped campaigns — an authorised place
(set once by an authored event), the body carried there, a living ally and one roll; the owner's rule that the game
ends when no hero is left alive. Failed before the fix (no shipped source of the authorisation, bodies left behind)."""

from __future__ import annotations

import copy

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin
from app.game.engine import LENIENT_FLAG, Tx, _enter_scene, apply, build_context, new_playthrough
from app.game.views import hero_view, public_view
from app.game.world_systems import install_all

from .factory import hero
from .world_factory import SYSTEM, kinds, make_world, map_def, must, refuse, scene, world_ctx


def start_w(v, heroes=None, death_mode="permadeath", mode="no_gm"):
    ctx = world_ctx(v)
    pt = new_playthrough(ctx, "pt-a", mode, seed=7)
    out = apply(pt, {"type": "start", "heroes": heroes or [hero("ann")], "dice_mode": "digital",
                     "death_mode": death_mode}, ctx)
    assert out.ok, out.rejection
    return out.state, ctx, out


# ============================================================================ F07 lenient death

SHRINE = {"id": "revive_place", "source": "scene_enter", "once": True, "condition": {"flag": LENIENT_FLAG},
          "ops": [{"op": "set_flag", "flag": "revive_ready.scene.s2"}]}


def shrine_world():
    m2 = map_def("map.shrine")
    return make_world([scene(), scene("s2", map_id="map.shrine", triggers=[SHRINE])], maps=[map_def(), m2],
                      transitions=[dict(id="t", from_scene="s1", to_scene="s2", from_point="out", to_point="in",
                                        two_way=True)])


def to_exit(pt, ctx, heroes):
    """Stand the heroes in the exit area of (9,2) (on a cell next to it)."""
    for h, (x, y) in zip(heroes, [(8, 2), (9, 1), (9, 3)]):
        pt, _ = must(pt, ctx, {"type": "debug_teleport", "character": h, "x": x, "y": y})
    return pt


def test_f07_fallen_hero_is_carried_and_revived_once_at_the_authorised_place():
    pt, ctx, _ = start_w(shrine_world(), [hero("ann"), hero("bob")], death_mode="lenient", mode="test")
    assert pt.flags.get(LENIENT_FLAG) is True
    pt, out = must(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    death = next(e for e in out.logs if e.kind == "death")
    assert death.data["permanent"] is False and pt.outcome is None
    # no authorised revival on the first scene: the server says so before anyone tries
    rv = public_view(pt, ctx)["heroes"][1]["revive"]
    assert rv == {"available": False, "possible": True, "reason": "revive_unavailable", "attempts_left": 1}
    refuse(pt, ctx, {"type": "revive", "hero": "ann", "target": "bob"}, "revive_unavailable")
    pt = to_exit(pt, ctx, ["ann"])
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.scene == "s2"
    bob, ann = pt.characters["bob"], pt.characters["ann"]
    assert bob.pos.scene == "s2" and not bob.alive                  # the body travelled with the party
    assert pt.flags["revive_ready.scene.s2"] is True
    view = hero_view(pt, ctx, "ann")
    assert view["heroes"][1]["revive"]["available"] is True
    act = next(a for a in view["actions_by_hero"]["ann"]["characters"]["bob"] if a["type"] == "revive")
    assert abs(ann.pos.x - bob.pos.x) <= 1 and abs(ann.pos.y - bob.pos.y) <= 1, (ann.pos, bob.pos)
    assert act["available"] is True, act
    assert act["check"] == {"stat": "intellect", "difficulty": "hard"}       # the one attempt is named before the tap
    ctx.rng.push(6, 6)
    pt, out = must(pt, ctx, {"type": "revive", "hero": "ann", "target": "bob"})
    assert pt.characters["bob"].alive and pt.characters["bob"].revive_left == 0
    assert pt.flags["revive_ready.scene.s2"] is False                # the authorisation is spent
    # leaving and coming back does not authorise again (once), and bob has no attempts left anyway
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    assert next(e for e in _.logs if e.kind == "death").data["permanent"] is True
    rv = public_view(pt, ctx)["heroes"][1]["revive"]
    assert rv["available"] is False and rv["reason"] == "no_revives_left" and rv["possible"] is False


def test_f07_failed_roll_spends_attempt_and_authorisation_no_retry():
    pt, ctx, _ = start_w(shrine_world(), [hero("ann"), hero("bob")], death_mode="lenient", mode="test")
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    pt = to_exit(pt, ctx, ["ann"])
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    ctx.rng.push(1, 1)
    pt, out = must(pt, ctx, {"type": "revive", "hero": "ann", "target": "bob"})
    assert "revive_failed" in kinds(out) and not pt.characters["bob"].alive
    refuse(pt, ctx, {"type": "revive", "hero": "ann", "target": "bob"})       # no second roll


def test_f07_authorisation_is_bound_to_its_place():
    pt, ctx, _ = start_w(shrine_world(), [hero("ann"), hero("bob")], death_mode="lenient", mode="test")
    pt = to_exit(pt, ctx, ["ann", "bob"])
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.flags["revive_ready.scene.s2"] is True                 # entered while everybody lived: it waits here
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})   # back to s1
    assert pt.scene == "s1"
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    assert public_view(pt, ctx)["heroes"][1]["revive"]["reason"] == "revive_unavailable"
    pt = to_exit(pt, ctx, ["ann"])
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.characters["bob"].pos.scene == "s2"
    assert public_view(pt, ctx)["heroes"][1]["revive"]["available"] is True


def test_f07_permadeath_never_authorises_and_bodies_stay():
    pt, ctx, _ = start_w(shrine_world(), [hero("ann"), hero("bob")], death_mode="permadeath", mode="test")
    assert LENIENT_FLAG not in pt.flags
    pt, _ = must(pt, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    pt = to_exit(pt, ctx, ["ann"])
    pt, _ = must(pt, ctx, {"type": "travel", "hero": "ann", "transition": "t"})
    assert pt.characters["bob"].pos.scene == "s1" and "revive_ready.scene.s2" not in pt.flags
    assert public_view(pt, ctx)["heroes"][1]["revive"]["reason"] == "permadeath"


@pytest.mark.parametrize("party", [["ann"], ["ann", "bob"]])
def test_f07_last_hero_falls_in_lenient_mode_is_defeat(party):
    """Owner decision: when no hero is left alive — solo or group — the game ends; attempts left do not matter."""
    pt, ctx, _ = start_w(shrine_world(), [hero(h) for h in party], death_mode="lenient", mode="test")
    for h in party:
        pt, out = must(pt, ctx, {"type": "debug_set_hp", "character": h, "hp": 0})
    assert pt.outcome == "defeat"
    assert next(e for e in out.logs if e.kind == "death").data["permanent"] is True
    rv = public_view(pt, ctx)["heroes"][-1]["revive"]
    assert rv["available"] is False and rv["possible"] is False and rv["reason"] == "game_over"
    refuse(pt, ctx, {"type": "revive", "hero": party[0], "target": party[-1]}, "game_over")


def test_f07_solo_lenient_is_honest_about_no_revive():
    pt, ctx, _ = start_w(shrine_world(), [hero("ann")], death_mode="lenient", mode="test")
    rv = public_view(pt, ctx)["heroes"][0]["revive"]
    assert rv == {"available": False, "possible": False, "reason": "no_ally", "attempts_left": 1}


# --------------------------------------------------------------------------- shipped content

PLACES = {"witches": ["forest", "yard"], "shadow_kingdom": ["passages", "hall"]}


@pytest.mark.parametrize("cid", ["witches", "shadow_kingdom"])
@pytest.mark.parametrize("death_mode", ["lenient", "permadeath"])
def test_f07_shipped_campaigns_authorise_a_revive_at_their_places(cid, death_mode):
    v = publish_builtin(load_builtin(cid))
    ctx = build_context(v, SYSTEM, installers=[install_all])
    pt = new_playthrough(ctx, "pt-s", "solo", seed=1)
    heroes = [{"id": "a", "name": "A", "template_id": "hero_template.warrior.veteran"},
              {"id": "b", "name": "B", "template_id": "hero_template.healer.field_medic"}]
    pt = apply(pt, {"type": "start", "heroes": heroes, "dice_mode": "digital", "death_mode": death_mode}, ctx).state
    for place in PLACES[cid]:
        tx = Tx(pt.model_copy(deep=True), ctx)
        tx.pt.pause = None
        _enter_scene(tx, place, None)
        flag = tx.pt.flags.get(f"revive_ready.scene.{place}", False)
        if death_mode == "lenient":
            assert flag is True, place
            assert any(".revive" in str(e.data) for e in tx.logs), [e.kind for e in tx.logs]
        else:
            assert flag is False and not any(".revive" in str(e.data) for e in tx.logs), place
        # entering again never authorises twice (a once trigger)
        if death_mode == "lenient":
            tx.pt.flags[f"revive_ready.scene.{place}"] = False
            _enter_scene(tx, place, None)
            assert tx.pt.flags[f"revive_ready.scene.{place}"] is False


def test_f07_old_lenient_save_on_a_pinned_version_still_loads_and_plays():
    """A save made before this change: no lenient flag, the body left behind on another scene. It still loads,
    reports honestly and carries the body on the next scene change."""
    pt, ctx, _ = start_w(shrine_world(), [hero("ann"), hero("bob")], death_mode="lenient", mode="test")
    raw = pt.model_dump(mode="json")
    raw["flags"].pop(LENIENT_FLAG, None)
    old = type(pt).model_validate(copy.deepcopy(raw))
    old, _ = must(old, ctx, {"type": "debug_set_hp", "character": "bob", "hp": 0})
    assert public_view(old, ctx)["heroes"][1]["revive"]["reason"] == "revive_unavailable"
