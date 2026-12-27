"""A question to the whole party (``DialogueNode.party``): one voice each, one decision, one deed, one record."""
from __future__ import annotations

import itertools

import pytest

from app.game.engine import Actor, apply
from game.spoon_party import Party
from game.test_spoon_pilot import BEEN

NIGHT = (*BEEN, "towel", "handfree", "broke", "confess", "trust", "yavcame", "heardbind", "heardgive", "heardmill")


def court(size, mode=None, heroes=("vityaz", "lovchiy", "znahar")):
    """The yard, everything is known, the question of all questions is open."""
    g = Party(size, mode=mode, heroes=heroes)
    g.jump("court", *NIGHT)
    g.open("a", "cat")
    g.select(next(o for o in g.choices() if o.startswith("decide")))
    g.select("c_all")
    assert g.node() == "vote"
    return g


def lists(g, hero):
    return {o["id"] for o in g.dialogue()["party"]["ballots"][hero] if o["available"]}


def voice(g, hero, option, ok=True, **more):
    s = g.dialogue()
    cmd = {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": option, "hero": hero} | more
    if not ok:
        return g.try_(cmd).rejection.code
    return g.do(cmd)


def decided(g, since=0):
    return [e.data for e in g.logs[since:] if e.kind == "dialogue_choice" and e.data.get("node") == "vote"]


BIND, MILL, GIVE = "yes", "go1", "yes2"


def test_alone_one_word_decides():
    g = court(1)
    assert "party" not in g.dialogue()
    g.select(MILL)
    assert g.pt.flags["gomill"] and len(decided(g)) == 1


def test_one_player_who_leads_everybody_decides_once():
    g = court(3, mode="solo")
    assert "party" not in g.dialogue()
    g.select(MILL)
    assert g.pt.flags["gomill"] and len(decided(g)) == 1


@pytest.mark.parametrize("size", [2, 3])
def test_all_agree_and_it_is_done_at_the_last_voice(size):
    g = court(size)
    turn = g.pt.turn.active
    for h in "abc"[:size - 1]:
        voice(g, h, MILL)
        assert not g.pt.flags.get("gomill") and g.dialogue()["party"]["votes"][h] == MILL
    voice(g, "abc"[size - 1], MILL)
    g.settle()
    assert g.pt.flags["gomill"] and [d["party"] for d in decided(g)] == ["agreed"]
    assert g.pt.turn.active == turn and not g.pt.turn.acted, "the question was nobody's turn"


def test_the_larger_part_decides_for_three():
    for odd in range(3):
        g = court(3)
        for i, h in enumerate("abc"):
            voice(g, h, BIND if i == odd else MILL)
        g.settle()
        d, = decided(g)
        assert d["party"] == "majority" and d["option"] == MILL and d["hero"] != "abc"[odd], "it is done by one who wanted it"
        assert g.pt.flags["gomill"] and not g.pt.flags.get("fin3")


@pytest.mark.parametrize("faces,winner", [([6, 5, 1, 2], "a"), ([1, 2, 6, 5], "b"), ([3, 3, 2, 4, 6, 6, 1, 3], "a"), ([1, 5, 3, 3, 1, 1, 4, 4], "b")])
def test_two_who_differ_throw_the_dice_and_only_equal_throws_are_repeated(faces, winner):
    g = court(2, heroes=("kobzar", "rubaka"))
    voice(g, "a", BIND)
    g.dice.faces = list(faces)
    n = len(g.logs)
    voice(g, "b", MILL)
    g.settle()
    checks = [e.data for e in g.logs[n:] if e.kind == "check"]
    assert [c["actor"] for c in checks] == ["a", "b"] * (len(faces) // 4) and not g.dice.faces
    assert all(c["kind"] == "dispute" and c["modifier"] == 0 and c["total"] == sum(c["faces"]) for c in checks), "bare dice"
    d, = decided(g)
    assert (d["party"], d["hero"], d["option"]) == ("dispute", winner, BIND if winner == "a" else MILL)
    assert bool(g.pt.flags.get("fin3")) is (winner == "a") and bool(g.pt.flags.get("gomill")) is (winner == "b")


def test_three_who_all_differ_throw_and_the_equal_best_throw_again():
    g = court(3)
    voice(g, "a", BIND)
    voice(g, "b", MILL)
    g.dice.faces = [4, 4, 5, 3, 1, 2, 1, 1, 2, 2]          # a and b are equal, c is out; then b
    voice(g, "c", GIVE)
    g.settle()
    assert [e.data["actor"] for e in g.logged("check")][-5:] == ["a", "b", "c", "a", "b"]
    d, = decided(g)
    assert (d["party"], d["hero"], d["option"]) == ("dispute", "b", MILL)


def test_no_combination_leaves_the_question_open():
    for size in (2, 3):
        for votes in itertools.product((BIND, MILL, GIVE), repeat=size):
            g = court(size)
            g.dice.faces = [6, 6, 1, 1, 2, 2]
            for h, o in zip("abc", votes):
                voice(g, h, o)
            g.settle()
            assert len(decided(g)) == 1 and decided(g)[0]["option"] in votes, votes
            assert not (g.dialogue() or {}).get("party")


def test_a_voice_is_given_once_and_the_same_packet_changes_nothing():
    g = court(3)
    voice(g, "a", MILL)
    seen = g.dialogue()["party"]["votes"].copy()
    rev = len(g.logged("dialogue_vote"))
    voice(g, "a", MILL)
    assert g.dialogue()["party"]["votes"] == seen and len(g.logged("dialogue_vote")) == rev
    assert voice(g, "a", BIND, ok=False) == "already_voted"
    assert voice(g, "b", "go3", ok=False) == "unknown_option", "an answer that is not on the list"
    old = g.dialogue()
    voice(g, "b", MILL)
    voice(g, "c", MILL)
    late = {"type": "dialogue_choose", "session": old["id"], "step": old["step"], "option": MILL, "hero": "c"}
    assert g.try_(late).rejection.code in ("stale_choice", "no_dialogue", "dialogue_closed")
    assert len(decided(g)) == 1


def test_nobody_walks_away_from_a_vote_that_has_begun():
    g = court(2)
    voice(g, "a", MILL)
    s = g.dialogue()
    assert g.try_({"type": "dialogue_leave", "session": s["id"]}).rejection.code == "answer_needed"
    g.reload()                                              # a save, a phone that comes back
    assert g.dialogue()["party"]["votes"] == {"a": MILL} and lists(g, "b") >= {BIND, MILL}
    voice(g, "b", MILL)
    assert g.pt.flags["gomill"]


def as_player(g, *heroes):
    """A phone of these heroes."""
    ctx = g.ctx
    return type(ctx)(**{**ctx.__dict__, "actor": Actor("player", heroes=frozenset(heroes))})


def test_a_phone_answers_for_its_own_hero_only():
    g = court(2)
    s = g.dialogue()
    cmd = {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": MILL}
    assert apply(g.pt, cmd | {"hero": "b"}, as_player(g, "a")).rejection.code == "forbidden"
    r = apply(g.pt, cmd, as_player(g, "b"))                 # one hero on the phone: no need to name it
    assert r.ok and r.state.world["dialogue"]["active"]["party"]["votes"] == {"b": MILL}


def test_the_host_goes_on_without_the_lost_phone_but_not_without_any_voice():
    g = court(3)
    s = g.dialogue()
    skip = {"type": "dialogue_skip_wait", "talk": s["id"], "step": s["step"]}
    assert g.try_(skip).rejection.code == "nobody_voted"
    voice(g, "a", BIND)
    voice(g, "b", MILL)
    assert g.try_(skip | {"heroes": ["a"]}).rejection.code == "not_awaited"
    g.dice.faces = [1, 1, 5, 5]
    g.do(skip)
    g.settle()
    assert [e.data["skipped"] for e in g.logged("dialogue_wait_skipped")] == [["c"]]
    assert decided(g)[0]["party"] == "dispute" and g.pt.flags["gomill"]


def test_real_dice_are_thrown_one_after_another():
    g = Party(2)
    g.pt.dice_mode = "physical"
    g.jump("court", *NIGHT)
    g.open("a", "cat")
    g.select(next(o for o in g.choices() if o.startswith("decide")))
    g.select("c_all")
    voice(g, "a", BIND)
    voice(g, "b", MILL)
    for h, faces in (("a", [2, 3]), ("b", [4, 1]), ("a", [1, 1]), ("b", [1, 2])):
        assert g.pt.pending.hero == h and g.pt.pending.kind == "dispute"
        g.do({"type": "roll", "hero": h, "check_id": g.pt.pending.id, "faces": faces})
    assert g.pt.pending is None and g.pt.flags["gomill"] and decided(g)[0]["hero"] == "b"


def test_the_wedding_shows_the_rule_first():
    g = Party(2)
    g.jump("fair", "met", "downbarrel", "breadout", "dayep")
    g.do({"type": "end_turn", "hero": g.pt.turn.active})
    g.settle()
    g.open("a", "fed2")
    g.select("evening")
    g.forward()
    g.open("a", "dance")
    p = g.dialogue()["party"]
    assert p["mode"] == "vote" and lists(g, "a") == lists(g, "b") >= {"f_dance1", "f_sabre1"}
    g.dice.faces = [1, 1, 3, 3]
    voice(g, "a", "f_dance1")
    voice(g, "b", "f_sabre1")
    g.settle()
    assert g.pt.flags["sparfree"] and not g.pt.flags.get("dancefree") and g.pt.flags["chosen"]
