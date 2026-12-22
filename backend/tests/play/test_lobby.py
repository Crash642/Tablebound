"""Lobby (master task §6.1 two steps, §3.3 class limits, G04): settings, seats, class-limit race, ready, start
freezes rules, reconnect keeps the seat, disconnect frees nothing."""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from app.services.lan import mark_lan

from .conftest import P, factory, publish


def test_settings_validated_and_pc_only(env):
    pid = env.lobby("no_gm")
    lv = env.pc.get(f"{P}/{pid}/lobby").json()
    assert lv["status"] == "open" and lv["settings"]["hero_count"] == 1 and len(lv["seats"]) == 1
    assert lv["rules"]["budget"] >= 1 and set(lv["rules"]["stats"]) == set(factory.STATS_OK)
    bad = env.pc.put(f"{P}/{pid}/lobby/settings", json={"hero_count": 9})
    assert bad.status_code == 422
    over = env.pc.put(f"{P}/{pid}/lobby/settings", json={"hero_count": 5})       # party max is 4
    assert over.status_code == 422 and over.json()["error"]["code"] == "party_size"
    ok = env.pc.put(f"{P}/{pid}/lobby/settings", json={"hero_count": 3, "dice_mode": "physical",
                                                       "death_mode": "lenient", "display": True,
                                                       "figures": "physical"})
    assert ok.status_code == 200 and len(ok.json()["seats"]) == 3
    h, _, _ = env.device(pid)
    r = env.lan.put(f"{P}/{pid}/lobby/settings", headers=h, json={"hero_count": 2})
    assert r.status_code == 403                                                  # a phone never sets rules
    assert env.lan.get(f"{P}/{pid}/lobby").status_code == 401                    # LAN without a token


def test_death_mode_must_be_allowed(env):
    publish(env.svc, party={"death_modes": ["permadeath"]}, cid="camp.strict")
    pid = env.lobby("no_gm", cid="camp.strict")
    r = env.pc.put(f"{P}/{pid}/lobby/settings", json={"hero_count": 1, "death_mode": "lenient"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "death_mode_not_allowed"


def test_hero_creation_validated_server_side(env):
    pid = env.lobby("no_gm", hero_count=1)
    h, _, _ = env.device(pid)
    assert env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h).status_code == 200
    over = dict(factory.STATS_OK, luck=4)                                       # sum 13 > budget 10
    r = env.lan.put(f"{P}/{pid}/seats/h1/hero", headers=h, json={"class_id": "cls.fighter", "name": "A",
                                                                 "base_stats": over})
    assert r.status_code == 422 and r.json()["error"]["code"] == "stats_over_budget"
    r = env.lan.put(f"{P}/{pid}/seats/h1/hero", headers=h, json={"class_id": "cls.wizard", "name": "A",
                                                                 "base_stats": factory.STATS_OK})
    assert r.status_code == 422 and r.json()["error"]["code"] == "class_not_allowed"
    r = env.lan.put(f"{P}/{pid}/seats/h1/hero", headers=h, json={"class_id": "cls.fighter", "name": "A",
                                                                 "base_stats": {"strength": 4}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_stats"
    r = env.lan.post(f"{P}/{pid}/seats/h1/ready", headers=h, json={"ready": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "hero_missing"


def test_the_free_point_of_a_class_is_placed_in_the_lobby(env):
    """The class promises it, the engine accepts it — and the lobby had no field for it (0.3.3)."""
    jack = {**factory.base_defs()["cls.fighter"], "id": "cls.jack", "name": "Jack", "free_points": 1}
    publish(env.svc, cid="camp.jack", extra_defs=[jack])
    pid = env.lobby("no_gm", cid="camp.jack", hero_count=1)
    classes = {c["id"]: c["free_points"] for c in env.pc.get(f"{P}/{pid}/lobby").json()["classes"]}
    assert classes["cls.jack"] == 1 and classes["cls.fighter"] == 0
    h, _, _ = env.device(pid)
    seat = f"{P}/{pid}/seats/h1"
    assert env.lan.post(f"{seat}/claim", headers=h).status_code == 200
    draft = {"class_id": "cls.jack", "name": "A", "base_stats": factory.STATS_OK}
    for bad in ({"endurance": 2}, {"endurance": 1, "luck": 1}, {"endurance": -1}, {"charm": 1}):
        r = env.lan.put(f"{seat}/hero", headers=h, json={**draft, "bonus": bad})
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_stats", bad
    r = env.lan.put(f"{seat}/hero", headers=h, json={**draft, "class_id": "cls.fighter", "bonus": {"endurance": 1}})
    assert r.status_code == 422                                                  # this class gives nothing to place
    assert env.lan.put(f"{seat}/hero", headers=h, json={**draft, "bonus": {"endurance": 1}}).status_code == 200
    mine = env.lan.get(f"{P}/{pid}/lobby", headers=h).json()["seats"][0]["hero"]
    assert mine["bonus"] == {"endurance": 1}                                     # and is there when the form opens again
    assert env.lan.post(f"{seat}/ready", headers=h, json={"ready": True}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/start").status_code == 200
    got = env.pc.get(f"{P}/{pid}/view").json()["view"]["heroes"][0]["max_hp"]
    assert got == 10 + 2 * (factory.STATS_OK["endurance"] + 1) + jack.get("hp_bonus", 0)


def test_class_limit_race_two_threads(env):
    publish(env.svc, party={"class_limits": {"cls.rogue": 1}}, cid="camp.limit")
    pid = env.lobby("no_gm", cid="camp.limit", hero_count=2)
    devs = [env.device(pid) for _ in range(2)]
    for i, (h, _, _) in enumerate(devs):
        assert env.lan.post(f"{P}/{pid}/seats/h{i + 1}/claim", headers=h).status_code == 200
    barrier = threading.Barrier(2)
    codes: dict[int, int] = {}

    def confirm(i: int) -> None:
        with TestClient(mark_lan(env.app)) as c:
            barrier.wait()
            r = c.put(f"{P}/{pid}/seats/h{i + 1}/hero", headers=devs[i][0], json={
                "class_id": "cls.rogue", "name": f"R{i}", "base_stats": factory.STATS_OK})
            codes[i] = r.status_code

    ts = [threading.Thread(target=confirm, args=(i,)) for i in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(codes.values()) == [200, 409]                                 # first valid confirmation wins
    lv = env.pc.get(f"{P}/{pid}/lobby").json()
    assert [s["hero"]["class_id"] for s in lv["seats"] if s["hero"]] == ["cls.rogue"]
    winner = next(i for i, c in codes.items() if c == 200)
    loser = 1 - winner
    # changing class before start frees the slot for the other seat
    r = env.lan.put(f"{P}/{pid}/seats/h{winner + 1}/hero", headers=devs[winner][0], json={
        "class_id": "cls.fighter", "name": "F", "base_stats": factory.STATS_OK})
    assert r.status_code == 200
    r = env.lan.put(f"{P}/{pid}/seats/h{loser + 1}/hero", headers=devs[loser][0], json={
        "class_id": "cls.rogue", "name": "R", "base_stats": factory.STATS_OK})
    assert r.status_code == 200, r.text


def test_seat_ownership_and_reconnect(env):
    pid = env.lobby("no_gm", hero_count=2)
    h1, d1, t1 = env.device(pid)
    h2, _, _ = env.device(pid)
    assert env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h1).status_code == 200
    r = env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h2)
    assert r.status_code == 409 and r.json()["error"]["code"] == "seat_taken"
    r = env.lan.post(f"{P}/{pid}/seats/h2/claim", headers=h1)                     # one device = one seat
    assert r.status_code == 409 and r.json()["error"]["code"] == "device_has_seat"
    r = env.lan.put(f"{P}/{pid}/seats/h1/hero", headers=h2, json={"class_id": "cls.fighter", "name": "X",
                                                                  "base_stats": factory.STATS_OK})
    assert r.status_code == 403                                                  # nobody edits another seat
    me = env.lan.get(f"{P}/me", headers=h1).json()
    assert me == {"device_id": d1, "role": "hero", "playthrough_id": pid, "seat_id": "h1"}
    # "reconnect": the same token (new client) gets the same seat, a disconnect freed nothing
    with TestClient(mark_lan(env.app)) as again:
        lv = again.get(f"{P}/{pid}/lobby", headers={"Authorization": f"Bearer {t1}"}).json()
    assert lv["you"]["seat"] == "h1" and lv["seats"][0]["claimed"] and lv["seats"][0]["mine"]
    other = env.lan.get(f"{P}/{pid}/lobby", headers=h2).json()
    assert other["you"]["seat"] is None and not other["seats"][0]["mine"]


def test_pc_claims_only_in_solo(env):
    pid = env.lobby("no_gm", hero_count=1)
    r = env.pc.post(f"{P}/{pid}/seats/h1/claim")
    assert r.status_code == 403 and r.json()["error"]["code"] == "phones_required"
    solo = env.lobby("solo", hero_count=2)
    assert env.pc.post(f"{P}/{solo}/invitations", json={"role": "hero"}).status_code == 409
    env.seat(solo, {}, "h1", client=env.pc)
    env.seat(solo, {}, "h2", cls="cls.rogue", client=env.pc)
    env.start(solo)
    st = env.state(solo)
    assert [st["characters"][h]["controller"] for h in st["heroes"]] == ["pc", "pc"]
    v = env.pc.get(f"{P}/{solo}/view").json()["view"]
    assert set(v["mine"]) == {"h1", "h2"} and "state" not in v                  # solo PC: its heroes, no GM dump


def test_start_freezes_rules_and_dice_for_all(env):
    pid, devs = env.group("no_gm", heroes=2, dice_mode="physical")
    early = env.pc.post(f"{P}/{pid}/start")
    assert early.status_code == 200, early.text
    st = env.state(pid)
    assert st["started"] and st["dice_mode"] == "physical"
    assert [st["characters"][h]["controller"] for h in st["heroes"]] == [f"device:{d}" for _, d, _ in devs]
    for call in (lambda: env.pc.put(f"{P}/{pid}/lobby/settings", json={"hero_count": 2, "dice_mode": "digital"}),
                 lambda: env.lan.post(f"{P}/{pid}/seats/h1/release", headers=devs[0][0]),
                 lambda: env.lan.put(f"{P}/{pid}/seats/h1/hero", headers=devs[0][0], json={
                     "class_id": "cls.rogue", "name": "Z", "base_stats": factory.STATS_OK})):
        r = call()
        assert r.status_code == 409 and r.json()["error"]["code"] == "lobby_started"
    again = env.pc.post(f"{P}/{pid}/start")                                       # retried start: applied once
    assert again.status_code == 200
    restart = env.cmd(env.pc, pid, "start", heroes=[factory.hero("x")], dice_mode="digital")
    assert restart.status_code == 409 and restart.json()["error"]["code"] == "use_lobby_start"
    with env.svc.store.sm():
        from app.store.playthroughs import Actor, PlayCommand
        direct = env.svc.plays.apply(pid, PlayCommand(command_id="direct-start-1", type="start",
                                                      expected_revision=env.svc.plays.load(pid)[0]["revision"],
                                                      payload={"heroes": [factory.hero("x")]}), Actor("gm"))
    assert direct["status"] == "rejected" and direct["error"]["code"] == "already_started"   # the engine too
    assert env.state(pid)["dice_mode"] == "physical" and env.state(pid)["heroes"] == ["h1", "h2"]


def test_start_refused_until_everyone_ready(env):
    pid = env.lobby("no_gm", hero_count=2)
    h, _, _ = env.device(pid)
    env.seat(pid, h, "h1")
    r = env.pc.post(f"{P}/{pid}/start")
    assert r.status_code == 409 and r.json()["error"]["code"] == "lobby_not_ready"
    assert {"code": "seat_free", "seat": "h2"} in r.json()["error"]["params"]["problems"]
    assert env.lan.post(f"{P}/{pid}/start", headers=h).status_code == 403


def test_recommended_heroes_come_first_with_their_numbers_at_the_start():
    """§4 of the 2026-12-17 night task: about ten ready-made heroes of different roles are offered first, each with
    a player-facing text, whether it manages alone, and its numbers as the game will make it (same engine code)."""
    import json as _json

    from app.game.builtin_campaigns import load_builtin, publish_builtin
    from app.game.engine import Tx, _derived
    from app.play.lobby import allowed_templates

    from game.campaign_driver import Driver, template_hero

    v = publish_builtin(load_builtin("black_tower"))
    offered = allowed_templates(_json.loads(v.model_dump_json()))
    rec = [t for t in offered if t["recommended"]]
    assert 8 <= len(rec) <= 12 and offered[:len(rec)] == rec                       # the recommended group first
    assert rec[0]["id"] == "hero_template.warrior.veteran" and rec[0]["fit"] == "solo"   # the default: a first game
    assert len({t["class_id"] for t in rec}) == len(rec)                           # different classes / roles
    assert all(t["flavor"] and t["fit"] in ("solo", "party") for t in rec)
    assert {t["fit"] for t in rec} == {"solo", "party"}
    assert all(not any(ch.isdigit() for ch in t["flavor"]) for t in rec)          # D28: no numbers in the text
    assert all(t["fit"] is None for t in offered[len(rec):])
    vet = next(t for t in rec if t["id"] == "hero_template.warrior.veteran")
    d = Driver(v, [template_hero("h", vet["id"], "H")])
    h = d.hero("h")
    der = _derived(Tx(d.pt, d.ctx), h)
    assert vet["start"]["hp"] == h.max_hp and vet["start"]["defense"] == der["defense"]
    assert vet["start"]["movement"] == der["movement"] and vet["start"]["weapon"] and vet["start"]["abilities"]
