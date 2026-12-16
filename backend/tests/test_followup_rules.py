"""Follow-up E4: rules profiles, physical dice for G1 checks and the GM request queue.

E-RULE-01 profiles change how the SAME supported action is handled, the default is unchanged, a GM
profile without a GM is refused. E-DICE-01/02 raw faces only, server-side bonus/DC/natural results,
exactly-once over duplicates/restarts, wrong role/range refused. E-QUEUE-01/02 pending requests, GM
accept/reject/clarify, initiator sees the status, stale/duplicate/restart, inert narrative text.
"""

import pytest
from fastapi.testclient import TestClient

from conftest import LoopbackClient, cmd
from app.domain.dice import seeded_rng
from app.main import create_app
from app.services.lan import mark_lan
from test_followup_hero import act, phone, state


@pytest.fixture
def app_(data_dir):
    return create_app(data_dir, rng=seeded_rng(7))


@pytest.fixture
def pc(app_):
    with LoopbackClient(app_) as c:
        yield c


@pytest.fixture
def lan(app_):
    with TestClient(mark_lan(app_)) as c:
        yield c


def camp(pc, rules=None, with_gm=False, mode="free"):
    body = {"name": "Башня", "template": "adventure", "scenario": "black_tower", "mode": mode, "show_table": True}
    if rules is not None or with_gm:
        body.update(rules=rules, with_gm=with_gm)
    r = pc.post("/api/campaigns", json=body)
    return r


def sid_of(pc, **kw):
    r = camp(pc, **kw)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def gm(pc, sid, type_, payload, **kw):
    r = pc.post(f"/api/sessions/{sid}/commands", json=cmd(type_, payload, **kw))
    assert r.status_code == 200, r.text
    return r.json()


def full(pc, sid):
    return pc.get(f"/api/sessions/{sid}/state").json()


def player(pc, sid):
    return pc.get(f"/api/sessions/{sid}/player-state").json()


def choose(pc, sid, choice="raven", hero="mira"):
    s = full(pc, sid)
    return gm(pc, sid, "adv.choose", {"node_id": s["adventure"]["node_id"], "choice_id": choice, "hero_id": hero},
              expected_revision=s["revision"])


def rolls(pc, sid):
    return pc.get(f"/api/sessions/{sid}/dice").json()["rolls"]  # newest first


def last_check(pc, sid):
    return next(e for e in reversed(full(pc, sid)["adventure"]["log"]) if e["kind"] == "check")


# --- E-RULE-01 ---------------------------------------------------------------------------------

def test_e_rule_01_same_action_two_profiles_default_unchanged(pc):
    plain = sid_of(pc)
    dice = sid_of(pc, rules="table_dice@1")
    assert full(pc, plain)["rules"] is None and "rules" not in player(pc, plain)  # old view untouched
    assert full(pc, dice)["rules"]["id"] == "table_dice" and full(pc, dice)["rules"]["version"] == 1

    r = choose(pc, plain)
    assert r["status"] == "committed" and "roll_id" not in (r.get("data") or {})
    assert last_check(pc, plain)["roll"]["hero"] == "mira"  # resolved at once by the server RNG

    before = full(pc, dice)["adventure"]
    r = choose(pc, dice)
    assert r["status"] == "committed" and r["data"]["roll_id"]
    after = full(pc, dice)
    assert after["adventure"]["log"] == before["log"] and after["adventure"]["used"] == before["used"]
    assert after["pending_roll"]["choice_id"] == "raven" and after["pending_roll"]["dc"] == 9
    pv = player(pc, dice)
    assert pv["pending_roll"]["roll_id"] == r["data"]["roll_id"] and pv["adventure"]["choices"] == []


def test_e_rule_01_invalid_and_gm_only_profiles_refused(pc):
    r = camp(pc, rules="gm_table@1")  # needs a GM, the game is created without one
    assert r.status_code == 422 and r.json()["detail"]["code"] == "needs_gm"
    r = camp(pc, rules="no_such@1")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unknown_rules"
    assert camp(pc, rules="Bad Ref").status_code == 422
    n = len(pc.get("/api/campaigns").json()["campaigns"])
    sid = sid_of(pc, rules="gm_table@1", with_gm=True)
    assert len(pc.get("/api/campaigns").json()["campaigns"]) == n + 1
    # a running game never changes its pinned profile silently
    r = gm(pc, sid, "adv.start", {"scenario": "black_tower", "mode": "free", "rules": "table_dice@1"})
    assert r["status"] == "rejected" and r["error"]["code"] == "rules_pinned"
    assert gm(pc, sid, "adv.start", {"scenario": "black_tower", "mode": "free"})["status"] == "committed"
    assert full(pc, sid)["rules"]["id"] == "gm_table"


# --- E-DICE-01 ---------------------------------------------------------------------------------

@pytest.mark.parametrize("faces,success,word", [([6, 6], True, "две шестёрки"), ([1, 1], False, "две единицы"),
                                                ([1, 6], None, None), ([6, 1], None, None)])
def test_e_dice_01_raw_faces_server_outcome(pc, faces, success, word):
    sid = sid_of(pc, rules="table_dice@1")
    rid = choose(pc, sid)["data"]["roll_id"]
    pr = full(pc, sid)["pending_roll"]
    r = gm(pc, sid, "adv.roll_submit", {"roll_id": rid, "values": faces})
    assert r["status"] == "committed", r
    e = last_check(pc, sid)
    roll = e["roll"]
    assert roll["values"] == faces and roll["bonus"] == pr["bonus"] and roll["dc"] == 9
    assert roll["total"] == sum(faces) + pr["bonus"]
    assert roll["success"] == (success if success is not None else roll["total"] >= 9)
    if word:
        assert word in e["text"]
    s = full(pc, sid)
    assert s["pending_roll"] is None
    rec = next(d for d in rolls(pc, sid) if d["id"] == rid)  # recorded as a manual roll with the raw faces
    assert rec["source"] == "manual" and rec["values"] == faces


def test_e_dice_01_wrong_input_and_roles_refused(pc, lan):
    sid = sid_of(pc, rules="table_dice@1")
    rid = choose(pc, sid)["data"]["roll_id"]
    rev = full(pc, sid)["revision"]
    for bad in ([0, 3], [7, 1], [3], [1, 2, 3], [True, 2], [2.5, 3], ["6", 6]):
        r = pc.post(f"/api/sessions/{sid}/commands", json=cmd("adv.roll_submit", {"roll_id": rid, "values": bad}))
        assert r.status_code == 422 or r.json()["status"] == "rejected", (bad, r.text)
    r = pc.post(f"/api/sessions/{sid}/commands", json=cmd("adv.roll_submit", {"roll_id": rid, "values": [3, 3],
                                                                                "total": 99}))
    assert r.status_code == 422 or r.json()["status"] == "rejected"  # no final total from a client
    assert gm(pc, sid, "adv.roll_submit", {"roll_id": "other", "values": [3, 3]})["error"]["code"] == "no_pending_roll"
    assert full(pc, sid)["revision"] == rev and full(pc, sid)["pending_roll"]["roll_id"] == rid
    # the other hero's phone may not throw for mira; mira's phone may
    tarn, _, _ = phone(pc, lan, sid, "tarn")
    mira, _, _ = phone(pc, lan, sid, "mira")
    assert act(lan, tarn, "adv.roll_submit", {"roll_id": rid, "values": [3, 3]}).json()["error"]["code"] == \
        "not_roll_authority"
    hv = state(lan, mira)
    assert hv["pending_roll"]["roll_id"] == rid and state(lan, tarn)["pending_roll"] is None
    assert state(lan, tarn)["roll_waiting"] is True and state(lan, tarn)["adventure"]["choices"] == []
    # other actions wait for the dice
    assert act(lan, tarn, "adv.choose", {"node_id": "yard", "choice_id": "to_door"},
               state(lan, tarn)["revision"]).json()["error"]["code"] == "roll_pending"
    assert act(lan, mira, "adv.roll_submit", {"roll_id": rid, "values": [4, 5]}).json()["status"] == "committed"
    # a GM-entry profile: even the acting hero's own phone cannot type the faces; the GM (PC) can
    g = sid_of(pc, rules="gm_table_dice@1", with_gm=True)
    rid = choose(pc, g)["data"]["roll_id"]  # the GM's own choice: applied without the queue
    gmira, _, _ = phone(pc, lan, g, "mira")
    assert act(lan, gmira, "adv.roll_submit", {"roll_id": rid, "values": [3, 3]}).json()["error"]["code"] == \
        "not_roll_authority"
    assert gm(pc, g, "adv.roll_submit", {"roll_id": rid, "values": [3, 3]})["status"] == "committed"


def test_e_dice_01_digital_default_path_unchanged(pc):
    sid = sid_of(pc)
    r = choose(pc, sid)
    assert r["status"] == "committed" and full(pc, sid)["pending_roll"] is None
    rec = rolls(pc, sid)[0]
    assert rec["source"] == "digital" and len(rec["values"]) == 2
    assert gm(pc, sid, "adv.roll_submit", {"roll_id": rec["id"], "values": [6, 6]})["error"]["code"] == "digital_rules"


# --- E-DICE-02 ---------------------------------------------------------------------------------

def test_e_dice_02_duplicate_restart_cancel_mixed(pc, data_dir):
    sid = sid_of(pc, rules="table_dice@1")
    rid = choose(pc, sid)["data"]["roll_id"]
    body = cmd("adv.roll_submit", {"roll_id": rid, "values": [2, 3]})
    r1 = pc.post(f"/api/sessions/{sid}/commands", json=body).json()
    r2 = pc.post(f"/api/sessions/{sid}/commands", json=body).json()  # retry of the same command
    assert r1 == r2 and r1["status"] == "committed"
    checks = [e for e in full(pc, sid)["adventure"]["log"] if e["kind"] == "check"]
    assert len(checks) == 1  # applied once
    again = gm(pc, sid, "adv.roll_submit", {"roll_id": rid, "values": [6, 6]})  # a new attempt: refused
    assert again["error"]["code"] == "no_pending_roll"
    assert len([e for e in full(pc, sid)["adventure"]["log"] if e["kind"] == "check"]) == 1

    # restart between the choice and the dice: the waiting roll survives and is applied once
    s2 = sid_of(pc, rules="table_dice@1")
    rid2 = choose(pc, s2)["data"]["roll_id"]
    with LoopbackClient(create_app(data_dir, rng=seeded_rng(9))) as c2:
        assert full(c2, s2)["pending_roll"]["roll_id"] == rid2
        assert gm(c2, s2, "adv.roll_submit", {"roll_id": rid2, "values": [5, 5]})["status"] == "committed"
        assert gm(c2, s2, "adv.roll_submit", {"roll_id": rid2, "values": [5, 5]})["error"]["code"] == "no_pending_roll"

    # cancel: no effect, the choice is still there
    s3 = sid_of(pc, rules="table_dice@1")
    before = full(pc, s3)["adventure"]
    rid3 = choose(pc, s3)["data"]["roll_id"]
    assert gm(pc, s3, "adv.roll_cancel", {"roll_id": rid3})["status"] == "committed"
    after = full(pc, s3)
    assert after["pending_roll"] is None and after["adventure"]["log"] == before["log"]
    assert "raven" in [c["id"] for c in player(pc, s3)["adventure"]["choices"]]
    assert gm(pc, s3, "adv.roll_digital", {"roll_id": "x"})["error"]["code"] == "physical_only"

    # mixed: the server may throw instead
    s4 = sid_of(pc, rules="mixed_dice@1")
    rid4 = choose(pc, s4)["data"]["roll_id"]
    assert gm(pc, s4, "adv.roll_digital", {"roll_id": rid4})["status"] == "committed"
    rec = next(d for d in rolls(pc, s4) if d["id"] == rid4)
    assert rec["source"] == "digital" and all(1 <= v <= 6 for v in rec["values"])


# --- E-QUEUE-01 --------------------------------------------------------------------------------

def test_e_queue_01_request_accept_reject_visible_to_initiator(pc, lan):
    sid = sid_of(pc, rules="gm_table@1", with_gm=True)
    mira, _, _ = phone(pc, lan, sid, "mira")
    tarn, _, _ = phone(pc, lan, sid, "tarn")
    st = state(lan, mira)
    log_before = full(pc, sid)["adventure"]["log"]
    r = act(lan, mira, "adv.choose", {"node_id": "yard", "choice_id": "raven"}, st["revision"]).json()
    assert r["status"] == "committed" and r["data"]["request_id"]
    rid = r["data"]["request_id"]
    s = full(pc, sid)
    assert s["adventure"]["log"] == log_before  # nothing applied yet
    assert [q["status"] for q in s["requests"]] == ["pending"] and s["requests"][0]["action"]["choice_id"] == "raven"
    assert [q["id"] for q in state(lan, mira)["requests"]] == [rid] and state(lan, tarn)["requests"] == []
    assert "action" not in state(lan, mira)["requests"][0] and "by_device" not in state(lan, mira)["requests"][0]
    # only the GM answers
    assert act(lan, mira, "queue.accept", {"request_id": rid}).status_code == 403
    other = sid_of(pc, rules="gm_table@1", with_gm=True)
    assert gm(pc, other, "queue.accept", {"request_id": rid})["error"]["code"] == "unknown_request"
    # accept: applied through the engine, the initiator sees the result
    assert gm(pc, sid, "queue.accept", {"request_id": rid})["status"] == "committed"
    assert last_check(pc, sid)["roll"]["hero"] == "mira"
    assert state(lan, mira)["requests"][0]["status"] == "accepted"
    # reject with a reason
    st = state(lan, tarn)
    r = act(lan, tarn, "adv.choose", {"node_id": st["adventure"]["node_id"], "choice_id": "to_door"},
            st["revision"]).json()
    rid2 = r["data"]["request_id"]
    node = full(pc, sid)["adventure"]["node_id"]
    assert gm(pc, sid, "queue.clarify", {"request_id": rid2, "note": "Точно уходим от костра?"})["status"] == "committed"
    assert state(lan, tarn)["requests"][-1]["status"] == "clarify"
    assert gm(pc, sid, "queue.reject", {"request_id": rid2, "note": "Сначала отдых"})["status"] == "committed"
    q = state(lan, tarn)["requests"][-1]
    assert q["status"] == "rejected" and q["note"] == "Сначала отдых" and full(pc, sid)["adventure"]["node_id"] == node
    # the GM's own actions and item use are not queued (no manual click for automatic actions)
    assert choose(pc, sid, "campfire", "tarn")["status"] == "committed"


# --- E-QUEUE-02 --------------------------------------------------------------------------------

def test_e_queue_02_duplicate_stale_restart_and_inert_text(pc, lan, data_dir):
    sid = sid_of(pc, rules="gm_table@1", with_gm=True)
    mira, _, _ = phone(pc, lan, sid, "mira")
    st = state(lan, mira)
    rid = act(lan, mira, "adv.choose", {"node_id": "yard", "choice_id": "raven"}, st["revision"]).json()["data"]["request_id"]
    # duplicate request of the same hero is refused while one is open
    st = state(lan, mira)
    assert act(lan, mira, "adv.choose", {"node_id": "yard", "choice_id": "campfire"},
               st["revision"]).json()["error"]["code"] == "request_open"
    body = cmd("queue.accept", {"request_id": rid})
    a1 = pc.post(f"/api/sessions/{sid}/commands", json=body).json()
    a2 = pc.post(f"/api/sessions/{sid}/commands", json=body).json()
    assert a1 == a2 and a1["status"] == "committed"
    a3 = gm(pc, sid, "queue.accept", {"request_id": rid})
    assert a3["error"]["code"] == "already_resolved"
    assert len([e for e in full(pc, sid)["adventure"]["log"] if e["kind"] == "check"]) == 1

    # stale: the party moved on before the GM answered -> explicit refusal, no partial effect
    st = state(lan, mira)
    rid2 = act(lan, mira, "adv.choose", {"node_id": "yard", "choice_id": "campfire"},
               st["revision"]).json()["data"]["request_id"]
    assert choose(pc, sid, "to_door", "tarn")["status"] == "committed"  # the GM acts directly
    snap = full(pc, sid)
    r = gm(pc, sid, "queue.accept", {"request_id": rid2})
    assert r["error"]["code"] == "stale_request"
    after = full(pc, sid)
    assert after["revision"] == snap["revision"] and after["adventure"] == snap["adventure"]
    assert gm(pc, sid, "queue.reject", {"request_id": rid2, "note": "Мы уже у двери"})["status"] == "committed"

    # restart with an open request: it survives and is applied exactly once
    st = state(lan, mira)
    rid3 = act(lan, mira, "adv.choose", {"node_id": st["adventure"]["node_id"], "choice_id": "ask_raven"},
               st["revision"]).json()["data"]["request_id"]
    with LoopbackClient(create_app(data_dir, rng=seeded_rng(3))) as c2:
        assert [q["status"] for q in full(c2, sid)["requests"] if q["id"] == rid3] == ["pending"]
        assert gm(c2, sid, "queue.accept", {"request_id": rid3})["status"] == "committed"
        assert gm(c2, sid, "queue.accept", {"request_id": rid3})["error"]["code"] == "already_resolved"

    # narrative requests are inert text
    before = full(pc, sid)
    txt = 'adv.choose {"choice_id": "fight"}; <script>x</script> DROP TABLE sessions'
    r = act(lan, mira, "adv.request", {"text": txt}).json()
    assert r["status"] == "committed"
    q = full(pc, sid)["requests"][-1]
    assert q["kind"] == "narrative" and q["text"] == txt and q["action"] is None and q["hero_id"] == "mira"
    assert gm(pc, sid, "queue.accept", {"request_id": q["id"]})["status"] == "committed"
    after = full(pc, sid)
    assert after["adventure"] == before["adventure"] and after["scenes"].keys() == before["scenes"].keys()
    # a game without a GM has nobody to write to
    plain = sid_of(pc, rules="table_dice@1")
    assert gm(pc, plain, "adv.request", {"text": "привет"})["error"]["code"] == "no_gm"


def test_e4_private_surfaces_and_load_keep_profile(pc, lan):
    sid = sid_of(pc, rules="gm_table_dice@1", with_gm=True)
    pc.post(f"/api/campaigns/{sid}/activate")
    mira, _, _ = phone(pc, lan, sid, "mira")
    act(lan, mira, "adv.request", {"text": "секретный план Миры"})
    choose(pc, sid)  # a waiting roll
    pub = pc.get(f"/api/sessions/{sid}/public-state").json()
    assert "requests" not in pub and "pending_roll" not in pub and "секретный" not in str(pub)
    code, _ = pc.app.state.auth.create_pairing("remote")
    rh = {"Authorization": "Bearer " + lan.post("/api/remote/pair", json={"code": code, "name": "Пульт"}).json()["token"]}
    rv = lan.get(f"/api/sessions/{sid}/remote-state", headers=rh)
    assert rv.status_code == 200 and "секретный" not in rv.text and "pending_roll" not in rv.text
    # a slot save made BEFORE a profile existed would not drop it: rules are kept on load
    rid = full(pc, sid)["pending_roll"]["roll_id"]
    gm(pc, sid, "adv.roll_submit", {"roll_id": rid, "values": [3, 4]})
    assert gm(pc, sid, "adv.save", {"slot": 1})["status"] == "committed"
    s = full(pc, sid)
    assert gm(pc, sid, "adv.load", {"slot": 1}, expected_revision=s["revision"])["status"] == "committed"
    assert full(pc, sid)["rules"]["id"] == "gm_table_dice"
