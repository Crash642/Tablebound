"""M13 — real-world challenges: judges (GM / the other hero / majority), no self-judging, tie -> no penalty,
voluntary refusal, solo policy, disconnect close, idempotent votes, single effect, privacy."""

import json

from app.game import challenges
from app.game.engine import Actor
from app.game.world_systems import world_view_fragments

from .world_factory import GM, HOST, hero, make_world, must, quest, refuse, start

P = Actor.player


def game(n=2, mode="no_gm", secret_slot=None):
    q = quest("q.joke", "real_world", instruction="Tell the table a short joke.", activation="initial",
              secret=secret_slot is not None, rewards=[{"op": "give_item", "item": "pot.heal"}])
    b = {"quest": "q.joke"}
    if secret_slot is not None:
        b.update(assigned_to="hero_slot", hero_slot=secret_slot)
    v = make_world(extra_defs=[q], quests=[b])
    names = ["ann", "bob", "cid", "dan"][:n]
    pt, ctx, out = start(v, [hero(h) for h in names], mode=mode)
    return pt, ctx, out


def vote(judge, verdict, cid="ch-1"):
    return {"type": "challenge_vote", "challenge": cid, "judge": judge, "verdict": verdict}


def ch(pt, cid="ch-1"):
    return pt.world["challenges"]["items"][cid]


def test_gm_judges_alone_and_result_applies_once():
    pt, ctx, _ = game(2, "gm")
    assert ch(pt)["judges"] == ["gm"] and ch(pt)["performer"] == "ann"
    refuse(pt, ctx, vote("bob", True), "not_a_judge", P("bob"))
    refuse(pt, ctx, vote(None, True), "not_a_judge", HOST)
    pt, _ = must(pt, ctx, vote(None, True), GM)
    assert ch(pt)["status"] == "passed" and pt.quests["q.joke"]["status"] == "done"
    assert pt.characters["ann"].inventory.count("pot.heal") == 1
    refuse(pt, ctx, vote(None, True), "challenge_closed", GM)
    assert pt.characters["ann"].inventory.count("pot.heal") == 1


def test_two_heroes_the_other_judges_performer_never_judges_self():
    pt, ctx, _ = game(2)
    assert ch(pt)["judges"] == ["bob"]
    refuse(pt, ctx, vote("ann", True), "not_a_judge", P("ann"))
    refuse(pt, ctx, vote("bob", True), "not_a_judge", P("ann"))        # cannot vote for someone else's hero
    pt, _ = must(pt, ctx, vote("bob", False), P("bob"))
    assert ch(pt)["status"] == "failed" and pt.quests["q.joke"]["status"] == "failed"
    assert "pot.heal" not in pt.characters["ann"].inventory


def test_three_heroes_majority_tie_is_neutral_and_votes_are_idempotent():
    pt, ctx, _ = game(3)
    assert ch(pt)["judges"] == ["bob", "cid"]
    pt, _ = must(pt, ctx, vote("bob", True), P("bob"))
    pt2, out = must(pt, ctx, vote("bob", True), P("bob"))             # repeat: nothing changes
    assert out.logs == [] and pt2.world == pt.world
    refuse(pt, ctx, vote("bob", False), "already_voted", P("bob"))
    assert ch(pt)["status"] == "open"
    tie, _ = must(pt, ctx, vote("cid", False), P("cid"))
    assert ch(tie)["status"] == "neutral" and tie.quests["q.joke"]["status"] == "active"
    hp = {h: c.hp for h, c in tie.characters.items()}
    assert hp == {h: c.hp for h, c in pt.characters.items()} and "pot.heal" not in tie.characters["ann"].inventory
    win, _ = must(pt, ctx, vote("cid", True), P("cid"))
    assert ch(win)["status"] == "passed" and win.quests["q.joke"]["status"] == "done"


def test_four_heroes_majority_decides_early():
    pt, ctx, _ = game(4)
    pt, _ = must(pt, ctx, vote("bob", True), P("bob"))
    pt, _ = must(pt, ctx, vote("cid", True), P("cid"))
    assert ch(pt)["status"] == "passed"
    refuse(pt, ctx, vote("dan", False), "challenge_closed", P("dan"))


def test_voluntary_refusal_is_neutral_without_penalty():
    pt, ctx, _ = game(2)
    refuse(pt, ctx, {"type": "challenge_refuse", "challenge": "ch-1"}, "forbidden", P("bob"))
    pt, _ = must(pt, ctx, {"type": "challenge_refuse", "challenge": "ch-1"}, P("ann"))
    assert ch(pt)["status"] == "refused" and pt.quests["q.joke"]["status"] == "active"
    assert pt.characters["ann"].hp == pt.characters["ann"].max_hp


def test_disconnected_judge_host_closes_on_cast_votes():
    pt, ctx, _ = game(3)
    pt, _ = must(pt, ctx, vote("bob", True), P("bob"))
    refuse(pt, ctx, {"type": "challenge_close", "challenge": "ch-1"}, "forbidden", P("bob"))
    pt, _ = must(pt, ctx, {"type": "challenge_close", "challenge": "ch-1"}, HOST)
    assert ch(pt)["status"] == "passed"
    pt, ctx, _ = game(3)
    pt, _ = must(pt, ctx, {"type": "challenge_close", "challenge": "ch-1"}, HOST)
    assert ch(pt)["status"] == "neutral"


def test_solo_not_assigned_unless_self_confirmation_is_allowed(monkeypatch):
    pt, ctx, out = game(1, "solo")
    assert "q.joke" not in pt.quests and not pt.world.get("challenges", {}).get("items")
    assert any(e.kind == "quest_not_assigned" and e.data["reason"] == "no_judge" for e in out.logs)
    monkeypatch.setattr(challenges, "self_confirm_allowed", lambda d: True)
    pt, ctx, _ = game(1, "solo")
    assert ch(pt)["self_confirm"] and ch(pt)["judges"] == []
    pt, _ = must(pt, ctx, vote("ann", True), P("ann"))
    assert pt.quests["q.joke"]["status"] == "done"


def test_instruction_only_for_performer_and_judges_secret_quest_never_shown():
    pt, ctx, out = game(3, secret_slot=1)                               # bob's secret motive
    c = ch(pt)
    assert c["performer"] == "bob" and c["judges"] == ["ann", "cid"]
    assert world_view_fragments(pt, "public")["challenges"] == []
    for h in ("ann", "bob", "cid"):
        frag = world_view_fragments(pt, "hero", h)["challenges"]
        assert frag[0]["instruction"] == "Tell the table a short joke." and "q.joke" not in json.dumps(frag)
    assert world_view_fragments(pt, "hero", "ann")["challenges"][0]["can_vote"]
    assert not world_view_fragments(pt, "hero", "bob")["challenges"][0]["can_vote"]
    assert all(e.audience in ("hero:bob", "gm") for e in out.logs if "q.joke" in json.dumps(e.data)
               or e.kind.startswith("challenge"))
    pt, out = must(pt, ctx, vote("ann", True), P("ann"))
    pt, out = must(pt, ctx, vote("cid", True), P("cid"))
    assert all(e.audience in ("hero:bob", "gm") for e in out.logs)
