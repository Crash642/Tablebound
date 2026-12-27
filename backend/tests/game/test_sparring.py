"""The training fight (op ``spar``): one hero with the trainer, two with each other, three — a pair and the odd one with
the trainer. Real turns, dice and damage; whoever is down gets up at once, and nothing of the fight reaches the game."""
from __future__ import annotations

import random

import pytest

from app.game import sparring
from app.game.effects import deal_damage
from app.game.engine import Tx, hero_actions, legal_moves
from app.game.state import StatusInst
from app.game.views import public_view
from app.game.world_systems import world_view_fragments
from game.spoon_party import Dice, Party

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
    while sparring.state(g.pt):             # the hero only waits, with the last bit of strength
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


def test_a_bout_without_blows_is_stopped():
    g = ring(1)
    challenge(g)
    g.dice.low = True
    turns = fight(g, attack=False)
    assert len(turns) <= sparring.ROUNDS and g.logged("spar_over")[-1].data["winner"] is None
    assert g.pt.flags["sparwon_draw"]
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
