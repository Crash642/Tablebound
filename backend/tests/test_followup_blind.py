"""Follow-up T1 (EV-01): direct GM commands must not open a scene still ahead of a blind adventure.

Before the fix, scene.publish / scene.select_working / fog.* / token.* / region.* / story.configure
accepted the id of a hidden scenario map and put it on the table (and into the GM view) before the
adventure reached it. The ordinary engine transitions and the explicit author reveal keep working;
an ordinary (non-blind) campaign is not affected.
"""

import pytest

from conftest import LoopbackClient, cmd
from app.domain.state import SessionState


@pytest.fixture
def c(night_app):
    with LoopbackClient(night_app) as client:
        yield client


def blind(c):
    r = c.post("/api/generator/blind", json={"doc": {"context": "fantasy.kingdom.village", "seed": 11}})
    assert r.status_code == 200, r.text
    return r.json()["campaign_id"]


def raw(app, sid) -> SessionState:
    """The server-side truth (what only the trusted local owner could read from SQLite)."""
    return app.state.service.load(sid)


def hidden_scene(app, sid):
    st = raw(app, sid)
    hidden = [k for k in st.scenes if k != st.published_scene_id]
    assert hidden, "the generated adventure must have more than one map for this test"
    sc = st.scenes[hidden[0]]
    return st, sc


def send(c, sid, type_, payload):
    r = c.post(f"/api/sessions/{sid}/commands", json=cmd(type_, payload))
    assert r.status_code == 200, r.text
    return r.json()


def direct_commands(sc):
    region = next(iter(sc.regions), "r")
    token = next(iter(sc.tokens), "t")
    return [
        ("scene.publish", {"scene_id": sc.id}),
        ("scene.select_working", {"scene_id": sc.id}),
        ("scene.rename", {"scene_id": sc.id, "name": "x"}),
        ("scene.delete", {"scene_id": sc.id}),
        ("fog.reset", {"scene_id": sc.id, "revealed": True}),
        ("fog.rect", {"scene_id": sc.id, "mode": "reveal", "x_map_px": 0, "y_map_px": 0, "w_map_px": 10, "h_map_px": 10}),
        ("fog.paint", {"scene_id": sc.id, "mode": "reveal", "radius_map_px": 5, "points": [{"x": 1, "y": 1}]}),
        ("fog.region", {"scene_id": sc.id, "region_id": region, "mode": "reveal"}),
        ("fog.undo", {"scene_id": sc.id}),
        ("fog.set_enabled", {"scene_id": sc.id, "enabled": False}),
        ("token.update", {"scene_id": sc.id, "token_id": token, "patch": {"hidden": False}}),
        ("token.delete", {"scene_id": sc.id, "token_id": token}),
        ("region.delete", {"scene_id": sc.id, "region_id": region}),
        ("scene.update", {"scene_id": sc.id, "placement": None}),
        ("token.create", {"scene_id": sc.id, "token": {"pos_map_px": {"x": 1, "y": 1}}}),
        ("region.create", {"scene_id": sc.id, "region": {"name": "x", "x_map_px": 0, "y_map_px": 0,
                                                          "w_map_px": 5, "h_map_px": 5}}),
        ("story.configure", {"beats": [], "events": [{"id": "e1", "name": "E", "actions": [
            {"type": "scene.publish", "scene_id": sc.id}]}]}),
    ]


def test_t1_direct_gm_commands_cannot_open_a_hidden_blind_scene(c, night_app):
    sid = blind(c)
    st0, sc = hidden_scene(night_app, sid)
    for type_, payload in direct_commands(sc):
        r = send(c, sid, type_, payload)
        # indistinguishable from a scene that does not exist: no hint the id is real
        assert r["status"] == "rejected", (type_, r)
        assert r["error"]["code"] == "unknown_scene", (type_, r)
    st1 = raw(night_app, sid)
    assert st1.revision == st0.revision
    assert st1.published_scene_id == st0.published_scene_id
    assert st1.scenes[sc.id].model_dump() == st0.scenes[sc.id].model_dump()
    # the GM surfaces (REST + the fog image) still do not show it
    view = c.get(f"/api/sessions/{sid}/state").json()
    assert list(view["scenes"]) == [st0.published_scene_id]
    assert c.get(f"/api/sessions/{sid}/scenes/{sc.id}/fog.png").status_code == 404


def test_t1_unknown_and_hidden_scene_answers_are_identical(c, night_app):
    sid = blind(c)
    _, sc = hidden_scene(night_app, sid)
    a = send(c, sid, "scene.publish", {"scene_id": sc.id})
    b = send(c, sid, "scene.publish", {"scene_id": "no_such_scene"})
    assert a["error"] == b["error"]


def test_t1_ws_snapshot_of_blind_campaign_stays_spoiler_free(c, night_app):
    sid = blind(c)
    st, sc = hidden_scene(night_app, sid)
    send(c, sid, "scene.publish", {"scene_id": sc.id})
    with c.websocket_connect(f"/ws/sessions/{sid}?role=gm") as ws:
        msg = ws.receive_json()
        while msg.get("type") != "state":
            msg = ws.receive_json()
        assert list(msg["state"]["scenes"]) == [st.published_scene_id]
        assert sc.id not in str(msg)


def test_t1_current_scene_tools_and_engine_transitions_still_work(c, night_app):
    sid = blind(c)
    st = raw(night_app, sid)
    pub = st.published_scene_id
    # the GM can still work with the fog of the scene that is on the table
    r = send(c, sid, "fog.rect", {"scene_id": pub, "mode": "reveal", "x_map_px": 0, "y_map_px": 0,
                                  "w_map_px": 10, "h_map_px": 10})
    assert r["status"] == "committed"
    # the adventure itself still moves to the next map (positive control: G1 transition)
    end = play(c, sid)
    assert end["status"] == "ended"
    assert raw(night_app, sid).published_scene_id != pub or len(st.scenes) == 1


PRIORITY = ["talk", "search", "open", "try", "next", "go0"]


def play(c, sid, limit=200):
    """Drives the real engine through the player API, like the demo runner does."""
    for _ in range(limit):
        st = c.get(f"/api/sessions/{sid}/state").json()
        adv = st["adventure"]
        if adv["status"] == "ended":
            return adv
        body = {"expected_revision": st["revision"]}
        if adv["status"] == "defeated":
            r = c.post(f"/api/sessions/{sid}/commands", json=cmd("adv.recover", {}, **body)).json()
        else:
            ids = [x["id"] for x in c.get(f"/api/sessions/{sid}/player-state").json()["adventure"]["choices"]]
            cid = next(p for p in PRIORITY if p in ids)
            hero = next(h for h, hs in adv["heroes"].items() if hs["hp"] > 0)
            r = c.post(f"/api/sessions/{sid}/commands", json=cmd(
                "adv.choose", {"node_id": adv["node_id"], "choice_id": cid, "hero_id": hero}, **body)).json()
        assert r["status"] == "committed", r
    return c.get(f"/api/sessions/{sid}/state").json()["adventure"]


def test_t1_ordinary_campaign_keeps_full_gm_control(c):
    sid = c.get("/api/active").json()["session_id"]
    st = c.get(f"/api/sessions/{sid}/state").json()
    other = [k for k in st["scenes"] if k != st["published_scene_id"]]
    assert other, "the demo campaign has several scenes"
    r = send(c, sid, "scene.publish", {"scene_id": other[0]})
    assert r["status"] == "committed"


def test_t1_reveal_draft_does_not_lift_the_campaign_protection_silently(c, night_app):
    """Reveal opens the author document; the running blind campaign keeps its table protection."""
    r = c.post("/api/generator/blind", json={"doc": {"context": "fantasy.kingdom.village", "seed": 11}}).json()
    sid, did = r["campaign_id"], r["draft_id"]
    rv = c.post(f"/api/authoring/scenarios/{did}/reveal", json={"confirm": True})
    assert rv.status_code == 200 and "doc" in rv.json()
    _, sc = hidden_scene(night_app, sid)
    assert send(c, sid, "scene.publish", {"scene_id": sc.id})["status"] == "rejected"
