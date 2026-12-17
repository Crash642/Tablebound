"""D1-06: continuing a saved solo / no-GM game, the computer chooses who controls the heroes — this computer or
phones — in both directions. Only the controllers change: the same playthrough, heroes, positions, inventory,
quests, turn and pinned version. On b6ba843 there was no such step: a saved solo game could only continue on
the computer and a no-GM game only with the phones that started it."""

from __future__ import annotations

import json

from app.store.db import PlaythroughRow, PlaythroughSaveRow
from tests.play.conftest import P, publish


def _no_controllers(st: dict) -> dict:
    st = json.loads(json.dumps(st))
    st.pop("mode", None)
    for ch in (st.get("characters") or {}).values():
        if isinstance(ch, dict):
            ch.pop("controller", None)
    return st


def _controllers(st: dict) -> dict:
    return {h: st["characters"][h].get("controller") for h in st["heroes"]}


def _saved(env, pid) -> dict:
    with env.svc.store.sm() as db:
        return json.loads(db.get(PlaythroughSaveRow, pid).state_json)


def _count(env) -> int:
    with env.svc.store.sm() as db:
        return db.query(PlaythroughRow).count()


def _solo_saved(env, heroes=2):
    pid = env.lobby("solo", hero_count=heroes)
    for i in range(heroes):
        env.seat(pid, {}, f"h{i + 1}", cls="cls.fighter" if i % 2 == 0 else "cls.rogue", client=env.pc)
    env.start(pid)
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 200, r.text
    return pid


def test_solo_to_phones_and_back_keeps_the_game(env):
    pid = _solo_saved(env)
    before = _saved(env, pid)
    assert _controllers(before) == {"h1": "pc", "h2": "pc"}
    n = _count(env)

    # only this computer chooses; a phone on the network is refused
    assert env.lan.post(f"{P}/{pid}/control", json={"control": "phones"}).status_code in (401, 403)
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "gm"}).status_code == 422

    r = env.pc.post(f"{P}/{pid}/control", json={"control": "phones"})
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "no_gm" and r.json()["lobby_status"] == "handover"
    mid = _saved(env, pid)
    assert _controllers(mid) == {"h1": None, "h2": None}               # nobody controls until a phone takes it
    assert before["mode"] == "solo" and mid["mode"] == "no_gm"         # the engine's copy follows the playthrough
    assert _no_controllers(mid) == _no_controllers(before)             # positions, inventory, quests, turn …

    # the game cannot continue before every hero has a ready phone
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "lobby_not_ready"
    lob = env.pc.get(f"{P}/{pid}/lobby").json()
    assert lob["status"] == "handover" and {p["code"] for p in lob["problems"]} == {"seat_free"}
    assert all(s["hero"] and s["hero"]["name"] for s in lob["seats"])  # the existing heroes are offered

    phones = []
    for seat in ("h1", "h2"):
        h, d, _ = env.device(pid)
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
        # the phone restores the existing hero: no new class / stats
        r = env.lan.put(f"{P}/{pid}/seats/{seat}/hero", headers=h, json={
            "class_id": "cls.rogue", "name": "Новый", "description": "", "base_stats": {}})
        assert r.status_code == 409 and r.json()["error"]["code"] == "hero_exists"
        # leaving the seat keeps the hero for the next phone
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/release", headers=h).status_code == 200
        assert env.pc.get(f"{P}/{pid}/lobby").json()["seats"][int(seat[1]) - 1]["hero"] is not None
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/ready", headers=h, json={"ready": True}).status_code == 200
        phones.append((h, d))
    lob = env.pc.get(f"{P}/{pid}/lobby").json()
    assert all(s["hero"] for s in lob["seats"]) and lob["problems"] == []

    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200, r.text
    st = env.state(pid)
    assert _controllers(st) == {"h1": f"device:{phones[0][1]}", "h2": f"device:{phones[1][1]}"}
    assert _no_controllers(st) == _no_controllers(before)
    assert _count(env) == n                                            # no new playthrough, no new heroes
    assert env.pc.get(f"{P}/{pid}/lobby").json()["status"] == "started"
    assert env.lan.get(f"{P}/{pid}/view", headers=phones[0][0]).status_code == 200

    # back to this computer: the phones lose the game; one controller per hero
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    stale = env.pc.post(f"{P}/{pid}/control", json={"control": "pc"})
    assert stale.status_code == 200 and stale.json()["revoked"] == 2 and stale.json()["mode"] == "solo"
    again = env.pc.post(f"{P}/{pid}/control", json={"control": "pc"})        # a retried click changes nothing
    assert again.status_code == 200 and again.json()["revoked"] == 0
    assert env.lan.get(f"{P}/{pid}/view", headers=phones[0][0]).status_code in (401, 403)
    assert _controllers(_saved(env, pid)) == {"h1": "pc", "h2": "pc"}
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 200, r.text
    assert _controllers(env.state(pid)) == {"h1": "pc", "h2": "pc"} and env.state(pid)["mode"] == "solo"
    assert _no_controllers(env.state(pid)) == _no_controllers(before)


def test_refused_while_running_for_gm_and_tests_and_by_campaign_rules(env):
    pid = env.lobby("solo", hero_count=1)
    env.seat(pid, {}, "h1", client=env.pc)
    env.start(pid)
    r = env.pc.post(f"{P}/{pid}/control", json={"control": "phones"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "game_running"   # never mid-game

    rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones"}).status_code == 200
    # a client still holding the revision from before the switch is refused (revision conflict)
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 409           # phones not seated yet
    assert env.cmd(env.pc, pid, "end_turn", rev=rev).status_code in (403, 409)

    # a campaign that allows only solo cannot be continued with phones
    publish(env.svc, party={"modes": ["solo"]}, cid="camp.solo")
    pid2 = env.lobby("solo", cid="camp.solo", hero_count=1)
    env.seat(pid2, {}, "h1", client=env.pc)
    env.start(pid2)
    assert env.pc.post(f"{P}/{pid2}/save-and-finish", json={}).status_code == 200
    r = env.pc.post(f"{P}/{pid2}/control", json={"control": "phones"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "mode_not_allowed"
    assert env.pc.post(f"{P}/{pid2}/control", json={"control": "pc"}).json()["revoked"] == 0

    # a GM game keeps its control; an editor test has no save to continue
    gm, _ = env.group("gm", heroes=1)
    env.start(gm)
    assert env.pc.post(f"{P}/{gm}/save-and-finish", json={}).status_code == 200
    r = env.pc.post(f"{P}/{gm}/control", json={"control": "pc"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "control_fixed"
    assert env.pc.post(f"{P}/nope/control", json={"control": "pc"}).status_code == 404


def test_handover_phone_cannot_take_two_heroes_or_another_game(env):
    pid = _solo_saved(env)
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones"}).status_code == 200
    h, _, _ = env.device(pid)
    assert env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h).status_code == 200
    r = env.lan.post(f"{P}/{pid}/seats/h2/claim", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "device_has_seat"
    h2, _, _ = env.device(pid)
    r = env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h2)
    assert r.status_code == 409 and r.json()["error"]["code"] == "seat_taken"
    # the computer may not take a seat in a phone game, and settings stay frozen
    assert env.pc.post(f"{P}/{pid}/seats/h2/claim").status_code in (403, 409)
    cur = env.pc.get(f"{P}/{pid}/lobby").json()["settings"]
    assert env.pc.put(f"{P}/{pid}/lobby/settings", json=cur).status_code == 409
