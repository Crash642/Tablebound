"""A device controlling several heroes (solo PC) gets a hero view with legal moves for every hero it controls."""

from app.store.playthroughs import Audience, EngineAdapter

from tests.game.factory import hero, make_version, start_game


def test_multi_hero_device_gets_hero_view_with_moves_for_all_controlled_heroes():
    version = make_version()
    pt, _ = start_game(version, [hero("ann"), hero("bob")], mode="solo")
    v = EngineAdapter().view(pt.model_dump(mode="json"), version.model_dump(mode="json"),
                             Audience("heroes", ("ann", "bob")))
    assert v["viewer"] == "ann"
    assert set(v["legal_moves_by_hero"]) == {"ann", "bob"}
    assert set(v["mine"]) == {"ann", "bob"} and "inventory" in v["mine"]["bob"]
    assert "rng_seed" not in str(v)


def test_public_audience_still_gets_the_public_view():
    version = make_version()
    pt, _ = start_game(version, [hero("ann"), hero("bob")], mode="no_gm")
    v = EngineAdapter().view(pt.model_dump(mode="json"), version.model_dump(mode="json"), Audience("public"))
    assert "me" not in v and "legal_moves_by_hero" not in v and "mine" not in v
