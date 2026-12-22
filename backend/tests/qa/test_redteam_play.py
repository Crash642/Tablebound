"""QA red team: roles, pairing, privacy over REST / WS of the play layer (/api/v2/play, /ws/v2/playthroughs).
Each test is a regression guard for an attack that once worked or was probed (QA-NNN numbers of the red-team pass)."""

from __future__ import annotations

import json
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from .conftest import P

SECRET = "QA-MOTIVE-ONLY-FOR-H1"


def add_motive(env, pid):
    env.write_state(pid, lambda st: st["quests"].__setitem__(
        "q_qa_motive", {"secret": True, "hero": "h1", "status": "active", "text": SECRET}))


def ws_open(client, pid, token=None, as_=None):
    cm = client.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    s = cm.__enter__()
    s.send_json({"type": "auth", "token": token, **({"as": as_} if as_ else {})})
    return cm, s


def recv(s, type_, n=20):
    for _ in range(n):
        m = s.receive_json()
        if m["type"] == type_:
            return m
    raise AssertionError(f"no {type_}")


# ---------------------------------------------------------------------------------------------- pairing / LAN

def test_lan_cannot_reach_host_endpoints_with_or_without_play_token(env):
    pid, devs = env.group("gm", heroes=1)
    env.start(pid)
    h1 = devs[0][0]
    calls = [("get", "/api/v2/media", None), ("post", "/api/v2/media/import", {}),
             ("get", f"{P}/{pid}/devices", None), ("delete", f"{P}/{pid}/devices/{devs[0][1]}", None),
             ("post", f"{P}/{pid}/invitations", {"role": "hero"}), ("post", f"{P}/{pid}/save-and-finish", {}),
             ("post", f"{P}/{pid}/resume", {}), ("post", f"{P}/{pid}/exit", None), ("post", f"{P}/{pid}/start", None),
             ("put", f"{P}/{pid}/lobby/settings", {"hero_count": 1}),
             ("post", f"{P}/lobbies", {"campaign_id": "camp.test", "version": 1, "mode": "gm"}),
             ("post", f"{P}/test", {"campaign_id": "camp.test", "version": 1}),
             ("get", "/api/v2/store", None), ("get", "/api/v2/playthroughs", None), ("get", "/api/v2/saves", None),
             ("get", "/api/v2/campaigns", None), ("get", "/api/v2/library/definitions", None),
             ("post", "/api/v2/playthroughs/test-from-draft", {"campaign_id": "key_and_door"}),
             ("get", "/api/v2/catalog", None), ("get", "/api/settings", None), ("get", "/api/lan", None)]
    for method, path, body in calls:
        for hdr in ({}, h1):
            kw = {"json": body} if body is not None else {}
            r = env.lan.request(method.upper(), path, headers=hdr, **kw)
            assert r.status_code in (401, 403), (method, path, bool(hdr), r.status_code, r.text[:200])
    # nothing changed: the device is still active and the playthrough still running
    assert env.lan.get(f"{P}/{pid}/view", headers=h1).status_code == 200


def test_pair_code_single_use_and_garbage_codes(env):
    pid = env.lobby("no_gm", hero_count=2)
    code = env.pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
    assert env.lan.post(f"{P}/pair", json={"code": code, "name": "A"}).status_code == 200
    assert env.lan.post(f"{P}/pair", json={"code": code, "name": "B"}).status_code == 403
    for bad in ["x" * 8, code[:-1] + ("A" if code[-1] != "A" else "B"), "' OR 1=1 --", "\u0000" * 9, "я" * 50]:
        r = env.lan.post(f"{P}/pair", json={"code": bad, "name": "C"})
        assert r.status_code in (403, 422), (bad, r.status_code)
    # expired invitation is refused
    from app.play.db import InviteRow
    code2 = env.pc.post(f"{P}/{pid}/invitations", json={"role": "hero"}).json()["code"]
    with env.svc.store.sm() as db:
        for row in db.query(InviteRow).all():
            row.expires_at = "2000-01-01T00:00:00+00:00"
        db.commit()
    assert env.lan.post(f"{P}/pair", json={"code": code2, "name": "D"}).status_code == 403


def test_tokens_bound_to_playthrough_and_revocation(env):
    pid, devs = env.group("no_gm", heroes=1)
    env.start(pid)
    h1, d1, t1 = devs[0]
    other = env.lobby("no_gm", hero_count=2)
    for path in (f"{P}/{other}/view", f"{P}/{other}/lobby"):
        assert env.lan.get(path, headers=h1).status_code == 403
    assert env.lan.post(f"{P}/{other}/seats/h1/claim", headers=h1).status_code == 403
    assert env.cmd(env.lan, other, "end_turn", headers=h1, hero="h1").status_code == 403
    # garbage / oversize bearer tokens
    for tok in ("", "x", "a" * 201, t1 + "x", "Bearer"):
        assert env.lan.get(f"{P}/{pid}/view", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert env.pc.delete(f"{P}/{pid}/devices/{d1}").status_code == 200
    assert env.lan.get(f"{P}/{pid}/view", headers=h1).status_code == 401
    assert env.pc.get(f"{P}/{pid}/view", headers=h1).status_code == 401      # loopback + revoked token too
    assert env.cmd(env.lan, pid, "end_turn", headers=h1, hero="h1").status_code == 401


def test_hero_and_remote_command_policy(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    (h1, _, _), (h2, _, _) = devs
    rem, _, _ = env.device(pid, role="gm_remote")
    st0 = env.state(pid)
    # another hero, GM commands, debug, start, enemy actions: refused for a hero device
    for t, pl in [("end_turn", {"hero": "h1"}), ("move", {"hero": "h1", "x": 2, "y": 2}),
                  ("debug_set_hp", {"character": "h2", "hp": 0}), ("debug_teleport", {"character": "h2", "x": 1, "y": 1}),
                  ("gm_trigger_event", {"event": "x"}), ("gm_fire_trigger", {"trigger": "x"}),
                  ("gm_quest_fail", {"quest": "x"}), ("narrative_skip_wait", {}), ("start", {"heroes": []}),
                  ("enemy_act", {"enemy": "x", "action": "end"}), ("gm_set_enemy_control", {"mode": "manual"}),
                  ("ack", {"hero": "h1"})]:
        r = env.cmd(env.lan, pid, t, headers=h2, **pl)
        assert r.status_code == 403 or r.json()["status"] == "rejected", (t, r.text)
    # gm_remote: only its whitelist, never hero / debug / enemy moves, never "ack" as a hero
    for t, pl in [("end_turn", {"hero": "h1"}), ("debug_set_hp", {"character": "h1", "hp": 0}),
                  ("enemy_act", {"enemy": "x", "action": "end"}), ("ack", {"hero": "h1"}),
                  ("roll", {"hero": "h1", "check_id": "c", "faces": [6]}), ("start", {"heroes": []})]:
        r = env.cmd(env.lan, pid, t, headers=rem, **pl)
        assert r.status_code == 403, (t, r.text)
    st1 = env.state(pid)
    assert st1 == st0


def test_display_socket_is_public_and_cannot_command(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    add_motive(env, pid)
    cm, s = ws_open(env.pc, pid, as_="display")
    try:
        v = recv(s, "view")
        blob = json.dumps(v)
        assert SECRET not in blob and "secretlurker" not in blob and "rng_seed" not in blob
        assert "state" not in v["view"] and "inventory" not in blob
        rev = v["revision"]
        s.send_json({"type": "command", "command": {"command_id": uuid.uuid4().hex, "type": "end_turn",
                                                    "expected_revision": rev, "payload": {"hero": "h1"}}})
        err = recv(s, "error")
        assert err["error"]["code"] == "forbidden"
    finally:
        cm.__exit__(None, None, None)
    # LAN sockets cannot pretend to be the display / computer
    with env.lan.websocket_connect(f"/ws/v2/playthroughs/{pid}") as s2:
        s2.send_json({"type": "auth", "token": None, "as": "display"})
        with pytest.raises(WebSocketDisconnect) as e:
            s2.receive_json()
        assert e.value.code == 4401


def test_no_rng_seed_or_other_secrets_in_any_role_view(env):
    for mode in ("gm", "no_gm"):
        pid, devs = env.group(mode, heroes=2)
        env.start(pid)
        add_motive(env, pid)
        seed = str(env.state(pid)["rng_seed"])
        views = {"pc": env.pc.get(f"{P}/{pid}/view").json()["view"],
                 "h1": env.lan.get(f"{P}/{pid}/view", headers=devs[0][0]).json()["view"],
                 "h2": env.lan.get(f"{P}/{pid}/view", headers=devs[1][0]).json()["view"]}
        for who, v in views.items():
            blob = json.dumps(v)
            assert "rng_seed" not in blob and f": {seed}" not in blob, (mode, who)
        assert SECRET in json.dumps(views["h1"])
        assert SECRET not in json.dumps(views["h2"]), mode
        if mode == "no_gm":     # the host on this computer is no GM: no secrets, no hidden enemy, no full state
            blob = json.dumps(views["pc"])
            assert SECRET not in blob and "secretlurker" not in blob and "state" not in views["pc"]


def test_command_response_and_stale_revision_are_role_filtered(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    add_motive(env, pid)
    h2 = devs[1][0]
    r = env.cmd(env.lan, pid, "end_turn", headers=h2, hero="h2", rev=0)    # stale on purpose
    assert r.status_code == 409
    blob = json.dumps(r.json())
    assert SECRET not in blob and "secretlurker" not in blob and "rng_seed" not in blob
    assert r.json()["error"]["params"]["state"]["viewer"] == "h2"


# ---------------------------------------------------------------------------------------------- defects

def test_qa001_unhashable_hero_payload_is_refused_not_500(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    h1 = devs[0][0]
    for client, hdr in ((env.lan, h1), (env.pc, {})):
        for t, pl in (("move", {"hero": ["h1"], "x": 1, "y": 1}), ("roll", {"hero": {"a": 1}, "check_id": "c",
                                                                            "faces": [1]})):
            try:
                r = env.cmd(client, pid, t, headers=hdr, **pl)
            except TypeError as e:          # TestClient re-raises the server exception (= HTTP 500)
                pytest.fail(f"server error for {t} {pl}: {e!r}")
            assert r.status_code in (403, 422) or r.json()["status"] == "rejected"


def test_qa001_unhashable_hero_over_ws_answers_error(env):
    pid, devs = env.group("no_gm", heroes=1)
    env.start(pid)
    token = devs[0][2]
    cm, s = ws_open(env.lan, pid, token)
    try:
        rev = recv(s, "view")["revision"]
        s.send_json({"type": "command", "command": {"command_id": uuid.uuid4().hex, "type": "move",
                                                    "expected_revision": rev, "payload": {"hero": ["h1"], "x": 1,
                                                                                          "y": 1}}})
        try:
            m = recv(s, "error")
        except Exception as e:      # TypeError re-raised by the TestClient / socket closed
            pytest.fail(f"socket died: {e!r}")
        assert m["error"]["code"] in ("forbidden", "invalid_command")
    finally:
        try:
            cm.__exit__(None, None, None)
        except Exception:
            pass


def test_qa005_phone_play_token_may_fetch_media(env):
    pid, devs = env.group("no_gm", heroes=1)
    env.start(pid)
    h1 = devs[0][0]
    assert env.lan.get("/api/v2/media/icon.qa.none").status_code == 401           # anonymous LAN: refused
    r = env.lan.get("/api/v2/media/icon.qa.none", headers=h1)
    assert r.status_code == 404, r.status_code      # authorised -> the id simply does not exist


def test_media_credits_need_a_device_token_on_lan(env):
    pid, devs = env.group("no_gm", heroes=1)
    assert env.lan.get("/api/v2/media/credits").status_code == 401
    assert env.lan.get("/api/v2/media/credits", headers={"Authorization": "Bearer junk"}).status_code == 401
    assert env.lan.get("/api/v2/media/credits", headers=devs[0][0]).status_code == 200
    assert env.pc.get("/api/v2/media/credits").status_code == 200
    env.pc.delete(f"{P}/{pid}/devices/{devs[0][1]}")                     # revoked token: refused again
    assert env.lan.get("/api/v2/media/icon.qa.none", headers=devs[0][0]).status_code == 401


def test_a_paired_phone_gets_the_map_picture_of_the_computer(env):
    """Audit C-SRV-04: a map picture uploaded on the computer (/api/assets/<sha>) is what the phone's board draws;
    a paired device reads it, an anonymous or revoked one does not."""
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 20, 30)).save(buf, "PNG")
    aid = env.pc.post("/api/assets", files={"file": ("map.png", buf.getvalue(), "image/png")}).json()["id"]
    pid, devs = env.group("no_gm", heroes=1)
    assert env.lan.get(f"/api/assets/{aid}").status_code == 401
    got = env.lan.get(f"/api/assets/{aid}", headers=devs[0][0])
    assert got.status_code == 200 and got.content == buf.getvalue()
    env.pc.delete(f"{P}/{pid}/devices/{devs[0][1]}")
    assert env.lan.get(f"/api/assets/{aid}", headers=devs[0][0]).status_code == 401


def test_the_lan_refuses_a_huge_body_before_reading_it(env):
    """Audit C-SRV-02: an unpaired LAN client cannot make the computer buffer a huge body before the 401 — a body
    over the LAN limit is answered 413 from its declared length; a normal pairing request still works."""
    from app.services.lan import LAN_MAX_BODY
    big = b"x" * (LAN_MAX_BODY + 1)
    r = env.lan.post("/api/v2/play/pair", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413
    r = env.lan.post("/api/assets", files={"file": ("m.png", big, "image/png")})
    assert r.status_code == 413
    assert env.lan.post("/api/v2/play/pair", json={"code": "000000"}).status_code in (400, 401, 403, 404, 409, 422, 429)


@pytest.mark.parametrize("mode", ["gm", "no_gm"])
def test_a_lost_phone_with_a_physical_check_open_does_not_lock_the_table(env, mode):
    """Audit C-SRV-01: the hero's phone is gone while its physical check waits. The computer revokes the phone; the
    hero passes to the computer, which enters the faces, and the game can be saved again."""
    from play.conftest import publish
    publish(env.svc, placements=[{"id": "gob", "ref": "en.goblin", "cell": {"x": 2, "y": 2}}], cid="camp.fight")
    pid = env.lobby(mode, cid="camp.fight", hero_count=1, dice_mode="physical")
    h, dev, _ = env.device(pid)
    env.seat(pid, h, "h1")
    env.start(pid)
    env.cmd(env.lan, pid, "attack", headers=h, hero="h1", target="s1.gob")
    check = env.lan.get(f"{P}/{pid}/view", headers=h).json()["view"]["my_pending"]
    assert check is not None
    assert env.pc.delete(f"{P}/{pid}/devices/{dev}").status_code == 200
    assert env.state(pid)["characters"]["h1"]["controller"] == "pc"
    r = env.cmd(env.pc, pid, "roll", hero="h1", check_id=check["check"], faces=[3] * check["dice_count"])
    assert r.status_code == 200 and r.json()["status"] == "committed", r.json()
    assert env.lan.get(f"{P}/{pid}/view", headers=h).status_code == 401        # the old phone is out
    r = env.pc.post(f"{P}/{pid}/save-and-finish", json={})
    assert r.status_code == 200, r.json()


def test_the_api_description_stays_on_the_computer(env):
    """Audit C-SRV-06: /docs, /redoc and /openapi.json are not served on the LAN; the computer still has them."""
    for url in ("/docs", "/redoc", "/openapi.json"):
        assert env.lan.get(url).status_code == 404, url
    assert env.pc.get("/openapi.json").json()["info"]["version"] == "0.3.3"
