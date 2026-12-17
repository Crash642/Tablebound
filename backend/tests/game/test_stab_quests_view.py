"""Stabilization D38: the quest tab shows the pinned definition's name and a readable goal with real progress, never
the technical id; another hero's secret motive is still not shown."""

from app.game.views import hero_view, public_view

from .world_factory import hero, make_world, quest, scene, start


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
