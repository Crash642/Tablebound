"""Follow-up E3: hero phones and the host capability (TestClient over the LAN-marked app; a real
phone is NOT used here — real hardware is NOT RUN).

E-HERO-01 two personal invitations: exclusive own hero, first snapshot, allowed action, refusal of the
other hero / other campaign. E-HOST-01 explicit host grant/revoke, save + pause on the current
campaign, ordinary hero refused, no GM/author/blind elevation. E-HERO-02 retry/duplicate/stale and a
replaced phone; the PC stays usable; the old GM remote is unchanged. E-HERO-03 two phones + the
public display play the adventure without the PC, private data stays private.
"""

import pytest
from fastapi.testclient import TestClient

from conftest import LoopbackClient, cmd
from app.services.lan import mark_lan


@pytest.fixture
def pc(app_):
    with LoopbackClient(app_) as c:
        yield c


@pytest.fixture
def app_(data_dir):
    from app.main import create_app
    from conftest import seeded_rng
    return create_app(data_dir, rng=seeded_rng(7))


@pytest.fixture
def lan(app_):
    with TestClient(mark_lan(app_)) as c:
        yield c


def adventure(pc, mode="free") -> str:
    sid = pc.post("/api/campaigns", json={"name": "Башня", "template": "adventure", "scenario": "black_tower",
                                          "mode": mode, "show_table": True}).json()["id"]
    pc.post(f"/api/campaigns/{sid}/activate")
    return sid


def phone(pc, lan, sid, hero, host=False):
    inv = pc.post("/api/hero/invitations", json={"session_id": sid, "hero_id": hero, "host": host})
    assert inv.status_code == 200, inv.text
    code = inv.json().get("code") or inv.json()["urls"][0].split("#pair=")[1]
    r = lan.post("/api/hero/pair", json={"code": code, "name": hero})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["device_id"], code


def act(lan, h, type_, payload, rev=None, cid=None):
    body = cmd(type_, payload, **({"expected_revision": rev} if rev is not None else {}))
    if cid:
        body["command_id"] = cid
    r = lan.post("/api/hero/commands", json=body, headers=h)
    return r


def state(lan, h):
    r = lan.get("/api/hero/state", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_e_hero_01_exclusive_own_hero_and_private_inventory(pc, lan):
    sid = adventure(pc)
    ht, _, _ = phone(pc, lan, sid, "tarn")
    hm, _, _ = phone(pc, lan, sid, "mira")
    st = state(lan, ht)
    adv = st["adventure"]
    assert st["hero_id"] == "tarn" and adv["me"]["id"] == "tarn" and adv["me"]["items"]
    assert [t["id"] for t in adv["team"]] == ["mira"] and "items" not in adv["team"][0]  # private inventory
    assert "table" not in st and "scenes" not in str(st)  # no map on the phone
    ch = adv["choices"][0]["id"]
    # acting for the other hero is refused without any state change
    r = act(lan, ht, "adv.choose", {"node_id": adv["node_id"], "choice_id": ch, "hero_id": "mira"}, st["revision"]).json()
    assert r["status"] == "rejected" and r["error"]["code"] == "not_your_hero"
    assert state(lan, ht)["revision"] == st["revision"]
    # the hero id is filled in by the server from the seat
    r = act(lan, ht, "adv.choose", {"node_id": adv["node_id"], "choice_id": ch}, st["revision"]).json()
    assert r["status"] == "committed", r
    # GM-only commands and other campaigns are out of reach
    assert act(lan, hm, "blackout.set", {"on": True}).status_code == 403
    assert lan.get(f"/api/sessions/{sid}/state", headers=hm).status_code == 403
    assert lan.get("/api/authoring/scenarios", headers=hm).status_code == 403
    other = adventure(pc)
    assert lan.get(f"/api/sessions/{other}/player-state", headers=hm).status_code in (401, 403)


def test_e_hero_01_turns_mode_shows_choices_only_to_the_active_hero(pc, lan):
    sid = adventure(pc, mode="turns")
    ht, _, _ = phone(pc, lan, sid, "tarn")
    hm, _, _ = phone(pc, lan, sid, "mira")
    t, m = state(lan, ht)["adventure"], state(lan, hm)["adventure"]
    assert t["my_turn"] != m["my_turn"]
    waiting, acting = (hm, ht) if t["my_turn"] else (ht, hm)
    st = state(lan, acting)
    r = act(lan, acting, "adv.choose", {"node_id": st["adventure"]["node_id"],
                                        "choice_id": st["adventure"]["choices"][0]["id"]}, st["revision"]).json()
    assert r["status"] == "committed"
    assert state(lan, waiting)["adventure"]["my_turn"] is True  # the engine passed the turn


def test_e_host_01_explicit_host_save_pause_and_no_elevation(pc, lan):
    sid = adventure(pc)
    host, host_dev, _ = phone(pc, lan, sid, "tarn", host=True)
    hero, hero_dev, _ = phone(pc, lan, sid, "mira")
    assert state(lan, host)["host"] is True and state(lan, hero)["host"] is False
    # an ordinary hero cannot save or pause
    assert act(lan, hero, "adv.save", {"slot": 1}).json()["error"]["code"] == "not_host"
    assert act(lan, hero, "session.pause", {"on": True}).json()["error"]["code"] == "not_host"
    # the host saves and pauses; a paused session refuses actions but not saving
    assert act(lan, host, "adv.save", {"slot": 1}).json()["status"] == "committed"
    assert act(lan, host, "session.pause", {"on": True}).json()["status"] == "committed"
    st = state(lan, hero)
    assert st["paused"] is True and st["adventure"]["choices"] == []
    r = act(lan, hero, "adv.choose", {"node_id": st["adventure"]["node_id"], "choice_id": "x"}, st["revision"]).json()
    assert r["error"]["code"] == "paused"
    assert act(lan, host, "adv.save", {"slot": 2}).json()["status"] == "committed"
    assert act(lan, host, "session.pause", {"on": False}).json()["status"] == "committed"
    # host is still no GM / author / blind reveal
    assert act(lan, host, "blackout.set", {"on": False}).status_code == 403
    assert act(lan, host, "scene.publish", {"scene_id": "x"}).status_code == 403
    assert lan.post("/api/authoring/scenarios/x/reveal", json={"confirm": True}, headers=host).status_code == 403
    assert lan.post("/api/hero/invitations", json={"session_id": sid, "hero_id": "mira", "host": True},
                    headers=host).status_code == 403
    assert lan.put(f"/api/hero/seats/{hero_dev}/host", json={"on": True}, headers=host).status_code == 403
    # revoke host on the PC: the phone keeps its hero, loses session control
    assert pc.put(f"/api/hero/seats/{host_dev}/host", json={"on": False}).status_code == 200
    assert state(lan, host)["host"] is False
    assert act(lan, host, "adv.save", {"slot": 3}).json()["error"]["code"] == "not_host"


def test_e_hero_02_retry_stale_replaced_phone_and_pc_fallback(pc, lan):
    sid = adventure(pc)
    ht, dev1, _ = phone(pc, lan, sid, "tarn")
    st = state(lan, ht)
    payload = {"node_id": st["adventure"]["node_id"], "choice_id": st["adventure"]["choices"][0]["id"]}
    r1 = act(lan, ht, "adv.choose", payload, st["revision"], cid="retry-001-abc").json()
    r2 = act(lan, ht, "adv.choose", payload, st["revision"], cid="retry-001-abc").json()
    assert r1 == r2 and r1["status"] == "committed"  # duplicate: same result, applied once
    assert state(lan, ht)["revision"] == r1["revision"]
    stale = act(lan, ht, "adv.choose", payload, st["revision"])  # acted on an old screen
    assert stale.status_code == 409 and stale.json()["state"]["hero_id"] == "tarn"
    # the phone is lost: a new invitation for the same hero replaces it, the old token stops working
    ht2, dev2, used_code = phone(pc, lan, sid, "tarn")
    assert lan.get("/api/hero/state", headers=ht).status_code == 401
    assert state(lan, ht2)["hero_id"] == "tarn"
    assert lan.post("/api/hero/pair", json={"code": used_code, "name": "again"}).status_code == 403  # one-time
    # the PC keeps playing the same campaign (no phone needed)
    s = pc.get(f"/api/sessions/{sid}/state").json()
    ch = pc.get(f"/api/sessions/{sid}/player-state").json()["adventure"]["choices"]
    assert ch and s["adventure"]["status"] == "playing"
    r = pc.post(f"/api/sessions/{sid}/commands", json=cmd("adv.choose", {
            "node_id": s["adventure"]["node_id"], "choice_id": ch[0]["id"], "hero_id": "mira"},
        expected_revision=s["revision"])).json()
    assert r["status"] == "committed"
    # the old GM remote pairing still works as before
    code, _ = pc.app.state.auth.create_pairing("remote")
    assert lan.post("/api/remote/pair", json={"code": code, "name": "Пульт"}).status_code == 200


def test_e_hero_03_two_phones_and_the_display_play_without_the_pc(pc, lan):
    sid = adventure(pc)
    phones = {"tarn": phone(pc, lan, sid, "tarn")[0], "mira": phone(pc, lan, sid, "mira")[0]}
    seen_display = []
    with pc.websocket_connect(f"/ws/sessions/{sid}?role=display") as disp, \
            lan.websocket_connect(f"ws://testserver/ws/sessions/{sid}?role=hero") as ws:
        ws.send_json({"type": "auth", "token": phones["mira"]["Authorization"][7:]})
        first = ws.receive_json()
        while first.get("type") != "state":
            first = ws.receive_json()
        assert first["state"]["hero_id"] == "mira" and "items" not in str(first["state"]["adventure"]["team"])
        msg = disp.receive_json()
        while msg.get("type") != "state":
            msg = disp.receive_json()
        seen_display.append(msg)
        assert seen_display[0]["type"] == "state" and "adventure" not in seen_display[0]["state"]
        priority = ["campfire", "talk", "search", "open", "try", "next"]
        moves = 0
        for _ in range(60):
            moved = False
            for hero, h in phones.items():
                st = state(lan, h)
                adv = st["adventure"]
                if adv["status"] != "playing":
                    break
                if not adv["my_turn"]:
                    continue
                ids = [c["id"] for c in adv["choices"]]
                if not ids:
                    continue
                choice = next((p for p in priority if p in ids), ids[0])
                r = act(lan, h, "adv.choose", {"node_id": adv["node_id"], "choice_id": choice}, st["revision"]).json()
                if r["status"] == "committed":
                    moves += 1
                    moved = True
                    break
            st = state(lan, phones["tarn"])
            if st["adventure"]["status"] != "playing":
                if st["adventure"]["status"] == "defeated":
                    act(lan, phones["tarn"], "adv.recover", {}, st["revision"])
                    continue
                break
            if not moved:
                break
        assert moves >= 5  # the story advanced by phone actions only, no PC clicks
    # the projector got only the public view (no hero inventory, no node choices)
    pub = pc.get(f"/api/sessions/{sid}/public-state").json()
    assert "adventure" not in pub and "items" not in str(pub)
