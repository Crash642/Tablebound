"""D1-07: the launch form knows the campaign's real party rules before a lobby exists, and an invalid choice
never leaves a playthrough behind. On b6ba843 the form offered permadeath for a lenient-only campaign, created
the lobby first and only then got the refusal (an extra playthrough that could never start)."""

from app.store.db import PlaythroughRow
from tests.play.conftest import P, publish


def _count(env) -> int:
    with env.svc.store.sm() as db:
        return db.query(PlaythroughRow).count()


def test_public_card_carries_the_death_rules(env):
    publish(env.svc, party={"death_modes": ["lenient"]}, cid="camp.lenient")
    cards = {c["campaign_id"]: c for c in env.pc.get("/api/v2/catalog").json()}
    assert cards["camp.lenient"]["death_modes"] == ["lenient"]
    assert sorted(cards["camp.test"]["death_modes"]) == ["lenient", "permadeath"]
    assert "scenes" not in cards["camp.lenient"]                         # still the public card only


def test_invalid_launch_choice_creates_nothing(env):
    publish(env.svc, party={"death_modes": ["lenient"], "modes": ["no_gm", "solo"]}, cid="camp.lenient")
    base = {"hero_count": 1, "dice_mode": "digital", "display": False, "figures": "virtual"}
    before = _count(env)
    bad = env.pc.post(f"{P}/lobbies", json={"campaign_id": "camp.lenient", "version": 1, "mode": "solo",
                                            "settings": base | {"death_mode": "permadeath"}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "death_mode_not_allowed"
    too_many = env.pc.post(f"{P}/lobbies", json={"campaign_id": "camp.lenient", "version": 1, "mode": "solo",
                                                 "settings": base | {"death_mode": "lenient", "hero_count": 9}})
    assert too_many.status_code == 422
    gm = env.pc.post(f"{P}/lobbies", json={"campaign_id": "camp.lenient", "version": 1, "mode": "gm"})
    assert gm.status_code == 422 and gm.json()["error"]["code"] == "mode_not_allowed"
    assert _count(env) == before                                          # nothing was created
    ok = env.pc.post(f"{P}/lobbies", json={"campaign_id": "camp.lenient", "version": 1, "mode": "solo",
                                           "settings": base | {"death_mode": "lenient", "figures": "physical"}})
    assert ok.status_code == 201, ok.text
    assert ok.json()["settings"]["death_mode"] == "lenient" and ok.json()["settings"]["figures"] == "physical"
    assert _count(env) == before + 1
    # a phone can never create a lobby
    assert env.lan.post(f"{P}/lobbies", json={"campaign_id": "camp.lenient", "version": 1, "mode": "solo"}).status_code in (401, 403)
