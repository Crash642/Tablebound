"""Roles and privacy over REST (A07, G04): device ↔ own hero only, physical faces only from the seat owner,
enemies stay digital, gm_remote whitelist, no-GM host without GM powers, no secrets in other views."""

from __future__ import annotations

import json

from .conftest import P, factory, publish

SECRET = "MOTIVE-ONLY-FOR-H1"


def add_motive(env, pid):
    env.write_state(pid, lambda st: st["quests"].__setitem__(
        "q_motive", {"secret": True, "hero": "h1", "status": "active", "text": SECRET}))


def test_device_commands_only_its_hero(env):
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    (h1, _, _), (h2, _, _) = devs
    r = env.cmd(env.lan, pid, "move", headers=h2, hero="h1", x=2, y=2)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    r = env.cmd(env.lan, pid, "debug_set_hp", headers=h1, character="h2", hp=0)
    assert r.status_code == 403
    r = env.cmd(env.lan, pid, "gm_set_enemy_control", headers=h1, mode="manual")
    assert r.status_code == 403
    r = env.cmd(env.lan, pid, "move", headers=h1, hero="h1", x=2, y=2)
    assert r.status_code == 200 and r.json()["status"] == "committed", r.text
    # another playthrough is out of reach for this token
    other = env.lobby("no_gm")
    assert env.lan.get(f"{P}/{other}/view", headers=h1).status_code == 403
    assert env.lan.get(f"{P}/{other}/lobby", headers=h1).status_code == 403


def test_views_are_role_filtered_rest(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    add_motive(env, pid)
    (h1, _, _), (h2, _, _) = devs
    gm = env.pc.get(f"{P}/{pid}/view").json()["view"]
    assert "state" in gm and "rng_seed" not in json.dumps(gm)
    assert "secretlurker" in json.dumps(gm) and SECRET in json.dumps(gm)          # the GM sees everything but the seed
    assert isinstance(gm["remote"]["triggers"], list)               # D3: the GM at the computer gets the prepared kit
    v1 = env.lan.get(f"{P}/{pid}/view", headers=h1).json()["view"]
    v2 = env.lan.get(f"{P}/{pid}/view", headers=h2).json()["view"]
    assert v1["viewer"] == "h1" and v2["viewer"] == "h2"
    assert SECRET in json.dumps(v1)
    for v in (v1, v2):
        assert "remote" not in v
    for v in (v2,):
        blob = json.dumps(v)
        assert SECRET not in blob and "secretlurker" not in blob and "rng_seed" not in blob and "state" not in v
        assert "inventory" not in json.dumps(v["heroes"])                     # other heroes: public cards only
    # the old v2 routes do not accept play tokens at all
    assert env.lan.get(f"/api/v2/playthroughs/{pid}/state", headers=h1).status_code == 401
    # no hero parameter exists to read another hero's view
    assert env.lan.get(f"{P}/{pid}/view?hero=h1", headers=h2).json()["view"]["viewer"] == "h2"


def test_physical_faces_only_from_seat_owner_and_enemies_digital(env):
    publish(env.svc, placements=[{"id": "gob", "ref": "en.goblin", "cell": {"x": 2, "y": 2}}], cid="camp.fight")
    pid = env.lobby("gm", cid="camp.fight", hero_count=2, dice_mode="physical")
    devs = [env.device(pid) for _ in range(2)]
    for i, (h, _, _) in enumerate(devs):
        env.seat(pid, h, f"h{i + 1}")
    env.start(pid)
    st = env.state(pid)
    assert st["dice_mode"] == "physical" and st["combat"], st["turn"]
    assert st["turn"]["active"] == "h1"
    r = env.cmd(env.lan, pid, "attack", headers=devs[0][0], hero="h1", target="s1.gob")
    assert r.json()["status"] == "committed", r.text
    check = env.lan.get(f"{P}/{pid}/view", headers=devs[0][0]).json()["view"]["my_pending"]
    assert check is not None
    # neither the GM computer nor the other phone may type the faces of h1
    r = env.cmd(env.pc, pid, "roll", hero="h1", check_id=check["check"], faces=[6] * check["dice_count"])
    assert r.status_code == 403
    r = env.cmd(env.lan, pid, "roll", headers=devs[1][0], hero="h1", check_id=check["check"],
                faces=[6] * check["dice_count"])
    assert r.status_code == 403
    bad = env.cmd(env.lan, pid, "roll", headers=devs[0][0], hero="h1", check_id=check["check"],
                  faces=[99] * check["dice_count"])
    assert bad.json()["status"] == "rejected" and bad.json()["error"]["code"] == "invalid_faces"
    ok = env.cmd(env.lan, pid, "roll", headers=devs[0][0], hero="h1", check_id=check["check"],
                 faces=[1] * check["dice_count"])
    assert ok.json()["status"] == "committed", ok.text
    # h2 ends its turn -> the goblin acts with server dice; no pending check is ever opened for an enemy
    st = env.state(pid)
    assert st["turn"]["active"] == "h2", st["turn"]
    r = env.cmd(env.lan, pid, "end_turn", headers=devs[1][0], hero="h2")
    assert r.json()["status"] == "committed", r.text
    logs = r.json()["log"]
    enemy_checks = [e for e in logs if e["kind"] == "check" and e["data"]["actor"] == "s1.gob"]
    assert enemy_checks and all(e["data"]["source"] == "digital" for e in enemy_checks)
    st = env.state(pid)
    assert st["pending"] is None or st["characters"][st["pending"]["hero"]]["side"] == "hero"
    assert st["dice_mode"] == "physical"


def test_gm_remote_whitelist(env):
    pid, devs = env.group("gm", heroes=1)
    env.start(pid)
    remote, _, _ = env.device(pid, role="gm_remote")
    for type_, payload in (("debug_set_hp", {"character": "h1", "hp": 0}),
                           ("move", {"hero": "h1", "x": 2, "y": 2}),
                           ("enemy_act", {"enemy": "x", "action": "end"}),
                           ("start", {"heroes": [factory.hero("z")]}),
                           ("ack", {"hero": "h1"})):
        r = env.cmd(env.lan, pid, type_, headers=remote, **payload)
        assert r.status_code == 403, (type_, r.text)
    r = env.cmd(env.lan, pid, "gm_set_enemy_control", headers=remote, mode="manual")
    assert r.status_code == 200 and r.json()["status"] == "committed", r.text
    r = env.cmd(env.lan, pid, "gm_trigger_event", headers=remote, event="ev.nope")
    assert r.status_code == 200 and r.json()["status"] == "rejected"          # whitelisted: the engine decides
    v = env.lan.get(f"{P}/{pid}/view", headers=remote).json()["view"]
    assert "remote" in v and "state" not in v and "me" not in v and "rng_seed" not in json.dumps(v)
    assert env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=remote).status_code in (403, 409)
    # the GM remote exists only in GM mode
    nogm = env.lobby("no_gm")
    r = env.pc.post(f"{P}/{nogm}/invitations", json={"role": "gm_remote"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "gm_remote_needs_gm_mode"


def test_no_gm_host_has_no_gm_powers(env):
    pid, devs = env.group("no_gm", heroes=1)
    env.start(pid)
    add_motive(env, pid)
    v = env.pc.get(f"{P}/{pid}/view").json()["view"]
    blob = json.dumps(v)
    assert "state" not in v and "me" not in v and SECRET not in blob and "secretlurker" not in blob
    for type_, payload in (("gm_set_enemy_control", {"mode": "manual"}),
                           ("debug_set_hp", {"character": "h1", "hp": 1}),
                           ("move", {"hero": "h1", "x": 2, "y": 2})):
        r = env.cmd(env.pc, pid, type_, **payload)
        assert r.status_code == 200 and r.json()["status"] == "rejected", (type_, r.text)
        assert r.json()["error"]["code"] == "forbidden"
    r = env.cmd(env.pc, pid, "roll", hero="h1", check_id="chk-1", faces=[3, 3])
    assert r.status_code == 403


def test_trigger_info_names_what_a_trigger_does():
    from app.play.hub import _trigger_info
    scene = {"id": "s1", "placements": [{"id": "door1", "ref": "ob.door"}]}
    camp = {"texts": {"t.creak": "The door creaks."}}
    defs = {"q.find": {"name": "Find the ring"}, "enc.wolves": {"name": "Wolves"}, "ob.door": {"name": "Old door"}}
    t = {"id": "tr1", "source": "object", "object_id": "door1", "ops": [
        {"op": "start_quest", "quest": "q.find"}, {"op": "spawn_encounter", "encounter": "enc.wolves"},
        {"op": "narrate", "text_id": "t.creak"}, {"op": "reveal_area", "area": "hall"}]}
    info = _trigger_info(t, scene, camp, defs, {"world": {"triggers": {"fired": {"s1:tr1": True}}}})
    assert info["used"] is True and info["once"] is True and info["object"] == "Old door"
    assert [o.get("name") or o.get("text") or o.get("area") for o in info["ops"]] == [
        "Find the ring", "Wolves", "The door creaks.", "hall"]
    assert _trigger_info(t, scene, camp, defs, {})["used"] is False


def test_remote_events_are_only_the_upcoming_prepared_ones():
    """C-FTS-04: the GM may run the next unused events of the scene pool (then the global pool), not every event."""
    from app.play.hub import _upcoming
    scene = {"id": "s1", "event_pool": {"events": ["e1", "e2", "e3"]}}
    camp = {"global_events": {"events": ["g1"]}}
    assert _upcoming(camp, scene, {}) == ["e1", "e2", "e3", "g1"]
    st = {"events": {"pools": {"scene:s1": {"order": ["e3", "e1", "e2"], "cursor": 1, "used": ["e2"]},
                                "global": {"order": ["g1"], "cursor": 0, "used": [], "exhausted": True}}}}
    assert _upcoming(camp, scene, st) == ["e1"]
