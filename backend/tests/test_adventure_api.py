"""G1 through the real command path: atomicity, idempotent rolls, roles, privacy, save slots."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from app.adventure.scenario import load_scenario
from app.domain.dice import seeded_rng
from app.main import create_app
from app.storage.db import DiceRollRow
from tests.conftest import Api, LoopbackClient, cmd

SCN = load_scenario("black_tower")
OBSERVED = {"adv.choose", "adv.use", "adv.give", "adv.recover", "adv.load"}


class PlayApi(Api):
    """Like /play: player intents carry the revision the player saw (audit G1-04)."""

    def post(self, type_, payload=None, **kw):
        if type_ in OBSERVED and "expected_revision" not in kw:
            kw["expected_revision"] = self.state()["revision"]
        return super().post(type_, payload, **kw)


@pytest.fixture
def adv(api):
    r = api.c.post("/api/campaigns", json={"name": "Сигнал", "template": "adventure", "mode": "free",
                                           "show_table": True})  # the user allowed showing the table
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert api.c.post(f"/api/campaigns/{sid}/activate").status_code == 200
    return PlayApi(api.c)


def view(a: Api):
    r = a.c.get(f"{a.base}/player-state")
    assert r.status_code == 200, r.text
    return r.json()


def choose(a: Api, choice, hero="mira", **kw):
    v = view(a)["adventure"]  # what the player saw when clicking
    node = a.state()["adventure"]["node_id"]
    return a.post("adv.choose", {"node_id": node, "choice_id": choice, "hero_id": hero}, **kw), v


def dice_rows(a: Api) -> int:
    with a.c.app.state.service._sm() as db:
        return db.scalar(select(func.count()).select_from(DiceRollRow).where(DiceRollRow.session_id == a.sid))


def test_adventure_campaign_builds_scenes_and_publishes_start(adv):
    st = adv.state()
    assert set(st["scenes"]) == {m.id for m in SCN.maps}
    assert st["published_scene_id"] == "ruins" and st["blackout"] is False
    assert st["adventure"]["node_id"] == "yard" and st["adventure"]["mode"] == "free"
    pub = adv.public()
    assert pub["scene"]["id"] == "ruins"
    assert "adventure" not in json.dumps(pub)  # the projector never gets the story
    hidden = [t for t in st["scenes"]["ruins"]["tokens"].values() if t["hidden"]]
    assert {t["id"] for t in hidden} == {"raven"}
    assert all(t["id"] != "raven" for t in pub["scene"]["tokens"])


def test_choice_commits_moves_tokens_and_reveals(adv):
    fog_rev = adv.state()["scenes"]["ruins"]["fog"]["rev"]
    r, _ = choose(adv, "to_door")
    assert r["status"] == "committed"
    st = adv.state()
    assert st["adventure"]["node_id"] == "door"
    assert st["scenes"]["ruins"]["tokens"]["tarn"]["pos_map_px"] == {"x": 18.5 * 70, "y": 12.5 * 70}
    assert st["scenes"]["ruins"]["fog"]["rev"] > fog_rev


def test_check_roll_is_server_side_recorded_and_idempotent(adv):
    choose(adv, "to_door")
    node = adv.state()["adventure"]["node_id"]
    c = cmd("adv.choose", {"node_id": node, "choice_id": "lock", "hero_id": "mira"},
            expected_revision=adv.state()["revision"])
    before = dice_rows(adv)
    r1 = adv.c.post(f"{adv.base}/commands", json=c).json()
    rev = adv.state()["revision"]
    r2 = adv.c.post(f"{adv.base}/commands", json=c).json()
    assert r1 == r2 and r1["data"]["roll"]["values"] == r2["data"]["roll"]["values"]
    assert r1["data"]["roll"]["modifier"] == 3 + 1 and r1["data"]["roll"]["sides"] == 6
    assert dice_rows(adv) == before + 1 and adv.state()["revision"] == rev  # no second roll, no change
    log = adv.state()["adventure"]["log"]
    assert [e for e in log if e["kind"] == "check"][-1]["roll"]["roll_id"] == r1["data"]["roll"]["id"]


def test_stale_node_and_rule_errors_are_rejected_without_change(adv):
    rev = adv.state()["revision"]
    r = adv.post("adv.choose", {"node_id": "door", "choice_id": "lock", "hero_id": "mira"})
    assert r["status"] == "rejected" and r["error"]["code"] == "stale"
    r = adv.post("adv.choose", {"node_id": "yard", "choice_id": "ask_raven", "hero_id": "mira"})
    assert r["error"]["code"] == "unknown_choice"
    r = adv.post("adv.choose", {"node_id": "yard", "choice_id": "campfire", "hero_id": "ghost"})
    assert r["error"]["code"] == "unknown_hero"
    assert adv.state()["revision"] == rev


def test_intent_from_before_restart_is_refused(adv):
    """G1-04: same node and choice after a restart is still a click on a game that is gone."""
    body = {"node_id": "yard", "choice_id": "campfire", "hero_id": "tarn"}
    r = adv.c.post(f"{adv.base}/commands", json=cmd("adv.choose", body))  # no observed revision
    assert r.json()["error"]["code"] == "revision_required"
    seen = adv.state()["revision"]
    adv.ok("adv.start", {"scenario": "black_tower", "mode": "free"})  # restart: node is yard again
    r = adv.c.post(f"{adv.base}/commands", json=cmd("adv.choose", body, expected_revision=seen))
    assert r.status_code == 409
    assert "tonic" not in adv.state()["adventure"]["heroes"]["tarn"]["items"]


def test_turns_mode_enforced_by_server(api):
    sid = api.c.post("/api/campaigns", json={"name": "Т", "template": "adventure", "mode": "turns"}).json()["id"]
    api.c.post(f"/api/campaigns/{sid}/activate")
    a = PlayApi(api.c)
    r = a.post("adv.choose", {"node_id": "yard", "choice_id": "campfire", "hero_id": "mira"})
    assert r["error"]["code"] == "not_your_turn"
    assert a.post("adv.choose", {"node_id": "yard", "choice_id": "campfire", "hero_id": "tarn"})["status"] == "committed"
    assert view(a)["adventure"]["active"] == "mira"


def test_player_view_privacy(adv):
    v = view(adv)
    raw = json.dumps(v, ensure_ascii=False)
    assert v["adventure"]["node_title"] == "Двор у башни"
    for n in SCN.nodes:
        if n.id != "yard":
            assert n.text not in raw
    for secret in ("goto", "flags", "used", "visited", "checkpoint", "velm_trust", "end_light"):
        assert secret not in raw
    assert "regions" not in raw and "events" not in raw  # table part is the projector's public view
    v2 = adv.c.get(f"{adv.base}/remote-state").json()  # the GM remote view has no story either
    assert "adventure" not in json.dumps(v2)


def test_player_state_forbidden_over_lan(adv, lan_client, paired):
    headers, _, _ = paired
    r = lan_client.get(f"{adv.base}/player-state", headers=headers)
    assert r.status_code == 403
    r = lan_client.post(f"{adv.base}/commands", headers=headers,
                        json=cmd("adv.choose", {"node_id": "yard", "choice_id": "campfire", "hero_id": "mira"}))
    assert r.status_code == 200 and r.json()["error"]["code"] == "forbidden"


def test_ws_player_role_gets_player_view_and_dice(adv, client):
    with client.websocket_connect(f"/ws/sessions/{adv.sid}?role=player") as ws:
        assert ws.receive_json()["type"] == "hello"
        first = ws.receive_json()
        assert first["type"] == "state" and first["state"]["adventure"]["node_title"] == "Двор у башни"
        assert "scenes" not in first["state"]
        choose(adv, "raven")
        msgs = [ws.receive_json(), ws.receive_json()]
        kinds = {m["type"] for m in msgs}
        assert kinds == {"state", "dice"}


def test_ws_player_role_refused_from_lan(adv, lan_client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as e:
        with lan_client.websocket_connect(f"/ws/sessions/{adv.sid}?role=player") as ws:
            ws.receive_json()
    assert e.value.code == 4403


def test_display_dice_respects_blackout_but_player_still_sees(adv, client):
    adv.ok("blackout.set", {"on": True})
    with client.websocket_connect(f"/ws/sessions/{adv.sid}?role=display") as d, \
            client.websocket_connect(f"/ws/sessions/{adv.sid}?role=player") as p:
        d.receive_json(); d.receive_json(); p.receive_json(); p.receive_json()
        choose(adv, "raven")
        assert d.receive_json()["type"] == "state"
        assert {p.receive_json()["type"], p.receive_json()["type"]} == {"state", "dice"}
        d.send_json({"type": "ping"})
        assert d.receive_json()["type"] == "pong"  # no dice message was queued for the display


def test_save_load_restores_progress_fog_and_keeps_calibration(adv):
    choose(adv, "campfire")
    assert adv.ok("adv.save", {"slot": 1})["data"]["slot"]["label"] == "Двор у башни"
    fog_before = adv.c.get(f"{adv.base}/scenes/ruins/fog.png").content
    choose(adv, "to_door")
    assert adv.c.get(f"{adv.base}/scenes/ruins/fog.png").content != fog_before
    prof = adv.state()["projection"]
    prof["table_w_mm"] = 1000
    adv.ok("projection.set", prof)
    rev_fog = adv.state()["scenes"]["ruins"]["fog"]["rev"]
    adv.ok("blackout.set", {"on": True})
    adv.ok("adv.load", {"slot": 1})
    st = adv.state()
    assert st["adventure"]["node_id"] == "yard" and "tonic" in st["adventure"]["heroes"]["mira"]["items"]
    assert st["projection"]["table_w_mm"] == 1000  # calibration is not part of a save
    assert st["blackout"] is True  # G1-02: a load never lifts the safety blackout
    assert st["scenes"]["ruins"]["fog"]["rev"] > rev_fog  # clients cannot reuse a cached mask
    assert adv.c.get(f"{adv.base}/scenes/ruins/fog.png").content == fog_before
    slots = adv.c.get(f"{adv.base}/adventure/saves").json()["slots"]
    assert [s["slot"] for s in slots] == [1, 2, 3] and slots[0]["label"] and slots[1]["label"] is None


def test_empty_slot_and_bad_slot(adv):
    assert adv.post("adv.load", {"slot": 2})["error"]["code"] == "empty_slot"
    assert adv.post("adv.save", {"slot": 4})["error"]["code"] == "invalid_payload"


def test_save_survives_restart(data_dir):
    app1 = create_app(data_dir, rng=seeded_rng(1))
    with LoopbackClient(app1) as c:
        a = Api(c)
        sid = c.post("/api/campaigns", json={"name": "S", "template": "adventure"}).json()["id"]
        c.post(f"/api/campaigns/{sid}/activate")
        a = PlayApi(c)
        a.post("adv.choose", {"node_id": "yard", "choice_id": "to_door", "hero_id": "tarn"})
        a.ok("adv.save", {"slot": 2})
        a.post("adv.choose", {"node_id": "door", "choice_id": "back", "hero_id": "mira"})
    app2 = create_app(data_dir, rng=seeded_rng(2))
    with LoopbackClient(app2) as c:
        a = PlayApi(c)
        assert a.sid == sid
        assert a.state()["adventure"]["node_id"] == "yard"  # autosaved progress
        a.ok("adv.load", {"slot": 2})
        assert a.state()["adventure"]["node_id"] == "door"


def test_restart_adventure_reuses_scenes_and_bumps_fog(adv):
    choose(adv, "to_door")
    rev = adv.state()["scenes"]["ruins"]["fog"]["rev"]
    adv.ok("blackout.set", {"on": True})
    adv.ok("adv.start", {"scenario": "black_tower", "mode": "turns"})
    st = adv.state()
    assert st["blackout"] is True  # G1-02: a restart never lifts the safety blackout
    assert st["adventure"]["node_id"] == "yard" and st["adventure"]["mode"] == "turns"
    assert st["scenes"]["ruins"]["fog"]["rev"] > rev
    assert st["scenes"]["ruins"]["tokens"]["tarn"]["pos_map_px"]["x"] == 3.5 * 70


def test_scene_restored_by_load_never_reuses_a_fog_rev(adv):
    """G1-07: a scene dropped by one load and brought back by another gets a fresh fog rev."""
    adv.ok("adv.save", {"slot": 1})
    extra = adv.ok("scene.create", {"name": "Extra", "demo": "crypt"})["data"]["scene_id"]
    adv.ok("adv.save", {"slot": 2})
    adv.ok("fog.reset", {"scene_id": extra, "revealed": True})
    issued = adv.state()["scenes"][extra]["fog"]["rev"]
    adv.ok("adv.load", {"slot": 1})
    assert extra not in adv.state()["scenes"]
    adv.ok("adv.load", {"slot": 2})
    assert adv.state()["scenes"][extra]["fog"]["rev"] > issued


def test_scenario_owned_structure_is_protected_play_is_not(adv):
    """G1-05: the GM cannot break what the adventure refers to; ordinary play stays free."""
    for t, p in [("scene.delete", {"scene_id": "hall"}),
                 ("region.delete", {"scene_id": "ruins", "region_id": next(iter(SCN.map["ruins"].regions))}),
                 ("token.delete", {"scene_id": "ruins", "token_id": "tarn"}),
                 ("scene.update", {"scene_id": "hall", "grid": {"map_cell_px": 50}})]:
        assert adv.post(t, p)["error"]["code"] == "scenario_owned", t
    adv.ok("token.update", {"scene_id": "ruins", "token_id": "raven", "patch": {"hidden": False}})
    adv.ok("scene.update", {"scene_id": "hall", "grid": {"map_cell_px": 70, "opacity": 0.2}})
    adv.ok("scene.rename", {"scene_id": "hall", "name": "Зал"})
    r, _ = choose(adv, "to_door")
    assert r["status"] == "committed"


def test_new_game_shows_the_table_only_with_explicit_permission(api):
    """G1-02: creating a new game never lifts a blackout on its own."""
    for show, dark in ((False, True), (True, False)):
        r = api.c.post("/api/campaigns", json={"name": "N", "template": "adventure", "show_table": show})
        sid = r.json()["id"]
        assert api.c.get(f"/api/sessions/{sid}/state").json()["blackout"] is dark


def test_unknown_scenario_rejected(api):
    count = len(api.c.get("/api/campaigns").json()["campaigns"])
    r = api.c.post("/api/campaigns", json={"name": "X", "template": "adventure", "scenario": "nope"})
    assert r.status_code == 422  # G1-01: a clear error, and no empty ghost campaign
    assert len(api.c.get("/api/campaigns").json()["campaigns"]) == count
    r = api.post("adv.start", {"scenario": "nope"})
    assert r["error"]["code"] == "bad_scenario"
    r = api.c.get("/api/adventures").json()
    assert r["adventures"] == [{"id": "black_tower", "title": "Сигнал из Чёрной башни"}]


def test_full_good_run_through_api(adv):
    """Whole adventure over HTTP with the seeded server RNG: retries a check until it passes."""
    def until_success(choice, hero):
        for _ in range(40):
            st = adv.state()["adventure"]
            assert st["status"] == "playing", "heroes fell during the scripted run"
            if choice not in [c["id"] for c in view(adv)["adventure"]["choices"]]:
                return
            r, _ = choose(adv, choice, hero)
            assert r["status"] == "committed", r
            last = [e for e in adv.state()["adventure"]["log"] if e["kind"] == "check"][-1]
            if last["roll"]["success"]:
                return
            for h in ("tarn", "mira"):  # keep heroes standing with the healing they have
                hv = next(x for x in view(adv)["adventure"]["heroes"] if x["id"] == h)
                if hv["hp"] <= 3:
                    usable = [i["id"] for i in hv["items"] if i["usable"]]
                    if usable:
                        adv.ok("adv.use", {"hero_id": h, "item_id": usable[0]})
        raise AssertionError(f"{choice} never succeeded")

    choose(adv, "to_door")
    until_success("lock", "mira")
    assert adv.state()["adventure"]["node_id"] == "hall"
    choose(adv, "down")
    until_success("shelves", "mira")
    choose(adv, "lamp")
    choose(adv, "ask")
    choose(adv, "show_chart")
    choose(adv, "back")
    choose(adv, "up")
    choose(adv, "crank")
    until_success("brace", "tarn")
    until_success("align", "mira")
    r, _ = choose(adv, "signal")
    v = view(adv)["adventure"]
    assert v["status"] == "ended" and v["ending"]["kind"] == "good" and v["choices"] == []
    assert adv.public()["scene"]["id"] == "beacon"
