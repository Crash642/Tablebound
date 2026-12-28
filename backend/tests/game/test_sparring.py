"""The training fight (op ``spar``): one hero with the trainer, two with each other, three — a pair and the odd one with
the trainer. Real turns, dice and damage; whoever is down gets up at once, and nothing of the fight reaches the game."""
from __future__ import annotations

import random
from dataclasses import replace

import pytest

from app.game import grid, sparring
from app.game.effects import deal_damage
from app.game.engine import Tx, ability_options, hero_actions, legal_moves
from app.game.state import StatusInst
from app.game.views import public_view
from app.game.world_systems import world_view_fragments
from game.spoon_party import Dice, Party, edition

RING = ("chosen", "sparfree")


class Fair(Dice):
    """Ordinary dice of one seed; ``low`` = the worst faces for everybody."""

    def __init__(self, seed=1):
        super().__init__()
        self.random = random.Random(seed)

    def draw(self, seed, cursor, lo, hi):
        return super().draw(seed, cursor, lo, hi) if self.low or self.faces else self.random.randint(lo, hi)


def ring(size, seed=1, **kw):
    """The evening yard with Тарас at the ring: a prepared state."""
    g = Party(size, dice=Fair(seed), **kw)
    for f in RING:
        g.pt.flags[f] = True
    Tx(g.pt, g.ctx).set_npc_state("fair", "mate", "active", None)
    return g


def challenge(g, hero="a"):
    g.open(hero, "mate")
    g.select(next(o for o in g.choices() if o.startswith("spar")))
    assert sparring.state(g.pt), [e.data for e in g.logged("world_refused")]


def foe_of(g, hero):
    s = sparring.state(g.pt)
    return next(x for x in (s["foe"], *sparring.fighters(g.pt)) if x and x != hero)


def turn(g, attack=True):
    """One ordinary turn of whoever is active: come closer and strike with the own weapon."""
    hero = g.pt.turn.active
    foe = foe_of(g, hero)
    for _ in range(2):
        acts = hero_actions(g.pt, g.ctx, hero)["characters"][foe]
        if attack and next(a for a in acts if a["type"] == "attack")["available"]:
            return g.do({"type": "attack", "hero": hero, "target": foe})
        cell = g.hero(foe).pos.cell()
        near = [c for c in legal_moves(g.pt, g.ctx, hero) if max(abs(c[0] - cell[0]), abs(c[1] - cell[1])) <= 1]
        if not attack or not near:
            break
        g.do({"type": "move", "hero": hero, "x": near[0][0], "y": near[0][1]})
    return g.do({"type": "end_turn", "hero": hero})


def fight(g, attack=True):
    turns = []
    two = sparring.fighters(g.pt)
    if len(two) == 2:
        a, b = (g.hero(h).pos.cell() for h in two)
        assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= 2
    while sparring.state(g.pt):
        turns.append(g.pt.turn.active)
        assert turns[-1] in sparring.fighters(g.pt), "only the two in the ring act"
        turn(g, attack)
        assert len(turns) < 200
    g.settle()
    return turns


def well(g):
    """Nothing of the training is left in the game."""
    assert not g.pt.combat and g.pt.outcome is None and g.pt.turn.side == "heroes"
    assert g.pt.enemies() == [] and not sparring.state(g.pt)
    assert all(h.alive and h.hp == h.max_hp and not h.debuffs for h in g.pt.hero_chars())
    assert not {"death", "outcome", "revived"} & set(g.kinds())
    assert g.pt.quests["sp.q.spar"]["status"] == "done"


@pytest.mark.parametrize("size,bouts", [(1, [("a", None)]), (2, [("a", "b")]), (3, [("a", "b"), ("c", None)])])
@pytest.mark.parametrize("death", ["permadeath", "lenient"])
def test_who_fights_whom_and_everybody_walks_away(size, bouts, death):
    g = ring(size, seed=size, death=death)
    before = {h.id: h.revive_left for h in g.pt.hero_chars()}
    challenge(g)
    assert "mate" in g.here() or size != 2 or pytest.fail("Тарас only watches when the two fight each other")
    turns = fight(g)
    begun = [tuple(e.data["heroes"]) for e in g.logged("spar_started")]
    assert begun == [tuple(h for h in b if h) for b in bouts]
    assert [bool(e.data["foe"]) for e in g.logged("spar_started")] == [b is None for _, b in bouts]
    # a pair strikes in turns, the one who was called first
    if size > 1:
        pair = turns[:next((i for i, h in enumerate(turns) if h == "c"), len(turns))]
        assert pair == ["b", "a"] * (len(pair) // 2) + ["b"] * (len(pair) % 2)
    downs = [e.data for e in g.logged("spar_over")]
    assert all(d["loser"] and d["winner"] and d["loser"] != d["winner"] for d in downs), downs
    assert sum(e.data["amount"] for e in g.logged("damage")) > 0
    assert {h.id: h.revive_left for h in g.pt.hero_chars()} == before
    well(g)
    assert "mate" in g.here()
    # the yard is walked again, by everybody in turn
    seen = set()
    for _ in range(size):
        hero = g.pt.turn.active
        seen.add(hero)
        assert legal_moves(g.pt, g.ctx, hero)
        assert not any(a["type"] in ("attack", "unarmed") for v in hero_actions(g.pt, g.ctx, hero)["characters"].values() for a in v)
        g.do({"type": "end_turn", "hero": hero})
        g.settle()
    assert seen == set(g.pt.heroes)
    assert bool(g.pt.flags.get("pair")) == (size > 1), "the script still knows whether there is a companion"


@pytest.mark.parametrize("size", [1, 3])
def test_the_one_who_loses_to_the_trainer_is_brought_back(size):
    g = ring(size)
    hero = "c" if size == 3 else "a"
    g.hero(hero).hp = g.hero(hero).max_hp
    challenge(g)
    while hero not in sparring.fighters(g.pt):
        turn(g)
    g.dice.faces = [1, 1]                   # one blow, a miss
    turn(g)
    while sparring.state(g.pt):             # then the hero only waits, with the last bit of strength
        g.hero(hero).hp, g.dice.faces = 1, [6] * 8
        g.do({"type": "end_turn", "hero": hero})
    g.dice.faces = []
    g.settle()
    last = g.logged("spar_over")[-1].data
    assert last["loser"] == hero and last["winner"] == last["foe"]
    assert g.logged("spar_down", who=hero)
    assert g.pt.flags["sparwon_loss"] and not g.pt.flags.get("sparwon_win")
    well(g)
    assert g.open(hero, "mate") is not None and g.node() in (None, "lost")


def test_the_prize_is_given_once():
    g = ring(1)
    challenge(g)
    fight(g)
    wraps = sum(h.inventory.count("sp.item.wrap") for h in g.pt.hero_chars())
    assert wraps == 1 and g.pt.flags["dancefree"]
    g.open("a", "mate")
    assert not any(o.startswith("spar") for o in g.choices())
    g.leave()
    from app.game.catalog import OpSpar
    from app.game.world_ops import safe_apply
    tx = Tx(g.pt, g.ctx)
    safe_apply(tx, [OpSpar(op="spar", encounter="sp.enc.spar", npc="mate", flag="sparwon")], g.hero("a"), g.hero("a"), "test")
    assert not sparring.state(g.pt), "a finished training does not begin again"
    assert sum(h.inventory.count("sp.item.wrap") for h in g.pt.hero_chars()) == 1


def test_a_bout_survives_a_load_and_a_thing_spent_in_it_comes_back():
    g = ring(2)
    a = g.hero("a")
    a.inventory.append("sp.item.pie")
    a.cooldowns = {"x": 3}
    slow = next(d for d in g.ctx.catalog.defs.values() if d.kind == "effect" and d.effect.mode == "modifier" and d.effect.polarity == "debuff")
    a.debuffs = {slow.effect.canonical: StatusInst(ref=slow.id, canonical=slow.effect.canonical, polarity="debuff", mode="modifier", potency=1, remaining=9)}
    had = sorted(a.inventory)
    challenge(g)
    assert g.hero("a").debuffs == {} and g.hero("a").cooldowns == {}
    turn(g)                                  # b strikes
    g.hero("a").hp = 5
    g.do({"type": "use_item", "hero": "a", "item": "sp.item.pie", "target": "a"})
    assert g.hero("a").hp > 5 and "sp.item.pie" not in g.hero("a").inventory
    g.reload()
    assert sparring.fighters(g.pt) == ["b", "a"] and g.pt.combat
    fight(g)
    a = g.hero("a")
    assert sorted(i for i in a.inventory if i != "sp.item.wrap") == had
    assert list(a.debuffs) == [slow.effect.canonical] and a.cooldowns.get("x"), "what was there before the ring is there again"


def test_the_one_who_watches_is_nobodys_target():
    g = ring(3)
    challenge(g)
    me = g.pt.turn.active
    acts = hero_actions(g.pt, g.ctx, me)
    assert "c" not in acts["characters"] and foe_of(g, me) in acts["characters"]
    out = g.try_({"type": "attack", "hero": me, "target": "c"})
    assert not out.ok and out.rejection.code == "invalid_target"
    assert not g.try_({"type": "end_turn", "hero": "c"}).ok
    v = world_view_fragments(g.pt, "public")["spar"]
    assert v == {"fighters": ["b", "a"], "foe": None, "bout": 1, "bouts": 2}
    assert public_view(g.pt, g.ctx, [])["combat"]


def test_a_wound_that_works_by_itself_ends_the_bout_too():
    """The last health may go at the start of a turn, to a poison or to something in the yard."""
    g = ring(2)
    challenge(g)
    hero = g.pt.turn.active
    other = foe_of(g, hero)
    g.hero(other).hp = 1
    tx = Tx(g.pt, g.ctx)
    deal_damage(tx, g.hero(other), 1, None, "poison")
    assert g.hero(other).alive and sparring.over(g.pt)
    g.do({"type": "end_turn", "hero": hero})
    g.settle()
    assert g.logged("spar_over")[-1].data["winner"] == hero
    well(g)


def wraps(g):
    return sum(h.inventory.count("sp.item.wrap") for h in g.pt.hero_chars())


def feast(g, hero):
    """The party sits down at the table: the wedding goes on."""
    g.pt.flags["evening"] = True
    g.open(hero, "table")
    g.select("sit")
    assert g.pt.flags["seated"]


@pytest.mark.parametrize("beaten", [False, True], ids=["nobody_falls", "the_trainer_wins"])
@pytest.mark.parametrize("size", [1, 2, 3])
def test_a_training_without_a_single_blow_is_not_praised_and_stops_nothing(size, beaten):
    g = ring(size)
    challenge(g)
    n = len(g.told())
    while sparring.state(g.pt):
        hero = g.pt.turn.active
        g.dice.low = not beaten
        if beaten and sparring.state(g.pt)["foe"]:
            g.hero(hero).hp, g.dice.faces = 1, [6] * 8
        g.do({"type": "end_turn", "hero": hero})
    g.dice.faces, g.dice.low = [], False
    g.settle()
    over = [e.data for e in g.logged("spar_over")]
    assert all(d["idle"] for d in over) and (beaten and size != 2) == any(d["winner"] for d in over)
    assert g.pt.flags["sparwon_idle"] and not [r for r in sparring.RESULTS if g.pt.flags.get("sparwon_" + r)]
    told = " ".join(g.told()[n:])
    assert "Поединка так и не вышло" in told and "перевязь" not in told and "на совесть" not in told and wraps(g) == 0
    well(g)
    g.open(g.pt.turn.active, "mate")
    assert g.node() == "idle" and not any(o.startswith("spar") for o in g.choices())
    g.leave()
    assert g.pt.flags["dancefree"], "the dancing begins all the same"
    feast(g, g.pt.turn.active)


@pytest.mark.parametrize("size", [1, 2])
def test_a_bout_that_was_fought_and_ends_undecided_is_paid_once(size):
    """Real blows, nobody falls in time: the time runs out. The prize is for the fight, not for the victory."""
    g = ring(size)
    challenge(g)
    while sparring.state(g.pt):
        for h in sparring.fighters(g.pt):
            g.hero(h).hp = g.hero(h).max_hp
        if foe := sparring.state(g.pt)["foe"]:
            g.hero(foe).hp = g.hero(foe).max_hp
        turn(g)
    g.settle()
    last = g.logged("spar_over")[-1].data
    assert last["winner"] is None and "idle" not in last and g.logged("damage")
    assert g.pt.flags["sparwon_pair" if size == 2 else "sparwon_draw"] and not g.pt.flags.get("sparwon_idle")
    assert wraps(g) == 1
    well(g)
    for _ in range(3):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    assert wraps(g) == 1


def test_one_bout_of_two_was_fought():
    """The pair only stands there, the third one fights with Тарас: praise and prize are for that bout alone."""
    g = ring(3)
    challenge(g)
    while sparring.state(g.pt)["i"] == 0:
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
    assert sparring.fighters(g.pt) == ["c"]
    fight(g)
    assert [bool(e.data.get("idle")) for e in g.logged("spar_over")] == [True, False]
    assert g.pt.flags["sparwon_win"] and not g.pt.flags.get("sparwon_pair") and not g.pt.flags.get("sparwon_idle") and wraps(g) == 1


def strikes(g, hero, faces):
    """``hero`` comes up and strikes once with these faces; the others only let their turns pass."""
    while g.pt.turn.active != hero:
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
    foe = foe_of(g, hero)
    for _ in range(4):
        if next(a for a in hero_actions(g.pt, g.ctx, hero)["characters"][foe] if a["type"] == "attack")["available"]:
            break
        cell = g.hero(foe).pos.cell()
        x, y = min(legal_moves(g.pt, g.ctx, hero), key=lambda c: max(abs(c[0] - cell[0]), abs(c[1] - cell[1])))
        g.do({"type": "move", "hero": hero, "x": x, "y": y})
    g.dice.faces = list(faces)
    n = len(g.logs)
    g.do({"type": "attack", "hero": hero, "target": foe})
    g.dice.faces = []
    return any(e.kind == "damage" for e in g.logs[n:])


def stand(g):
    """Everybody in the present bout only lets the turns pass until it is over."""
    i = sparring.state(g.pt)["i"]
    while sparring.state(g.pt) and sparring.state(g.pt)["i"] == i:
        g.do({"type": "end_turn", "hero": g.pt.turn.active})


MISS, HIT = [1, 1], [6, 5]


@pytest.mark.parametrize("faces", [MISS, HIT], ids=["one_miss", "one_hit"])
@pytest.mark.parametrize("loaded", [False, True])
def test_one_who_strikes_at_one_who_only_stands_there_is_no_fight(faces, loaded):
    g = ring(2)
    challenge(g)
    n = len(g.told())
    first = g.pt.turn.active
    assert strikes(g, first, faces) is (faces == HIT)
    if loaded:
        g.reload()
    assert sparring.state(g.pt)["struck"] == [first]
    stand(g)
    g.settle()
    over, = [e.data for e in g.logged("spar_over")]
    assert over["idle"] and over["winner"] is None and g.pt.flags["sparwon_idle"] and not g.pt.flags.get("sparwon_pair")
    told = " ".join(g.told()[n:])
    assert "Поединка так и не вышло" in told and "на совесть" not in told and "перевязь" not in told and wraps(g) == 0
    well(g)
    feast(g, g.pt.turn.active)


def test_two_who_missed_each_other_did_fight():
    g = ring(2)
    challenge(g)
    a, b = sparring.fighters(g.pt)
    assert not strikes(g, a, MISS) and not strikes(g, b, MISS)
    stand(g)
    g.settle()
    over, = [e.data for e in g.logged("spar_over")]
    assert "idle" not in over and over["winner"] is None and g.pt.flags["sparwon_pair"] and wraps(g) == 1
    assert sum("Двое рубились" in t for t in g.told()) == 1
    well(g)
    for _ in range(4):
        g.do({"type": "end_turn", "hero": g.pt.turn.active})
        g.settle()
    assert wraps(g) == 1


def test_a_victory_needs_no_answer():
    g = ring(2, death="permadeath")
    challenge(g)
    a, b = sparring.fighters(g.pt)
    g.hero(b).hp = 1
    assert strikes(g, a, HIT)
    g.settle()
    over, = [e.data for e in g.logged("spar_over")]
    assert over["winner"] == a and "idle" not in over and g.pt.flags["sparwon_pair"] and wraps(g) == 1
    well(g)


def test_who_struck_is_known_for_one_bout_only():
    """Three heroes: the pair hardly begins (one miss, saved and loaded), the third one really fights with Тарас."""
    g = ring(3)
    challenge(g)
    strikes(g, sparring.fighters(g.pt)[0], MISS)
    g.reload()
    stand(g)
    assert sparring.fighters(g.pt) == ["c"] and sparring.state(g.pt)["struck"] == [] and sparring.state(g.pt)["blows"] == 0
    assert wraps(g) == 0
    fight(g)
    assert [bool(e.data.get("idle")) for e in g.logged("spar_over")] == [True, False]
    assert not g.pt.flags.get("sparwon_pair") and not g.pt.flags.get("sparwon_idle") and wraps(g) == 1
    well(g)


def test_a_bout_saved_before_it_was_known_who_struck_is_judged_as_before():
    g = ring(2)
    challenge(g)
    strikes(g, g.pt.turn.active, MISS)
    sparring.state(g.pt).pop("struck")
    g.reload()
    stand(g)
    g.settle()
    assert g.pt.flags["sparwon_pair"] and wraps(g) == 1
    well(g)


@pytest.mark.parametrize("name,own", [("lovchiy", "weapon.longbow.base"), ("rubaka", "weapon.axe.base"), ("volhv", "weapon.staff.frost"), ("shield", "weapon.mace.base")])
def test_everybody_fights_with_a_wooden_sabre_and_gets_the_own_weapon_back(name, own):
    g = ring(1, seed=3, heroes=(name,))
    a = g.hero("a")
    before = (dict(a.equipped), sorted(a.inventory), dict(a.base_stats), a.max_hp, list(a.abilities))
    assert a.equipped["weapon"] == own
    challenge(g)
    a = g.hero("a")
    assert a.equipped == before[0] | {"weapon": SABRE} and a.hp == a.max_hp, "armour and shield stay on"
    foe = foe_of(g, "a")
    acts = hero_actions(g.pt, g.ctx, "a")["characters"][foe]
    assert [(x["type"], x["weapon"], x["range"]) for x in acts] == [("attack", SABRE, 1)], "no bow across the yard, no fists"
    armed = [i for i in ability_options(g.pt, g.ctx, "a") if g.ctx.catalog.defs[i["id"]].attack is not None]
    assert all(i["reason"] == "ring_weapon" and not i["usable"] for i in armed)
    g.hero(foe).pos = g.hero(foe).pos.model_copy(update={"x": a.pos.x + 1, "y": a.pos.y})
    for i in armed:
        assert g.try_({"type": "use_ability", "hero": "a", "ability": i["id"], "target": foe}).rejection.code == "ring_weapon"
    assert g.try_({"type": "attack", "hero": "a", "target": foe, "unarmed": True}).rejection.code == "ring_weapon"
    for cmd in ({"type": "unequip", "hero": "a", "slot": "weapon"}, {"type": "equip", "hero": "a", "item": own}):
        assert g.try_(cmd).rejection.code == "spar_in_progress"
    g.dice.faces = [5, 5]
    turn(g)
    if sparring.state(g.pt):
        g.reload()                                  # the game is closed in the middle of the bout and opened again
        assert g.hero("a").equipped["weapon"] == SABRE
        fight(g)
    g.settle()
    blows = [e.data for e in g.logged("attack") if e.data["attacker"] == "a"]
    assert blows and {d["weapon"] for d in blows} == {SABRE}
    hits = [e.data["amount"] for e in g.logged("damage") if e.data["source"] == "a"]
    assert hits and set(hits) <= {4, 6}, "every hit takes the same whoever strikes; a double six takes two more"
    a = g.hero("a")
    assert (a.equipped, sorted(i for i in a.inventory if i != "sp.item.wrap"), a.base_stats, a.max_hp, a.abilities) == before
    assert any(i["usable"] for i in ability_options(g.pt, g.ctx, "a") if g.ctx.catalog.defs[i["id"]].attack is not None) or not armed
    well(g)


def test_the_story_waits_through_every_bout_and_then_goes_on():
    """Three heroes: during both bouts nobody sits down at the table, talks, takes or leaves; to walk and to strike is free."""
    g = ring(3)
    challenge(g)
    seen, table = set(), g.contact("table").id
    while sparring.state(g.pt):
        hero, i = g.pt.turn.active, sparring.state(g.pt)["i"]
        if i not in seen:
            seen.add(i)
            t = g.hero(table).pos
            here = g.hero(hero).pos.model_copy()
            free = next(c for c in ((t.x + dx, t.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                        if c != (t.x, t.y) and g._space().static_free(c) and not any(o.pos.cell() == c for o in g.pt.characters.values()))
            g.hero(hero).pos = here.model_copy(update={"x": free[0], "y": free[1]})
            Tx(g.pt, g.ctx).explore_around(g.hero(hero))
            assert g.try_({"type": "dialogue_start", "npc": table, "hero": hero}).rejection.code == "spar_in_progress"
            acts = hero_actions(g.pt, g.ctx, hero)
            assert next(x for x in acts["characters"][table] if x["type"] == "talk")["reason"] == "spar_in_progress"
            assert all(not x["available"] for o in acts["objects"].values() for x in (*o["interactions"], *o["take"])) and not acts["exits"]
            g.hero(hero).pos = here
            assert legal_moves(g.pt, g.ctx, hero) and g.dialogue() is None and not g.pt.flags.get("seated")
        turn(g)
    g.settle()
    assert seen == {0, 1} and g.logged("spar_started")[-1].data["heroes"] == ["c"]
    well(g)
    feast(g, g.pt.turn.active)


def test_an_ordinary_fight_knows_none_of_the_rules_of_the_ring():
    g = Party(1, heroes=("lovchiy",))
    g.jump("wood")
    spawn(g, "sp.enc.wolf")
    assert g.pt.combat and sparring.closed(g.pt) is None
    a = g.hero("a")
    assert a.equipped["weapon"] == "weapon.longbow.base"
    assert any(i["usable"] and i["target"] == "enemy" for i in ability_options(g.pt, g.ctx, "a"))
    g.do({"type": "unequip", "hero": "a", "slot": "weapon"})
    g.do({"type": "equip", "hero": "a", "item": "weapon.longbow.base"})


SABRE = "sp.weapon.sabre"


def spawn(g, enc):
    from app.game.catalog import OpSpawnEncounter
    from app.game.world_ops import safe_apply
    tx = Tx(g.pt, g.ctx)
    assert safe_apply(tx, [OpSpawnEncounter(op="spawn_encounter", encounter=enc)], g.hero("a"), g.hero("a"), "test")
    for e in g.pt.enemies():
        e.engaged = True
    g.do({"type": "end_turn", "hero": "a"})


@pytest.mark.parametrize("size", [1, 2, 3])
def test_a_ring_with_two_trainers_is_refused_before_anything_happens(size):
    from app.game.catalog import OpSetFlag, OpSpar
    from app.game.world_ops import preflight, safe_apply
    g = ring(size)
    defs = dict(g.ctx.catalog.defs)
    two = defs["sp.enc.spar"].model_copy(deep=True)
    two.members[0].count = 2
    ctx = replace(g.ctx, catalog=type(g.ctx.catalog)(defs=defs | {"sp.enc.spar": two}))
    tx = Tx(g.pt, ctx)
    ops = [OpSetFlag(op="set_flag", flag="sparon"), OpSpar(op="spar", encounter="sp.enc.spar", npc="mate", flag="sparwon", weapon=SABRE)]
    whole = g.pt.model_dump_json(exclude={"log_seq"})
    assert preflight(tx, ops, g.hero("a"), g.hero("a"), None) == "spar_one_foe:sp.enc.spar"
    assert not safe_apply(tx, ops, g.hero("a"), g.hero("a"), "test")
    assert g.pt.model_dump_json(exclude={"log_seq"}) == whole, "no flag, no enemy, nobody moved, no fight"
    wrong = [ops[1].model_copy(update={"weapon": "sp.item.wrap"})]
    assert preflight(Tx(g.pt, g.ctx), wrong, g.hero("a"), g.hero("a"), None) == "unknown_weapon:sp.item.wrap"


def test_the_workshop_does_not_publish_a_ring_that_cannot_be_held():
    """One trainer for a hero alone and two for a company: the check looks at every party the campaign takes."""
    from app.game import validate
    from app.game.catalog import Catalog
    v = edition()
    defs = dict(Party(1).ctx.catalog.defs)
    ring_ = defs["sp.enc.spar"].model_copy(deep=True)
    ring_.members.append(ring_.members[0].model_copy(update={"min_heroes": 3}))
    fair = next(s for s in v.campaign.scenes if s.id == "fair")
    for enc, bad in ((defs["sp.enc.spar"], 0), (ring_, 1)):
        sink = validate._Sink(None, False)
        m = v.maps[f"{fair.map_id}@{fair.map_version}"]
        validate._spawn_fit_checks(fair, m, validate.effective_placements(fair, m), Catalog(defs=defs | {"sp.enc.spar": enc}), Party(1).ctx.ruleset, 3, sink)
        assert ({i.code for i in sink.issues} == {"spar_cannot_be_held"}) is bool(bad)


def test_a_bout_begun_by_the_earlier_build_is_finished_as_it_was_begun():
    """A game saved in the ring before there were training weapons: no field of them in the state."""
    g = ring(1, seed=4)
    own = g.hero("a").equipped["weapon"]
    challenge(g)
    s = sparring.state(g.pt)
    g.hero("a").equipped["weapon"] = s["was"]["a"].pop("weapon")
    s.pop("weapon"), s.pop("blows")
    g.reload()
    fight(g)
    g.settle()
    assert g.hero("a").equipped["weapon"] == own and {e.data["weapon"] for e in g.logged("attack") if e.data["attacker"] == "a"} == {own}
    assert g.pt.flags["sparwon_win"] and wraps(g) == 1
    well(g)


def test_players_throw_their_own_dice():
    g = ring(2, seed=5)
    g.pt.dice_mode = "physical"
    challenge(g)
    n = 0
    while sparring.state(g.pt):
        turn(g)
        if g.pt.pending:
            n += 1
            p = g.pt.pending
            g.do({"type": "roll", "hero": p.hero, "check_id": p.id, "faces": [6, 6] if n % 2 else [1, 1]})
        assert n < 60
    g.settle()
    assert n > 2
    well(g)


@pytest.mark.parametrize("size", [1, 3])
@pytest.mark.parametrize("seed", range(3))
def test_the_trainer_too_begins_two_steps_away(size, seed):
    """The first turn teaches both things: a step, then a blow."""
    g = ring(size, seed=seed)
    challenge(g)
    while not sparring.state(g.pt)["foe"]:
        turn(g)
    g.settle()
    h, = sparring.fighters(g.pt)
    foe = g.pt.characters[sparring.state(g.pt)["foe"]]
    way = grid.distances_to(g._space(), [g.hero(h).pos.cell()])
    near = [way[c] for c in grid.neighbours(foe.pos.cell(), g._space().adjacency) if c in way]
    assert min(near) == 1, "one step, and he is within reach"
    x, y = g.hero(h).pos.cell()
    assert max(abs(x - foe.pos.x), abs(y - foe.pos.y)) == 2
