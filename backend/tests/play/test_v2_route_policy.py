"""The older /api/v2/playthroughs/{pid}/commands route shares the play layer's store and command policy
(main.py wiring): it can neither bypass the lobby `start` nor let the PC-GM type a phone hero's faces."""

import uuid

from .conftest import P, publish

V2 = "/api/v2/playthroughs"


def _old(env, pid, type_, **payload):
    rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    return env.pc.post(f"{V2}/{pid}/commands", json={
        "command_id": uuid.uuid4().hex, "type": type_, "expected_revision": rev, "payload": payload})


def test_old_route_cannot_start_a_lobby_playthrough(env):
    pid, _ = env.group("no_gm", heroes=1)
    r = _old(env, pid, "start", heroes=[], controllers={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "use_lobby_start"
    assert env.pc.get(f"{P}/{pid}/lobby").json().get("status", "open") != "started"
    env.start(pid)  # the lobby path still works


def test_old_route_refuses_a_foreign_physical_roll(env):
    publish(env.svc, placements=[{"id": "gob", "ref": "en.goblin", "cell": {"x": 2, "y": 2}}], cid="camp.fight")
    pid = env.lobby("gm", cid="camp.fight", hero_count=1, dice_mode="physical")
    h, _, _ = env.device(pid)
    env.seat(pid, h, "h1")
    env.start(pid)
    r = env.cmd(env.lan, pid, "attack", headers=h, hero="h1", target="s1.gob")
    assert r.json()["status"] == "committed", r.text
    check = env.lan.get(f"{P}/{pid}/view", headers=h).json()["view"]["my_pending"]
    before = env.state(pid)["pending"]
    r = _old(env, pid, "roll", hero="h1", check_id=check["check"], faces=[6] * check["dice_count"])
    body = r.json()
    assert r.status_code in (200, 403) and (r.status_code == 403 or body["status"] == "rejected"), body
    assert env.state(pid)["pending"] == before  # the check is still waiting for its owner
