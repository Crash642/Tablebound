"""Manual test round 2 — P5 (every meaningful check ends the turn, whatever the roll), P6 (the client is told when
"end turn" is refused and why) and P8 (no technical ids in the journal, a reason for every disabled action), on
the real Black Tower publication."""

from __future__ import annotations

import pytest

from app.game.builtin_campaigns import load_builtin, publish_builtin
from app.game.dice import ScriptedRng
from app.game.engine import hero_actions
from app.game.views import hero_view

from .campaign_driver import Driver, template_hero

HERO = "hero_template.berserker.tribal"


@pytest.fixture(scope="module")
def tower():
    return publish_builtin(load_builtin("black_tower"))


def _at_raven(tower, rng):
    d = Driver(tower, [template_hero("a", HERO)], rng=rng)
    raven = next(c for c in d.pt.characters.values() if c.ref == "bt.npc.raven")
    d.goto("a", raven.pos.cell(), near=True)
    d._ensure_turn("a")
    return d, raven


def _turn_view(d):
    return hero_view(d.pt, d.ctx, "a")["turn"]


@pytest.mark.parametrize("faces,success", [((6, 6), True), ((1, 1), False), ((6, 5), True), ((1, 2), False)])
@pytest.mark.parametrize("close", ["answer", "leave"])
def test_a_risky_answer_ends_the_turn_whatever_the_roll_and_a_solo_hero_starts_a_new_round(tower, faces, success,
                                                                                           close):
    rng = ScriptedRng()
    d, raven = _at_raven(tower, rng)
    r0 = d.pt.turn.round
    d.do({"type": "dialogue_start", "hero": "a", "npc": raven.id})
    assert _turn_view(d)["end_blocked"] == "dialogue_active"           # P6: the button is disabled, with the reason
    s = d.dialogue()
    rng.push(*faces)
    d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "look"})
    if success:
        # the conversation goes on to show the result; the turn is already spent: no further game action
        assert d.dialogue() is not None and d.pt.turn.acted and d.pt.turn.round == r0
        assert _turn_view(d)["end_blocked"] == "dialogue_active"
        assert not d.try_({"type": "move", "hero": "a", "x": 1, "y": 1}).ok
        s = d.dialogue()
        d.do({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": "ask_door"}
             if close == "answer" else {"type": "dialogue_leave", "session": s["id"]})
    assert d.dialogue() is None
    assert d.pt.turn.round == r0 + 1 and d.pt.turn.active == "a" and not d.pt.turn.acted
    assert _turn_view(d)["end_blocked"] is None


def test_journal_entries_carry_player_facing_names_of_things_no_longer_on_the_map(tower):
    d = Driver(tower, [template_hero("a", HERO)])
    key = d.obj("rusty_key")
    d.goto("a", (key.x, key.y), near=True)
    out = d.act("a", {"type": "interact", "hero": "a", "object": "rusty_key", "action": "take"})
    took = next(e for e in out.logs if e.kind == "interacted")
    assert took.data["object_name"] == "Ржавый ключ"
    assert next(e for e in out.logs if e.kind == "item_gained").data["item_name"] == "Ржавый ключ"
    # taking something is a visible result (it used to say "nothing visible happened")
    assert next(e for e in out.logs if e.kind == "interaction_result").data["nothing_visible"] is False
    # the chronicle (journal) keeps the name although the key has left the map
    entry = next(c for c in d.pt.chronicle if c["kind"] == "interacted" and c["data"]["object"] == "rusty_key")
    assert entry["data"]["object_name"] == "Ржавый ключ"


def test_a_used_campfire_says_it_is_already_done(tower):
    d = Driver(tower, [template_hero("a", HERO)])
    fire = d.obj("campfire")
    d.goto("a", (fire.x, fire.y), near=True)
    d.act("a", {"type": "interact", "hero": "a", "object": "campfire", "action": "use"})
    d._ensure_turn("a")
    use = next(a for a in hero_actions(d.pt, d.ctx, "a")["objects"]["campfire"]["interactions"] if a["action"] == "use")
    assert use["available"] is False and use["reason"] == "already_done"


def test_campfire_at_full_health_says_so(tower):
    """Audit-2 follow-up: resting at full health used to leave no line in the journal at all."""
    d = Driver(tower, [template_hero("a", HERO)])
    fire = d.obj("campfire")
    d.goto("a", (fire.x, fire.y), near=True)
    d._ensure_turn("a")
    me = d.pt.characters["a"]
    assert me.hp == me.max_hp
    d.act("a", {"type": "interact", "hero": "a", "object": "campfire", "action": "use"})
    res = [c for c in d.pt.chronicle if c["kind"] == "interaction_result" and c["data"]["object"] == "campfire"]
    assert res and res[-1]["data"]["hp_full"] == ["a"] and res[-1]["data"]["nothing_visible"] is False
    assert "heal" not in res[-1]["data"]["effects"]


def test_campfire_when_wounded_heals_without_the_full_note(tower):
    d = Driver(tower, [template_hero("a", HERO)])
    fire = d.obj("campfire")
    d.goto("a", (fire.x, fire.y), near=True)
    d._ensure_turn("a")
    d.pt.characters["a"].hp -= 2
    d.act("a", {"type": "interact", "hero": "a", "object": "campfire", "action": "use"})
    assert not any(c["kind"] == "interaction_result" and c["data"].get("hp_full") for c in d.pt.chronicle)
    assert d.pt.characters["a"].hp > d.pt.characters["a"].max_hp - 2


# ---------------------------------------------------------------- P5 matrix on the hand-built world (object, combat)

ROOM = [{"id": "door", "ref": "obj.door", "cell": {"x": 2, "y": 1}},
        {"id": "dummy", "ref": "en.statue", "cell": {"x": 1, "y": 2}}]


@pytest.mark.parametrize("faces", [(1, 1), (2, 2), (5, 5), (6, 6)])      # fumble, fail, success, critical
@pytest.mark.parametrize("what", ["object", "attack"])
@pytest.mark.parametrize("mode,heroes", [("solo", ("ann",)), ("no_gm", ("ann", "bob"))])
def test_every_meaningful_check_ends_the_turn_whatever_the_roll(faces, what, mode, heroes):
    from .factory import hero, make_version, ok, start_game

    pt, ctx = start_game(make_version(ROOM), [hero(h) for h in heroes], mode=mode)
    pt.characters["ann"].pos.x, pt.characters["ann"].pos.y = 1, 1
    r0 = pt.turn.round
    ctx.rng.push(*faces)
    cmd = ({"type": "interact", "hero": "ann", "object": "door", "action": "force"} if what == "object"
           else {"type": "attack", "hero": "ann", "target": next(c for c in pt.characters if c != "ann"
                                                                 and pt.characters[c].side == "enemy")})
    pt, out = ok(pt, ctx, cmd)
    assert [e.kind for e in out.logs].count("check") == 1
    assert [e.data.get("character") for e in out.logs if e.kind == "turn_ended"].count("ann") == 1
    if len(heroes) == 1 and not pt.combat:
        assert pt.turn.active == "ann" and pt.turn.round == r0 + 1          # solo: the same hero, a NEW round
    else:
        assert pt.turn.active != "ann" or pt.turn.round == r0 + 1
