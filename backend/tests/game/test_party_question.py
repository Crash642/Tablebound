"""A question to the whole party (``DialogueNode.party``): one voice each, one decision, one deed, one record."""
from __future__ import annotations

import itertools
import json

import pytest

from app.game.engine import Actor, apply
from app.game.world_systems import world_view_fragments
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


def phones(g):
    """Every hero is played from a phone of its own."""
    for h in g.pt.heroes:
        g.pt.characters[h].controller = f"device:{h}"
    return g


def without(g, hero):
    s = g.dialogue()
    return {"type": "dialogue_skip_wait", "talk": s["id"], "step": s["step"], "hero": hero}


def test_the_host_goes_on_without_one_lost_phone_and_everybody_else_still_answers():
    g = phones(court(3))
    voice(g, "a", BIND)
    assert g.try_(without(g, "a")).rejection.code == "not_awaited", "a voice given is never thrown away"
    g.do(without(g, "c"))
    s = g.dialogue()
    assert s and s["party"]["heroes"] == ["a", "b"] and s["party"]["votes"] == {"a": BIND}, "b is still thinking"
    assert not decided(g) and not g.pt.flags.get("gomill") and not g.pt.flags.get("fin3")
    assert g.try_(without(g, "c")).rejection.code == "not_awaited"
    g.dice.faces = [1, 1, 5, 5]
    voice(g, "b", MILL)
    g.settle()
    assert [e.data["skipped"] for e in g.logged("dialogue_wait_skipped")] == [["c"]]
    assert decided(g)[0]["party"] == "dispute" and g.pt.flags["gomill"] and len(decided(g)) == 1


def test_the_last_one_awaited_is_lost_and_the_given_voices_decide():
    g = phones(court(3))
    voice(g, "a", MILL)
    voice(g, "b", MILL)
    g.do(without(g, "c"))
    g.settle()
    assert g.pt.flags["gomill"] and [d["party"] for d in decided(g)] == ["agreed"]


def test_somebody_has_to_answer_and_a_hero_of_the_computer_is_not_lost():
    g = phones(court(2))
    g.do(without(g, "a"))                      # nobody has answered yet: the other one decides alone
    assert g.try_(without(g, "b")).rejection.code == "nobody_voted"
    g.pt.characters["b"].controller = "pc"
    assert g.try_(without(g, "b")).rejection.code == "answers_here"
    s = g.dialogue()
    whole = {"type": "dialogue_skip_wait", "talk": s["id"], "step": s["step"]}
    assert not g.try_(whole).ok, "there is no command that drops everybody"
    voice(g, "b", MILL)
    g.settle()
    assert g.pt.flags["gomill"] and len(decided(g)) == 1


def test_the_phone_that_comes_back_still_answers_while_the_question_is_open():
    g = phones(court(3))
    voice(g, "a", BIND)
    g.do(without(g, "c"))
    g.reload()
    assert world(g, "c")["party"]["seats"][0]["options"], "its list is still there"
    assert world(g, "c")["party"]["left_out"] == ["c"]
    voice(g, "c", MILL)
    assert g.dialogue()["party"]["heroes"] == ["a", "b", "c"] and not decided(g), "counted again; b still thinks"
    voice(g, "b", MILL)
    g.settle()
    assert decided(g)[0]["party"] == "majority" and g.pt.flags["gomill"]


def world(g, hero=None):
    """The open question as the shared screen (or the phone of ``hero``) gets it."""
    return world_view_fragments(g.pt, "hero" if hero else "public", hero)["dialogue"]


@pytest.mark.parametrize("before", [True, False], ids=["then_given_to_the_computer", "played_from_the_computer"])
def test_the_shared_screen_never_learns_the_voice_of_a_hero_of_the_computer(before):
    g = phones(court(3))
    if not before:
        g.pt.characters["a"].controller = "pc"
        assert [s["hero"] for s in world(g)["party"]["seats"]] == ["a"], "it can be answered from the computer"
    voice(g, "a", MILL)
    g.pt.characters["a"].controller = "pc"
    q = world(g)
    assert q["party"]["voted"] == ["a"] and q["party"]["seats"] == [] and q["options"] == []
    assert "vote" not in json.dumps(q["party"]["seats"]) and all("option" not in e.data for e in g.logged("dialogue_vote"))
    host = Actor("player", heroes=frozenset({"a"}))        # the computer sends for its own hero
    s = g.dialogue()
    ctx = type(g.ctx)(**{**g.ctx.__dict__, "actor": host})
    for o in (MILL, BIND):                                  # whatever is tried, the refusal is the same
        r = apply(g.pt, {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": o, "hero": "a"}, ctx)
        assert r.rejection.code == "already_voted"
    assert world(g, "b")["party"]["voted"] == ["a"] and [x["hero"] for x in world(g, "b")["party"]["seats"]] == ["b"]
    voice(g, "b", MILL)
    voice(g, "c", BIND)
    g.settle()
    assert decided(g)[0]["party"] == "majority" and len(decided(g)) == 1


# ------------------------------------------------------------------ Фёдор wavers: the second question is everybody's too

STOP, GO = "stop", "go"


def wavers(size, mode=None):
    """The party has decided to let him go, and he has lost his nerve."""
    g = court(size, mode=mode)
    if "party" in g.dialogue():
        for i, h in enumerate("abc"[:size]):
            voice(g, h, MILL if i == 2 else GIVE)            # one of three was against it
        g.settle()
        assert decided(g)[-1]["option"] == GIVE
        g.forward()
    else:
        g.select(GIVE)
        g.forward()
    assert g.node() == "waver" and g.pt.flags["wavered"]
    return g


def ended(g):
    return [e.data for e in g.logged("dialogue_choice") if e.data.get("node") == "waver"]


@pytest.mark.parametrize("size,mode", [(1, None), (3, "solo")])
@pytest.mark.parametrize("word,flag", [(GO, "fin5"), (STOP, "stopped")])
def test_one_player_still_answers_the_second_question_alone(size, mode, word, flag):
    g = wavers(size, mode)
    assert "party" not in g.dialogue()
    g.select(word)
    assert g.pt.flags[flag] and len(ended(g)) == 1


def test_the_last_one_alive_decides_alone():
    g = wavers(2)
    g.hero("b").alive, g.hero("b").hp = False, 0
    g.leave()
    g.open("a", "cat")
    assert g.node() == "waver" and "party" not in g.dialogue()
    g.select(GO)
    assert g.pt.flags["fin5"]


def test_one_of_three_cannot_end_the_story_for_all():
    g = wavers(3)
    q = g.dialogue()["party"]
    assert q["mode"] == "vote" and q["heroes"] == ["a", "b", "c"] and all(lists(g, h) == {STOP, GO} for h in "abc")
    # before anybody has spoken the party may go back to the map; whoever comes up again finds the question of all
    for h in "abc":
        g.leave()
        assert g.dialogue() is None and not g.pt.flags.get("fin5")
        g.open(h, "cat")
        assert g.node() == "waver" and g.dialogue()["party"]["mode"] == "vote" and not g.dialogue()["party"]["votes"]
    s = g.dialogue()
    voice(g, "c", GO)
    assert not g.pt.flags.get("fin5") and not g.pt.flags.get("stopped"), "one voice is one voice"
    for h in "abc":                                          # and now nobody walks away from it
        out = apply(g.pt, {"type": "dialogue_leave", "session": s["id"]}, as_player(g, h))
        assert out.rejection.code in ("answer_needed", "forbidden")
        assert g.try_({"type": "dialogue_start", "hero": h, "npc": g.contact("cat").id}).rejection
    g.reload()
    assert g.dialogue()["party"]["votes"] == {"c": GO} and lists(g, "a") == {STOP, GO}
    voice(g, "c", GO)
    assert voice(g, "c", STOP, ok=False) == "already_voted"
    voice(g, "a", STOP)
    assert not g.pt.flags.get("stopped")
    voice(g, "b", STOP)
    late = {"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": GO, "hero": "c"}
    assert g.try_(late).rejection.code == "stale_choice"
    g.settle()
    d, = ended(g)
    assert (d["option"], d["party"]) == (STOP, "majority") and g.pt.flags["stopped"] and not g.pt.flags.get("fin5")
    # back at the common decision: the way that was called off is closed, the last word is again everybody's
    g.forward()
    assert g.node() == "choice"
    g.select("c_all")
    assert g.node() == "vote" and all(lists(g, h) >= {BIND, MILL} and GIVE not in lists(g, h) for h in "abc")
    for h in "abc":
        voice(g, h, MILL)
    g.settle()
    assert g.pt.flags["gomill"] and not g.pt.flags.get("fin5") and g.pt.outcome is None


def test_the_party_may_step_back_and_the_story_ends_once():
    g = wavers(3)
    s = g.dialogue()
    for h in "abc":
        voice(g, h, STOP if h == "b" else GO)
    assert g.try_({"type": "dialogue_choose", "session": s["id"], "step": s["step"], "option": GO, "hero": "a"}).rejection
    g.settle()
    d, = ended(g)
    assert (d["option"], d["party"]) == (GO, "majority") and g.pt.flags["fin5"] and not g.pt.flags.get("stopped")
    assert sum("поправляет ему сбившийся ворот" in t for t in g.told()) == 1


@pytest.mark.parametrize("faces,flag", [([6, 6, 1, 1], "fin5"), ([1, 1, 6, 6], "stopped")])
def test_two_who_differ_about_the_last_word_throw_the_dice(faces, flag):
    g = wavers(2)
    voice(g, "a", GO)
    g.dice.faces = list(faces)
    voice(g, "b", STOP)
    g.settle()
    d, = ended(g)
    assert d["party"] == "dispute" and g.pt.flags[flag] and bool(g.pt.flags.get("fin5")) != bool(g.pt.flags.get("stopped"))


@pytest.mark.parametrize("moved", [False, True], ids=["phones", "one_is_given_to_the_computer"])
def test_nobody_learns_the_last_word_before_it_is_decided(moved):
    g = phones(wavers(3))
    before = len(g.logs)
    voice(g, "a", GO)
    if moved:
        g.pt.characters["a"].controller = "pc"
    for _ in range(2):
        q = world(g)["party"]
        assert q["voted"] == ["a"] and q["seats"] == [] and GO not in json.dumps(q) and "Высвободить" not in json.dumps(world(g), ensure_ascii=False)
        assert [x["vote"] for x in world(g, "b")["party"]["seats"]] == [None]
        assert all(not {"option", "text"} & set(e.data) for e in g.logs[before:] if e.kind == "dialogue_vote")
        assert not [e for e in g.logs[before:] if e.kind == "dialogue_choice"]
        mine = world(g, "a")["party"]["seats"][0]
        assert next(o["text"] for o in mine["options"] if o["id"] == mine["vote"]).startswith("Высвободить"), "the own phone shows the own word"
        g.reload()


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
