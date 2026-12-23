"""Stabilization D38: the quest tab shows the pinned definition's name and a readable goal with real progress, never
the technical id; another hero's secret motive is still not shown."""

import json

from app.game.engine import Actor
from app.game.views import gm_view, hero_view, public_view

from .world_factory import hero, make_world, must, quest, scene, start


def test_quest_shows_pinned_name_and_goal_not_the_id():
    q = quest("bt.quest.signal", "defeat", target="pot.heal", count=2, activation="initial")
    q["name"] = "Сигнальный огонь"
    secret = quest("q.motive", "flag", flag="never", activation="initial", secret=True)
    v = make_world([scene()], extra_defs=[q, secret], quests=[{"quest": "bt.quest.signal"}, {"quest": "q.motive"}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="no_gm")
    shown = {x["id"]: x for x in public_view(pt, ctx, [])["quests"]}
    s = shown["bt.quest.signal"]
    assert s["name"] == "Сигнальный огонь" and s["name"] != s["id"]
    assert s["goal"]["type"] == "defeat" and s["goal"]["count"] == 2 and s["goal"]["target"]
    assert "q.motive" not in shown
    if pt.quests.get("q.motive", {}).get("hero"):
        owner = pt.quests["q.motive"]["hero"]
        other = "bob" if owner == "ann" else "ann"
        assert "q.motive" not in {x["id"] for x in hero_view(pt, ctx, other, [], controlled=[other])["quests"]}


def _journal():
    """A party quest of two steps and ann's own motive of two steps, one step of each taken, then both finished."""
    party, own = (quest(i, "collect", target="pot.heal", count=2, activation="initial", secret=i == "q.motive") for i in ("q.party", "q.motive"))
    party.update(flavor="Соберите склянки.", hint="Соберите склянки.", done_text="Склянок хватит.")
    own.update(name="Тайный долг", flavor="Никому не говорите.", hint="Спрячьте две.", done_text="Долг уплачен.")
    v = make_world([scene()], extra_defs=[party, own],
                   quests=[{"quest": "q.party"}, {"quest": "q.motive", "assigned_to": "hero_slot", "hero_slot": 0}])
    pt, ctx, _ = start(v, [hero("ann"), hero("bob")], mode="gm")
    return pt, ctx


def _gain(pt, ctx):
    from app.game.engine import Tx
    pt = pt.model_copy(deep=True)
    Tx(pt, ctx).give_item(pt.characters["ann"], "pot.heal", "test")
    return pt


def _cards(view):
    return {q["id"]: q for q in view["quests"]}


def test_the_progress_of_a_quest_is_told_and_a_private_one_stays_its_owners():
    pt, ctx = _journal()
    pt = _gain(pt, ctx)
    for view in (public_view(pt, ctx, []), hero_view(pt, ctx, "bob", [], controlled=["bob"])):
        assert _cards(view)["q.party"]["goal"]["done"] == 1                     # the state counts in numbers
        assert "Тайный долг" not in json.dumps(view, ensure_ascii=False) and "q.motive" not in json.dumps(view)
    assert _cards(hero_view(pt, ctx, "ann", []))["q.motive"]["goal"]["done"] == 1
    assert _cards(gm_view(pt, ctx, []))["q.motive"]["goal"]["done"] == 1


def test_a_finished_quest_has_its_outcome_and_no_hint_and_a_failed_one_no_outcome():
    pt, ctx = _journal()
    failed, _ = must(pt, ctx, {"type": "gm_quest_fail", "quest": "q.party"}, Actor(role="gm"))
    card = _cards(public_view(failed, ctx, []))["q.party"]
    assert card["status"] == "failed" and "done_text" not in card and "hint" not in card
    done = _gain(_gain(pt, ctx), ctx)
    card = _cards(public_view(done, ctx, []))["q.party"]
    assert (card["status"], card["done_text"]) == ("done", "Склянок хватит.") and "hint" not in card
    assert _cards(hero_view(done, ctx, "ann", []))["q.motive"]["done_text"] == "Долг уплачен."
    for view in (public_view(done, ctx, []), hero_view(done, ctx, "bob", [], controlled=["bob"])):
        assert "Долг" not in json.dumps(view, ensure_ascii=False) and "q.motive" not in json.dumps(view)
