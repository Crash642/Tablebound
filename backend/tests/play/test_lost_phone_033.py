"""0.3.3 S2: a lost, broken or replaced phone (the real server, ordinary requests of the computer and of the phones). On
0.3.2 the hero of a lost phone could not be given to a new one: «continue with phones» changed nothing, a new phone got
`lobby_started`, a revoked one stayed the controller in the save, and the detour over the computer ended in a 500."""

from __future__ import annotations

import pytest

from .conftest import P


def controllers(env, pid):
    st = env.state(pid)
    return {h: st["characters"][h]["controller"] for h in st["heroes"]}


def saved_game(env, mode="no_gm"):
    pid, devs = env.group(mode, 2)
    env.start(pid)
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    return pid, devs


def lose(env, pid, dev):
    assert env.pc.delete(f"{P}/{pid}/devices/{dev[1]}").status_code == 200


def test_a_phone_revoked_while_the_game_is_saved_does_not_keep_its_hero(env):
    pid, devs = saved_game(env)
    lose(env, pid, devs[0])
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert env.state(pid)["turn"]["active"] == "h1"
    r = env.cmd(env.pc, pid, "end_turn", hero="h1").json()       # 0.3.2: forbidden for everybody, for ever
    assert r["status"] == "committed", (r["error"], controllers(env, pid))


def test_a_phone_revoked_in_the_running_game_does_not_return_with_the_save(env):
    pid, devs = saved_game(env)
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    lose(env, pid, devs[0])
    assert controllers(env, pid)["h1"] == "pc"
    assert env.pc.post(f"{P}/{pid}/exit", json={}).status_code == 200        # leave without saving
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert controllers(env, pid)["h1"] == "pc"


def test_a_phone_revoked_in_the_lobby_frees_its_place(env):
    pid, devs = env.group("no_gm", 2)
    lose(env, pid, devs[0])
    lb = env.pc.get(f"{P}/{pid}/lobby").json()
    assert not next(s for s in lb["seats"] if s["seat"] == "h1")["claimed"]
    assert env.pc.post(f"{P}/{pid}/start").status_code == 409     # 0.3.2: starts with a hero nobody can move
    h, _, _ = env.device(pid, name="new phone")
    env.seat(pid, h, "h1", cls="cls.fighter")
    env.start(pid)


@pytest.mark.parametrize("revoked_first", [True, False])
def test_a_new_phone_takes_the_hero_of_the_lost_one(env, revoked_first):
    """The computer saves, chooses «phones» again and hands the heroes out anew. 0.3.2 answers «nothing to change» and
    every new phone gets lobby_started."""
    pid, devs = env.group("no_gm", 2)
    env.start(pid)
    if revoked_first:
        lose(env, pid, devs[0])
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    r = env.pc.post(f"{P}/{pid}/control", json={"control": "phones"} | ({} if revoked_first else {"again": True}))
    assert r.status_code == 200 and r.json()["lobby_status"] == "handover", r.text
    for seat in ("h1", "h2"):
        h, d, _ = env.device(pid, name=f"phone {seat}")
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/ready", headers=h, json={"ready": True}).status_code == 200
        if seat == "h1":
            new = h, d
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert controllers(env, pid)["h1"] == f"device:{new[1]}"
    r = env.cmd(env.lan, pid, "end_turn", headers=new[0], hero="h1").json()
    assert r["status"] == "committed", r["error"]


def test_the_same_in_a_game_with_a_game_master(env):
    pid, _ = saved_game(env, "gm")
    r = env.pc.post(f"{P}/{pid}/control", json={"control": "phones", "again": True})
    assert r.status_code == 200 and r.json()["lobby_status"] == "handover", r.text      # 0.3.2: control_fixed
    assert env.state(pid)["mode"] == "gm"
    for seat in ("h1", "h2"):
        h, _, _ = env.device(pid, name=f"phone {seat}")
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/claim", headers=h).status_code == 200
        assert env.lan.post(f"{P}/{pid}/seats/{seat}/ready", headers=h, json={"ready": True}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    r = env.cmd(env.lan, pid, "end_turn", headers=h, hero="h2")
    assert r.status_code == 200, r.text


def test_a_new_phone_takes_the_hero_of_a_revoked_one_after_the_computer_played(env):
    """The detour: revoke the lost phone, continue on the computer, then hand the heroes to phones again.
    0.3.2: «Internal Server Error» for every phone that wants the hero of the revoked one (UNIQUE play_devices)."""
    pid, devs = saved_game(env)
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    lose(env, pid, devs[0])
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    for control in ("pc", "phones"):
        assert env.pc.post(f"{P}/{pid}/control", json={"control": control}).status_code == 200
    h, _, _ = env.device(pid, name="new phone")
    r = env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h)
    assert r.status_code == 200, r.text


def test_the_game_master_walks_with_the_hero_of_a_lost_phone(env):
    """The GM's screen offers «go» only for the cells the server lists: 0.3.2 never listed any, so a hero without its
    phone could strike and wait, but not take a step."""
    pid, devs = env.group("gm", 2)
    env.start(pid)
    assert env.pc.get(f"{P}/{pid}/view").json()["view"]["legal_moves_by_hero"] == {}       # both heroes have their phones
    lose(env, pid, devs[0])
    moves = env.pc.get(f"{P}/{pid}/view").json()["view"]["legal_moves_by_hero"]
    assert set(moves) == {"h1"} and moves["h1"]
    x, y = moves["h1"][0]
    r = env.cmd(env.pc, pid, "move", hero="h1", x=x, y=y).json()
    assert r["status"] == "committed", r["error"]


def test_a_game_master_goes_on_with_one_phone_and_plays_the_other_hero(env):
    pid, _ = saved_game(env, "gm")
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones", "again": True}).status_code == 200
    h, d, _ = env.device(pid, name="the only phone")
    assert env.lan.post(f"{P}/{pid}/seats/h2/claim", headers=h).status_code == 200
    assert env.lan.post(f"{P}/{pid}/seats/h2/ready", headers=h, json={"ready": True}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/resume", json={}).status_code == 200
    assert controllers(env, pid) == {"h1": "pc", "h2": f"device:{d}"}
    r = env.cmd(env.pc, pid, "end_turn", hero="h1").json()
    assert r["status"] == "committed", r["error"]


def test_without_a_game_master_every_hero_still_waits_for_its_phone(env):
    pid, _ = saved_game(env)
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones", "again": True}).status_code == 200
    r = env.pc.post(f"{P}/{pid}/resume", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "lobby_not_ready", r.text


def test_a_code_shown_before_the_new_hand_over_is_void(env):
    pid, _ = env.group("no_gm", 2)
    old = env.pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
    env.start(pid)
    assert env.pc.post(f"{P}/{pid}/save-and-finish", json={}).status_code == 200
    assert env.pc.post(f"{P}/{pid}/control", json={"control": "phones", "again": True}).status_code == 200
    r = env.lan.post(f"{P}/pair", json={"code": old, "name": "somebody else"})
    assert r.status_code in (400, 403, 404, 409, 410), r.text
