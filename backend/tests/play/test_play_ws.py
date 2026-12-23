"""WebSocket /ws/v2/playthroughs/{pid} (A06, A07, V5): role-filtered pushes, reconnect to the same seat,
duplicate command over WS + REST applied once, auth / revocation closes."""

from __future__ import annotations

import json
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from .conftest import P

SECRET = "MOTIVE-ONLY-FOR-H1"


def recv(ws, type_):
    for _ in range(20):
        m = ws.receive_json()
        if m["type"] == type_:
            return m
    raise AssertionError(f"no {type_} message")


def connect(client, pid, token=None, as_=None):
    ws = client.websocket_connect(f"/ws/v2/playthroughs/{pid}")
    s = ws.__enter__()
    s.send_json({"type": "auth", "token": token, **({"as": as_} if as_ else {})})
    return ws, s


def clean(blob: str) -> bool:
    return SECRET not in blob and "secretlurker" not in blob and "rng_seed" not in blob


def test_ws_role_filtered_push_dedupe_and_reconnect(env):
    pid, devs = env.group("gm", heroes=2)
    env.start(pid)
    env.write_state(pid, lambda st: st["quests"].__setitem__(
        "q_motive", {"secret": True, "hero": "h1", "status": "active", "text": SECRET}))
    (h1, d1, t1), (h2, d2, t2) = devs
    socks = {}
    try:
        socks["gm"] = connect(env.pc, pid)
        socks["display"] = connect(env.pc, pid, as_="display")
        socks["h1"] = connect(env.lan, pid, t1)
        socks["h2"] = connect(env.lan, pid, t2)
        first = {}
        for k, (_, s) in socks.items():
            hello = recv(s, "hello")
            assert hello["protocol"] == "play-1"
            first[k] = recv(s, "view")
        assert first["h1"]["view"]["viewer"] == "h1" and SECRET in json.dumps(first["h1"])
        assert first["h2"]["view"]["viewer"] == "h2"
        assert "state" in first["gm"]["view"] and "secretlurker" in json.dumps(first["gm"])
        for k in ("display", "h2"):
            assert clean(json.dumps(first[k])), k
            assert "state" not in first[k]["view"]
        assert "me" not in first["display"]["view"]
        rev = first["gm"]["revision"]
        # h1 moves over WS: a result to the sender, a fresh view to everyone
        cid = uuid.uuid4().hex
        command = {"command_id": cid, "type": "move", "expected_revision": rev, "payload": {"hero": "h1", "x": 2, "y": 2}}
        socks["h1"][1].send_json({"type": "command", "command": command})
        res = recv(socks["h1"][1], "result")["result"]
        assert res["status"] == "committed" and res["revision"] == rev + 1
        for k, (_, s) in socks.items():
            m = recv(s, "view")
            assert m["revision"] == rev + 1, k
            if k in ("display", "h2"):
                assert clean(json.dumps(m)), k
        # the same command again over REST from the same device: replayed, nothing applied twice
        again = env.lan.post(f"{P}/{pid}/commands", headers=h1, json=command)
        assert again.status_code == 200 and again.json().get("replayed") is True
        assert env.pc.get(f"{P}/{pid}/view").json()["revision"] == rev + 1
        # the same command_id from the other phone is refused, never applied
        stolen = env.lan.post(f"{P}/{pid}/commands", headers=h2, json=command)
        assert stolen.status_code == 403 or stolen.json()["error"]["code"] in ("command_id_reused", "forbidden")
        # ping / resync never write: the revision does not move
        socks["h2"][1].send_json({"type": "ping"})
        assert recv(socks["h2"][1], "pong")
        socks["h2"][1].send_json({"type": "resync"})
        assert recv(socks["h2"][1], "view")["revision"] == rev + 1
        # a WS command for another hero is refused as an error message
        socks["h2"][1].send_json({"type": "command", "command": dict(command, command_id=uuid.uuid4().hex,
                                                                     expected_revision=rev + 1)})
        err = recv(socks["h2"][1], "error")["error"]
        assert err["code"] == "forbidden"
        # reconnect of h1 with the same token: the same seat, the current view
        socks.pop("h1")[0].__exit__(None, None, None)
        socks["h1"] = connect(env.lan, pid, t1)
        hello = recv(socks["h1"][1], "hello")
        assert hello["seat_id"] == "h1" and hello["device_id"] == d1
        v = recv(socks["h1"][1], "view")
        assert v["view"]["viewer"] == "h1" and v["revision"] == rev + 1
    finally:
        for ws, _ in socks.values():
            ws.__exit__(None, None, None)


def test_ws_auth_and_revocation(env):
    pid, devs = env.group("no_gm", heroes=1)
    env.start(pid)
    (h1, d1, t1), = devs
    with env.lan.websocket_connect(f"/ws/v2/playthroughs/{pid}") as s:     # LAN without a token
        s.send_json({"type": "auth", "token": None, "as": "pc"})
        with pytest.raises(WebSocketDisconnect) as e:
            s.receive_json()
        assert e.value.code == 4401
    other = env.lobby("no_gm")
    with env.lan.websocket_connect(f"/ws/v2/playthroughs/{other}") as s:   # token of another playthrough
        s.send_json({"type": "auth", "token": t1})
        with pytest.raises(WebSocketDisconnect) as e:
            s.receive_json()
        assert e.value.code == 4401
    with pytest.raises(WebSocketDisconnect) as e:
        with env.pc.websocket_connect("/ws/v2/playthroughs/nope") as s:
            s.receive_json()
    assert e.value.code == 4404
    ws, s = connect(env.lan, pid, t1)
    try:
        recv(s, "view")
        assert env.pc.delete(f"{P}/{pid}/devices/{d1}").status_code == 200
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(10):
                s.receive_json()
        assert e.value.code == 4401
    finally:
        ws.__exit__(None, None, None)
    assert env.lan.get(f"{P}/{pid}/view", headers=h1).status_code == 401


def test_ws_lobby_updates_and_online_flags(env):
    pid = env.lobby("no_gm", hero_count=2)
    h1, d1, t1 = env.device(pid)
    ws, s = connect(env.lan, pid, t1)
    try:
        lv = recv(s, "lobby")["lobby"]
        assert lv["you"]["seat"] is None
        env.lan.post(f"{P}/{pid}/seats/h1/claim", headers=h1)
        for _ in range(5):
            lv = recv(s, "lobby")["lobby"]
            if lv["you"]["seat"] == "h1":
                break
        assert lv["seats"][0]["mine"] and lv["seats"][0]["connected"]
    finally:
        ws.__exit__(None, None, None)
    pc_view = env.pc.get(f"{P}/{pid}/lobby").json()
    assert pc_view["seats"][0]["claimed"] and not pc_view["seats"][0]["connected"]   # offline, seat kept


def test_ws_shared_maps_tell_the_phones_how_far_their_dice_are(env):
    """0.3.3: presentation only — the phones hear up to which entry a shared map has shown its dice; a phone cannot say
    so itself, nothing is stored, and a map that is hidden or gone is no longer in the list."""
    pid, devs = env.group("no_gm", heroes=2)
    env.start(pid)
    (_, _, t1), (_, _, t2) = devs
    rev = env.pc.get(f"{P}/{pid}/view").json()["revision"]
    socks = {}
    try:
        socks["h1"] = connect(env.lan, pid, t1)
        assert recv(socks["h1"][1], "stage")["maps"] == []            # always told on connect, before the first view
        recv(socks["h1"][1], "view")
        socks["host"] = connect(env.pc, pid)
        recv(socks["host"][1], "view")
        socks["host"][1].send_json({"type": "stage", "shown": 7})
        first = recv(socks["h1"][1], "stage")["maps"]
        assert [m["shown"] for m in first] == [7]
        # the table window is a second map
        socks["table"] = connect(env.pc, pid, as_="display")
        recv(socks["table"][1], "view")
        socks["table"][1].send_json({"type": "stage", "shown": 5})
        two = recv(socks["h1"][1], "stage")["maps"]
        assert [m["shown"] for m in two] == [7, 5] and two[0] == first[0]
        # a phone that joins now knows both before its first view; what a phone says is ignored, so is nonsense
        socks["h2"] = connect(env.lan, pid, t2)
        assert recv(socks["h2"][1], "stage")["maps"] == two
        recv(socks["h2"][1], "view")
        socks["h2"][1].send_json({"type": "stage", "shown": 99})
        for bad in (True, -1, "7", 1.5, [1]):
            socks["host"][1].send_json({"type": "stage", "shown": bad})
        socks["host"][1].send_json({"type": "stage", "shown": 7})     # no news: nothing is sent
        socks["host"][1].send_json({"type": "stage", "shown": 8})
        assert [m["shown"] for m in recv(socks["h1"][1], "stage")["maps"]] == [8, 5]
        # hidden, then gone
        socks["host"][1].send_json({"type": "stage", "shown": None})
        assert [m["shown"] for m in recv(socks["h1"][1], "stage")["maps"]] == [5]
        socks.pop("table")[0].__exit__(None, None, None)
        assert recv(socks["h1"][1], "stage")["maps"] == []
        assert env.pc.get(f"{P}/{pid}/view").json()["revision"] == rev
    finally:
        for ws, _ in socks.values():
            ws.__exit__(None, None, None)
