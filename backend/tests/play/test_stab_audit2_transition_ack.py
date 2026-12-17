"""Audit-2 P2 through the server: a consent is bound to the proposal the player saw. tr-1 declined, tr-2 proposed:
an answer without a proposal id, the old answer re-sent with the new revision (what the client does after a 409)
and an answer for tr-1 are all refused and nothing moves; the answer for tr-2 moves the group once, and a network
retry of that same command is answered from the stored result, not applied twice."""

from __future__ import annotations

import json
import uuid

import pytest

from app.store.campaigns import Campaigns

from .conftest import P

wf = pytest.importorskip("game.world_factory")
TRANS = [{"id": "t1", "from_scene": "s1", "from_point": "out", "to_scene": "s2", "to_point": "in"}]


def _publish(svc):
    cv = json.loads(wf.make_world([wf.scene("s1"), wf.scene("s2")], transitions=TRANS).model_dump_json())
    with svc.store.sm() as db:
        Campaigns(svc.store).store_version(db, cv)
        db.commit()


def _post(env, pid, headers, type_, payload, rev=None, cid=None):
    if rev is None:
        rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    return env.lan.post(f"{P}/{pid}/commands", headers=headers, json={
        "command_id": cid or uuid.uuid4().hex, "type": type_, "expected_revision": rev, "payload": payload})


def _refused(r, code):
    assert r.status_code in (200, 409, 422), r.text
    body = r.json()
    got = body.get("rejection", {}).get("code") or body.get("error", {}).get("code") or body.get("code")
    assert body.get("status") != "committed" and got == code, body


def test_consent_is_bound_to_its_proposal_over_rest(env):
    _publish(env.svc)
    pid = env.lobby("no_gm", cid="camp.world", hero_count=2)
    devs = []
    for i in range(2):
        h, _, _ = env.device(pid)
        env.seat(pid, h, f"h{i + 1}")
        devs.append(h)
    env.start(pid)
    h1, h2 = devs

    def place(st):
        for hid, x in (("h1", 9), ("h2", 8)):
            st["characters"][hid]["pos"].update({"scene": "s1", "x": x, "y": 2})
        st["turn"].update({"side": "heroes", "active": "h1", "acted": False})
    env.write_state(pid, place)
    pause = lambda: env.state(pid)["pause"]  # noqa: E731

    assert _post(env, pid, h1, "travel", {"hero": "h1", "transition": "t1"}).json()["status"] == "committed"
    tr1 = pause()["data"]["proposal"]
    # h2 opens the consent for tr-1 but its answer is delayed; meanwhile it declines from another click
    late_rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    late_cid = uuid.uuid4().hex
    assert _post(env, pid, h2, "ack", {"hero": "h2", "accept": False, "proposal": tr1}).json()["status"] == "committed"
    assert pause() is None
    env.write_state(pid, lambda st: st["turn"].update({"side": "heroes", "active": "h1", "acted": False}))
    assert _post(env, pid, h1, "travel", {"hero": "h1", "transition": "t1"}).json()["status"] == "committed"
    tr2 = pause()["data"]["proposal"]
    assert tr2 != tr1
    # the delayed consent for tr-1: first 409 (stale revision), then re-sent with the SAME id and the new revision
    first = _post(env, pid, h2, "ack", {"hero": "h2", "accept": True, "proposal": tr1}, rev=late_rev, cid=late_cid)
    assert first.status_code == 409
    _refused(_post(env, pid, h2, "ack", {"hero": "h2", "accept": True, "proposal": tr1}, cid=late_cid), "stale_proposal")
    # an answer that names no proposal is refused too
    _refused(_post(env, pid, h2, "ack", {"hero": "h2", "accept": True}), "proposal_required")
    st = env.state(pid)
    assert st["scene"] == "s1" and st["pause"]["data"]["proposal"] == tr2 and st["pause"]["awaiting"] == ["h2"]
    # the right answer moves the group once; a network retry of it is replayed, never applied again
    cid = uuid.uuid4().hex
    rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    ok = _post(env, pid, h2, "ack", {"hero": "h2", "accept": True, "proposal": tr2}, rev=rev, cid=cid)
    assert ok.json()["status"] == "committed"
    after = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    again = _post(env, pid, h2, "ack", {"hero": "h2", "accept": True, "proposal": tr2}, rev=rev, cid=cid)
    assert again.status_code == 200 and again.json().get("replayed") is True
    st = env.state(pid)
    assert st["scene"] == "s2" and st["pause"] is None
    assert env.pc.get(f"{P}/{pid}/view").json()["revision"] == after
