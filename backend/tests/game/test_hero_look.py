"""B5.2: the public key of a hero's picture: the ready-made hero it was made from, kept by the party's own state."""
from app.game.views import gm_view, hero_view, public_view
from game.spoon_party import Party, edition

ROLES = "cossack shield vityaz rubaka lovchiy chumak volhv znahar kobzar plastun".split()


def looks(view):
    return [h["look"] for h in view["heroes"]]


def test_all_ten_ready_made_heroes_carry_their_key_to_every_screen_and_through_a_save():
    for n in range(0, 10, 3):
        roles = (ROLES + ROLES)[n:n + 3]
        p = Party(3, heroes=roles, read=False)
        want = ["sp.hero." + r for r in roles]
        p.reload()
        for view in (public_view(p.pt, p.ctx), gm_view(p.pt, p.ctx), hero_view(p.pt, p.ctx, "b")):
            assert looks(view) == want
        assert hero_view(p.pt, p.ctx, "b")["me"]["look"] == want[1]
        assert all("look" not in c for c in gm_view(p.pt, p.ctx)["npcs"] + gm_view(p.pt, p.ctx)["enemies"])


def test_two_of_one_kind_keep_the_same_look():
    p = Party(2, heroes=("volhv", "volhv"), read=False)
    assert looks(public_view(p.pt, p.ctx)) == ["sp.hero.volhv"] * 2


def test_a_hero_made_by_hand_takes_the_only_ready_made_one_of_its_class_and_nothing_is_guessed_otherwise():
    p = Party(1, heroes=("volhv",), read=False)
    ch = p.pt.characters["a"]
    ch.template_id = None
    assert looks(public_view(p.pt, p.ctx)) == ["sp.hero.volhv"]
    ch.class_id = "class.class.rogue"               # allowed in the campaign, no ready-made hero of it
    assert looks(public_view(p.pt, p.ctx)) == [None]
    ch.class_id = None
    assert looks(public_view(p.pt, p.ctx)) == [None]


def test_each_class_of_the_ready_made_heroes_is_theirs_alone():
    defs = edition().defs
    ready = [d for d in defs.values() if d["kind"] == "hero_template"]
    assert sorted(d["id"] for d in ready) == sorted("sp.hero." + r for r in ROLES)
    assert len({d["class_id"] for d in ready}) == len(ready)
