"""Night task §3: the client draws the map's look from the engine's own geometry — a theme from the map's tags and
the blocked mask, only where explored (the shape of an unexplored area never leaves the server; the GM sees all)."""

from app.game.views import gm_view, map_theme, public_view

from .factory import hero, make_version, start_game


def test_theme_follows_the_tags_indoor_first():
    assert map_theme(["dungeon", "library"]) == "stone"
    assert map_theme(["mill", "indoor", "millers_letter"]) == "wood"
    assert map_theme(["ruins", "outdoor"]) == "ruins"
    assert map_theme(["road", "village", "outdoor"]) == "village"
    assert map_theme(["road", "forest", "outdoor"]) == "forest"
    assert map_theme(["road", "arena"]) == "arena"
    assert map_theme(["outdoor", "lodge"]) == "field"
    assert map_theme([]) == "field"


def test_walls_only_where_explored_and_all_for_the_gm():
    mask = ["#####", "#...#", "#...#", "#####"]
    v = make_version(mask=mask, entry=(1, 1))
    pt, ctx = start_game(v, [hero("bob")])
    pt.scenes["s1"].explored = ["11000", "11000", "00000", "00000"]
    t = public_view(pt, ctx)["scene"]["terrain"]
    assert t["theme"] == "field"
    assert t["walls"] == ["##...", "#....", ".....", "....."]
    assert gm_view(pt, ctx)["scene"]["terrain"]["walls"] == mask
