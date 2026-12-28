"""The eleven ends of the Seventh Spoon, each reached from the first step at the wedding by the commands of a player.

Nothing is written into the state by hand (``spoon_walk``). The faces of the checks are given, so this proves that the
way exists and where it leads, not how often a party gets there. The end of a party that simply dies is a thing apart:
it has no story fact behind it."""
import functools

import pytest

from game.spoon_walk import ENDS, FINS, Lost, Walk, road


@functools.lru_cache(maxsize=None)
def top(size, trust, drunk=False):
    return Walk(size).walk(road(size, trust, drunk))


def reason(g):
    return [e.data["reason"] for e in g.logged("outcome")]


@pytest.mark.parametrize("name", ENDS)
def test_every_end_is_reached_from_the_wedding(name):
    end = ENDS[name]
    g = top(1, end.trust).branch()
    assert not g.true() & (FINS | {"seventh", "broken", "yardend", "millend"}), "the hill is entered with no end decided"
    g.finish(end)
    step, before = g.turned
    assert set(end.needs) <= before and not set(end.lacks) & before
    assert not before & FINS
    assert g.true() & FINS == {end.flag}, step
    assert (g.pt.scene, g.pt.outcome, reason(g)) == (end.scene, end.outcome, ["terminal_scene"])


@pytest.mark.parametrize("name", ["1", "6a", "10"])
def test_three_heroes_come_to_the_same_end(name):
    end = ENDS[name]
    g = top(3, end.trust).branch().finish(end)
    assert g.true() & FINS == {end.flag} and (g.pt.scene, g.pt.outcome) == (end.scene, end.outcome)


def test_who_drank_the_honey_must_wash_the_water_first():
    from game.spoon_walk import RITE, WASHED
    g = top(1, True, True)
    assert "ate" in g.true()
    lost = g.branch().walk(RITE)
    assert "seventh" in lost.true() and not lost.true() & FINS, "the rite is not torn, the story goes on in the yard"
    won = g.branch().walk(WASHED)
    assert won.true() & FINS == {"fin1"}


def test_without_a_change_of_heart_katrusia_cannot_be_let_go():
    g = top(1, False).branch()
    with pytest.raises(Lost):
        g.walk(ENDS["4"].way)
    assert not g.true() & FINS


@pytest.mark.parametrize("size", [1, 3])
def test_a_party_that_dies_has_no_end_of_the_story(size):
    g = Walk(size).walk(road(size, slope=False))
    g.still = True
    g.walk("p1:hit")
    assert g.pt.outcome == "defeat" and reason(g) == ["all_heroes_dead"]
    assert g.pt.scene == "slope" and not g.true() & FINS


@pytest.mark.parametrize("size, patrol, guard", [(1, [4, 5], [9]), (2, [6, 7], [12]), (3, [6, 7], [12])])
def test_the_patrol_and_the_guard_are_lighter_for_one_hero_only(size, patrol, guard):
    """Measured balance: one hero alone met both of these fights in the strength of a company."""
    seen = []

    class Watch(Walk):
        def fight(self, max_steps=400):
            seen.append(sorted(e.max_hp for e in self.pt.characters.values()
                               if e.side == "enemy" and e.alive and e.pos.scene == self.pt.scene))
            super().fight(max_steps)

    Watch(size).walk(road(size) + "guard:hit guard:strike")
    assert seen == [patrol, guard]
